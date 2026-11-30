"""Keel's git pre-push hook: the same checks as the Claude hook, for every push.

The Claude Code hook only sees commands Claude runs. This git hook runs for any
`git push` from this clone — typed by you, run by an IDE, or by Claude — and
checks each branch being pushed:

  deny  (always, unless the guard is off): deleting or force-pushing a protected branch
  gate  (warn or block per branch mode):   pushing a commit with no passing, clean
                                            Keel evidence; pushing straight to a
                                            protected branch
  warn:                                      force-pushing any other branch

Git skips the hook with `git push --no-verify`. Internal errors fail open.
"""
from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional

import keel_lib as kl

ZERO = "0" * 40
HOOK_MARK = "# keel-prepush"
PREV_NAME = "pre-push.keel-prev"


# ── checks ──────────────────────────────────────────────────────────────────

def _is_ancestor(root: Path, old: str, new: str) -> Optional[bool]:
    """True if old is an ancestor of new; None if old is not in this clone."""
    if kl.git(["cat-file", "-e", f"{old}^{{commit}}"], root) is None:
        return None
    proc = subprocess.run(["git", "merge-base", "--is-ancestor", old, new], cwd=str(root),
                          capture_output=True, text=True)
    return proc.returncode == 0


def check_updates(root: Path, cfg: dict, lines: list[str]) -> list[tuple[str, str, str]]:
    """Return (level, rule, message) for each problem in the pushed ref updates."""
    out: list[tuple[str, str, str]] = []
    patterns = cfg.get("protected_branches") or []
    guard_on = cfg.get("guard", {}).get("enabled", True)
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        if not remote_ref.startswith("refs/heads/"):
            continue  # tags and other refs are not checked
        branch = remote_ref[len("refs/heads/"):]
        protected = kl.is_protected(branch, patterns)
        short = local_sha[:8]
        mode, _src = kl.gate_mode_for(cfg, branch)  # spike/* etc. may be "off"
        gate_on = mode != "off"
        gate_level = "deny" if mode == "block" else "gate"

        if local_sha == ZERO:
            if protected and guard_on:
                out.append(("deny", "prepush-delete-protected",
                            f"xoá nhánh được bảo vệ '{branch}' trên remote"))
            continue

        forced = False
        if remote_sha != ZERO:
            forced = _is_ancestor(root, remote_sha, local_sha) is False
        if forced and protected and guard_on:
            out.append(("deny", "prepush-force-protected",
                        f"force push (không fast-forward) lên nhánh được bảo vệ '{branch}'"))
            continue
        if guard_on:
            try:
                import secret_scan as ss
                hits = ss.scan_range(root, local_sha, None if remote_sha == ZERO else remote_sha)
            except Exception:  # noqa: BLE001 - fail open
                hits = []
            if hits:
                out.append(("deny", "prepush-secret",
                            f"'{branch}' chứa secret: {ss.describe(hits)} (gỡ khỏi lịch sử trước khi push)"))
                continue
        if forced and guard_on:
            out.append(("warn", "prepush-force",
                        f"'{branch}' bị ghi đè lịch sử (không fast-forward)"))
        if protected and gate_on:
            out.append((gate_level, "prepush-protected",
                        f"push thẳng lên nhánh được bảo vệ '{branch}'; nên mở MR/PR"))
        if gate_on and kl.evidence_for_sha(root, local_sha) is None:
            out.append((gate_level, "prepush-no-evidence",
                        f"'{branch}' @ {short} chưa có evidence test pass (chạy /keel:test "
                        f"hoặc: keel evidence record -- <lệnh test>)"))
    return out


def run(argv: list[str], stdin_text: str) -> int:
    """Entry point git calls through the hook script. Returns the hook's exit code."""
    try:
        root = kl.repo_root(Path.cwd())
        if not root:
            return 0
        cfg = kl.load_config(root)
        if not cfg.get("enabled", True):
            return 0
        lines = [ln for ln in stdin_text.splitlines() if ln.strip()]
        problems = check_updates(root, cfg, lines)
        blocking = [p for p in problems if p[0] == "deny"]
        remote = argv[0] if argv else "?"
        for level, rule, _msg in problems:
            kl.audit_write({"event": "prepush", "cwd": str(root), "remote": remote, "rule": rule,
                            "level": level, "verdict": "deny" if (level, rule, _msg) in blocking else "warn"},
                           cfg)
        if not problems:
            return 0
        head = "[keel pre-push] CHẶN push:" if blocking else "[keel pre-push] cảnh báo:"
        sys.stderr.write(head + "\n")
        for level, _rule, msg in problems:
            mark = "✘" if (level, _rule, msg) in blocking else "!"
            sys.stderr.write(f"  {mark} {msg}\n")
        if blocking:
            sys.stderr.write("  (bỏ qua một lần: git push --no-verify)\n")
            return 1
        sys.stderr.write("  (chế độ warn: vẫn push)\n")
        return 0
    except Exception as exc:  # noqa: BLE001 - never break a push because of a Keel bug
        sys.stderr.write(f"[keel pre-push] lỗi nội bộ, bỏ qua: {exc}\n")
        return 0


# ── install ─────────────────────────────────────────────────────────────────

def hooks_dir(root: Path) -> tuple[Path, Optional[str]]:
    """The hooks directory git uses for this clone, and core.hooksPath if one is set."""
    custom = kl.git(["config", "--get", "core.hooksPath"], root)
    path = kl.git(["rev-parse", "--git-path", "hooks"], root) or ".git/hooks"
    p = Path(path)
    return (p if p.is_absolute() else root / p), custom


def hook_script(fallback_cli: str) -> str:
    return f"""#!/bin/sh
{HOOK_MARK} — installed by `keel prepush install`; remove with `keel prepush uninstall`
input=$(cat)
prev="$(dirname "$0")/{PREV_NAME}"
if [ -x "$prev" ]; then
  printf '%s\\n' "$input" | "$prev" "$@" || exit $?
fi
if [ -x "$HOME/.local/bin/keel" ]; then
  printf '%s\\n' "$input" | "$HOME/.local/bin/keel" prepush run "$@"
elif [ -f "{fallback_cli}" ]; then
  printf '%s\\n' "$input" | python3 "{fallback_cli}" prepush run "$@"
else
  echo "[keel pre-push] không tìm thấy keel, bỏ qua kiểm tra" >&2
fi
"""


def install(root: Path, cli_path: str, chain: bool, force: bool) -> tuple[bool, str]:
    hdir, custom = hooks_dir(root)
    if custom and not force:
        return False, (f"repo này đặt core.hooksPath={custom} (husky/pre-commit/hs…). "
                       "Keel không tự ghi vào đó; dùng --force nếu chắc chắn.")
    hdir.mkdir(parents=True, exist_ok=True)
    hook = hdir / "pre-push"
    prev = hdir / PREV_NAME
    if hook.exists():
        text = hook.read_text(errors="ignore")
        if HOOK_MARK in text:
            hook.write_text(hook_script(cli_path), encoding="utf-8")
            hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            return True, f"đã cập nhật {hook}"
        if not chain:
            return False, (f"{hook} đã có hook khác. Dùng --chain để Keel chạy SAU hook đó "
                           f"(hook cũ được giữ ở {prev.name}).")
        if prev.exists():
            return False, f"{prev} đã tồn tại; kiểm tra tay trước khi chain"
        hook.rename(prev)
    hook.write_text(hook_script(cli_path), encoding="utf-8")
    hook.chmod(0o755)
    note = f" (hook cũ chạy trước, giữ ở {prev.name})" if prev.exists() else ""
    return True, f"đã cài {hook}{note}"


def uninstall(root: Path) -> tuple[bool, str]:
    hdir, _ = hooks_dir(root)
    hook = hdir / "pre-push"
    prev = hdir / PREV_NAME
    if not hook.exists() or HOOK_MARK not in hook.read_text(errors="ignore"):
        return False, "repo này không có pre-push hook của Keel"
    hook.unlink()
    if prev.exists():
        prev.rename(hook)
        return True, f"đã gỡ hook Keel, khôi phục hook cũ về {hook}"
    return True, f"đã gỡ {hook}"


def status(root: Path) -> str:
    hdir, custom = hooks_dir(root)
    hook = hdir / "pre-push"
    if hook.exists() and HOOK_MARK in hook.read_text(errors="ignore"):
        chained = " + chain hook cũ" if (hdir / PREV_NAME).exists() else ""
        return f"đã cài ({hook}{chained})"
    if hook.exists():
        return f"chưa cài (đã có pre-push hook khác: {hook})"
    if custom:
        return f"chưa cài (core.hooksPath={custom})"
    return "chưa cài"
