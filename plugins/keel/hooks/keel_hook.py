#!/usr/bin/env python3
"""Keel hook entry point: `keel_hook.py <pre-bash|audit|session-start>`.

Reads the hook payload (JSON) on stdin. Every handler fails open: an internal
error prints one line to stderr and lets Claude carry on, so a Keel bug can never
lock a session. Dangerous commands are refused through a deny decision, not a crash.
"""
from __future__ import annotations

import os
import sys

# Speed matters: Claude Code starts this script for every tool call. Only `sys` and
# `os` (already loaded by the interpreter) are imported up front; json, pathlib,
# the rules and the library load lazily, after the import-free fast path in main().
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

json = gr = kl = Path = None  # filled by _load()


def _load() -> None:
    global json, gr, kl, Path
    import json as _json
    from pathlib import Path as _Path
    import guard_rules as _gr
    import keel_lib as _kl
    json, gr, kl, Path = _json, _gr, _kl, _Path


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


def _summary_for_audit(payload: dict, cfg: dict) -> dict:
    tool = payload.get("tool_name")
    inp = payload.get("tool_input") or {}
    detail = None
    if tool == "Skill":
        detail = inp.get("skill") or inp.get("command")
    elif tool in ("Agent", "Task"):
        detail = inp.get("subagent_type") or "general-purpose"
    elif tool in ("Edit", "Write", "MultiEdit", "Read", "NotebookEdit"):
        detail = inp.get("file_path") or inp.get("notebook_path")
    elif tool == "Bash":
        cmd = str(inp.get("command", ""))
        if cfg.get("audit", {}).get("log_commands"):
            detail = cmd[:300]
        else:  # program + subcommand only, never arguments (they can hold secrets)
            words = gr.strip_prefixes(cmd.split())
            detail = " ".join(words[:2]) if words else ""
    elif tool and tool.startswith("mcp__"):
        detail = tool.split("__")[1] if "__" in tool else None
    return {"tool": tool, "detail": detail}


def _secret_findings(root, command: str) -> list:
    """Refuse a commit or push that would record a high-confidence secret."""
    calls = [(s, a) for s, a in gr.git_calls(command) if s in ("commit", "push")]
    if not calls:
        return []
    try:
        import secret_scan as ss
        hits = []
        for sub, args in calls:
            hits += ss.scan_commit(root, gr.commits_all(args)) if sub == "commit" \
                else ss.scan_range(root, "HEAD")
    except Exception:  # noqa: BLE001 - a scanner bug must not block work
        return []
    if not hits:
        return []
    return [gr.Finding(gr.DENY, "secret-in-diff",
                       f"Chặn: có secret trong thay đổi sắp commit/push: {ss.describe(hits)}. "
                       "Chuyển nó ra biến môi trường/secret store và gỡ khỏi commit. Nếu chắc là giả, "
                       "thêm `keel:allow-secret` vào dòng đó.")]


def pre_bash(payload: dict) -> int:
    command = str((payload.get("tool_input") or {}).get("command", ""))
    cwd = payload.get("cwd") or "."
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    branch = kl.current_branch(cwd) if root else None
    patterns = cfg.get("protected_branches") or []
    ctx = gr.Context(branch=branch, is_protected=lambda b: kl.is_protected(b, patterns))

    findings = gr.analyze(command, ctx)
    mode, mode_src = kl.gate_mode_for(cfg, branch)
    # Claude may never switch Keel's oversight off by itself: that rule holds even
    # when the master switch or the guard is off.
    self_protect = [f for f in findings if f.rule in gr.SELF_PROTECT_RULES]
    if not cfg.get("enabled", True):
        findings = self_protect
    elif not cfg.get("guard", {}).get("enabled", True):
        findings = [f for f in findings if f.level == gr.GATE or f in self_protect]

    if root and cfg.get("enabled", True) and cfg.get("guard", {}).get("enabled", True):
        findings.extend(_secret_findings(root, command))
    if root and cfg.get("enabled", True) and mode != "off" \
            and gr.is_ship_command(findings, command):
        ok, msg = kl.evidence_verdict(root)
        if not ok:
            findings.append(gr.Finding(gr.GATE, "ship-without-evidence", f"Keel ship gate: {msg}."))
    findings = [f for f in findings if f.message]  # drop internal markers
    deny = [f for f in findings if f.level == gr.DENY or (f.level == gr.GATE and mode == "block")]
    soft = [f for f in findings if f not in deny and not (f.level == gr.GATE and mode == "off")]

    for f in findings:
        kl.audit_write({"event": "gate", "session": payload.get("session_id"), "cwd": cwd,
                        "rule": f.rule, "level": f.level,
                        "verdict": "deny" if f in deny else ("warn" if f in soft else "off")}, cfg)

    if deny:
        reason = kl.notice("CHẶN", [f.message for f in deny + soft], mark="✘")
        _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": reason}})
        return 0
    if soft:
        is_gate = any(f.level == gr.GATE for f in soft)
        text = kl.notice("GATE" if is_gate else "CẢNH BÁO", [f.message for f in soft],
                         f"gate {mode} theo {mode_src}: vẫn cho chạy" if is_gate else None)
        _emit({"systemMessage": text,
               "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}})
    return 0


# Substrings a pre-edit payload must contain for any rule below to apply (fast path).
EDIT_MARKERS = ("config.json", "evidence", "plan.md", ".claude", ".git", ".ssh", "bashrc", "zshrc", "zshenv",
                "zprofile", "bash_profile", "bash_login", "/.profile")
SHELL_RC = {".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".zshenv", ".bash_login"}


def _edit_verdict(path) -> tuple:
    """(decision, rule, reason) for a file Claude is about to write, or (None, None, None)."""
    parts = path.parts
    for i in range(len(parts) - 1):
        if parts[i] == kl.KEEL_DIR and parts[i + 1] == "evidence":
            return ("deny", "evidence-tamper",
                    "[keel] Chỉ `keel evidence record` được ghi .keel/evidence (ship gate tin vào nó). "
                    "Chạy test qua: keel evidence record -- <lệnh test>")
    if path == kl.user_config_path().expanduser().resolve() or \
            (path.name == "config.json" and path.parent.name == kl.KEEL_DIR):
        return ("ask", "keel-config-edit",
                f"[keel] Claude muốn sửa file cấu hình Keel ({path}). Bạn duyệt thì mới sửa.")
    if path.parent.name == ".claude" and path.name.startswith("settings") and path.suffix == ".json":
        return ("ask", "claude-settings-edit",
                f"[keel] Claude muốn sửa {path}: file này quyết định quyền và hook của Claude "
                "(có thể tự nới quyền). Bạn duyệt thì mới sửa.")
    if ".git" in parts[:-1]:
        return ("ask", "git-internals-edit",
                f"[keel] Claude muốn sửa bên trong .git ({path}): hook git chạy mọi lệnh git của bạn. "
                "Bạn duyệt thì mới sửa.")
    home = Path.home().resolve()
    if ".ssh" in parts[:-1] or (path.parent == home and path.name in SHELL_RC):
        return ("ask", "user-env-edit",
                f"[keel] Claude muốn sửa {path} (SSH hoặc shell khởi động: ảnh hưởng ngoài repo). "
                "Bạn duyệt thì mới sửa.")
    return (None, None, None)


def _done_guard(path, tool_input: dict) -> tuple:
    """Ask before an approved plan's Done criteria are dropped or reworded (moving the goalposts)."""
    if path.name != "plan.md" or path.parent.parent.name != "plans" or \
            path.parent.parent.parent.name != kl.KEEL_DIR:
        return (None, None, None)
    try:
        old_text = path.read_text(encoding="utf-8")
    except OSError:
        return (None, None, None)
    dropped = kl.dropped_done_items(old_text, tool_input)
    if not dropped:
        return (None, None, None)
    shown = "; ".join(f"«{d[:80]}»" for d in dropped[:3]) + (" …" if len(dropped) > 3 else "")
    return ("ask", "done-criteria-edit",
            f"[keel] Plan {path.parent.name} đã duyệt: thao tác này xoá hoặc đổi tiêu chí Done {shown}. "
            "Đánh dấu [x] thì không cần hỏi; đổi tiêu chí phải được bạn đồng ý.")


def pre_edit(payload: dict) -> int:
    """Deny hand-written evidence; ask before Claude edits files that change its own oversight."""
    inp = payload.get("tool_input") or {}
    raw = inp.get("file_path") or inp.get("notebook_path") or ""
    if not raw:
        return 0
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(payload.get("cwd") or ".") / path
    path = path.resolve()
    decision, rule, reason = _edit_verdict(path)
    if not decision:
        decision, rule, reason = _done_guard(path, inp)
    if decision:
        kl.audit_write({"event": "gate", "session": payload.get("session_id"),
                        "cwd": payload.get("cwd"), "rule": rule,
                        "level": decision, "verdict": decision})
        reason = kl.notice("CHẶN" if decision == "deny" else "HỎI", [reason.removeprefix("[keel] ")],
                           mark="✘" if decision == "deny" else "?")
        _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                      "permissionDecisionReason": reason}})
    return 0


def audit(payload: dict) -> int:
    cwd = payload.get("cwd") or "."
    cfg = kl.load_config(kl.repo_root(cwd))
    event = payload.get("hook_event_name") or "unknown"
    import session_track as st
    if event == "PostToolUse":
        st.record(payload, cfg)
    elif event == "SessionEnd":
        st.forget(payload.get("session_id"))
    rec = {"event": event, "session": payload.get("session_id"), "cwd": cwd}
    if event in ("PostToolUse", "PostToolUseFailure"):
        rec.update(_summary_for_audit(payload, cfg))
        rec["ok"] = event == "PostToolUse"
    elif event == "UserPromptSubmit":
        rec["prompt_chars"] = len(str(payload.get("prompt", "")))  # length only, never text
    elif event in ("SubagentStop", "SubagentStart"):
        rec["agent"] = payload.get("agent_type") or payload.get("subagent_type")
    elif event in ("SessionStart", "SessionEnd"):
        rec["source"] = payload.get("source") or payload.get("reason")
    elif event == "Interrupt":  # who stopped the turn (user, another session, system); never text
        by = payload.get("source") or payload.get("reason") or payload.get("interrupted_by")
        rec["by"] = by if isinstance(by, str) else None
    kl.audit_write(rec, cfg)
    return 0


LAUNCHER_MARK = "# keel-launcher"


def _refresh_launcher() -> None:
    """After a plugin update the cache path changes; repoint ~/.local/bin/keel if Keel wrote it."""
    try:
        launcher = Path.home() / ".local" / "bin" / "keel"
        script = str(Path(__file__).resolve().parent.parent / "scripts" / "keel.py")
        if launcher.is_file():
            text = launcher.read_text(errors="ignore")
            if LAUNCHER_MARK in text and script not in text:
                launcher.write_text(f'#!/bin/sh\n{LAUNCHER_MARK}\nexec python3 "{script}" "$@"\n',
                                    encoding="utf-8")
    except OSError:
        pass


def session_start(payload: dict) -> int:
    cwd = payload.get("cwd") or "."
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    kl.audit_write({"event": "SessionStart", "session": payload.get("session_id"),
                    "cwd": cwd, "source": payload.get("source")}, cfg)
    _refresh_launcher()
    import session_track as st
    st.prune()
    if not cfg.get("enabled", True) or not cfg.get("session_context", True):
        return 0
    lines = [
        "Keel harness is active. One entry point: /keel:go <request> picks the path "
        "(fix · debug · plan → cook → test → review → ship). Skills are guidance: skip a step "
        "when it adds nothing, and say why in one line.",
        "Before claiming anything works, run it and show the output (keel:verify).",
    ]
    if cfg.get("language") == "vi":
        lines.append("Reply to the user in Vietnamese unless they write in another language.")
    if root:
        branch = kl.current_branch(root)
        mode, src = kl.gate_mode_for(cfg, branch)
        ok, msg = kl.evidence_verdict(root)
        lines.append(f"Repo: {root.name} · branch: {branch or '(detached)'} · "
                     f"protected: {'yes' if kl.is_protected(branch, cfg['protected_branches']) else 'no'} · "
                     f"gate_mode: {mode} ({src})")
        if mode == "off" and src.startswith("branch_modes"):
            lines.append("Exploration branch: no process gates, plan/TDD optional — prototype freely, "
                         "keep notes in the plan Log; the safety guard still applies. "
                         "Move kept work to a feat/* branch with tests before shipping.")
        lines.append(f"Evidence: {'OK - ' if ok else ''}{msg}")
        learned = kl.learnings_count(root)
        if learned:
            lines.append(f"Repo learnings: .keel/learnings.md ({learned} entries) — read it before "
                         "non-trivial work here; add one line when you learn something about this repo "
                         "that the code does not show.")
        plans = kl.active_plans(root)
        if plans:
            lines.append("Open plans: " + ", ".join(f"{n} [{s}]" for n, s in plans[:5]))
            nxt = kl.next_task(root)
            if nxt:
                name, done, total, title = nxt
                lines.append(f"Current plan: .keel/plans/{name}/plan.md ({done}/{total} done)"
                             + (f" · next: {title}" if title else ""))
                if payload.get("source") in ("compact", "resume"):
                    lines.append("Context was compacted or resumed: re-read that plan (Goal, Done when, "
                                 "Log) and `git status` before continuing; do not redo ticked tasks.")
        if not kl.project_config_path(root).exists():
            lines.append("This repo is not set up for Keel yet (no .keel/config.json): when it fits, "
                         "suggest `keel init` (detects the test command, protected branches, "
                         "installs the pre-push hook).")
    out = {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                  "additionalContext": "\n".join(lines)}}
    errors = kl.recent_hook_errors()
    if errors:
        last = errors[-1]
        lines.append(f"Keel: {len(errors)} hook error(s) in the last 24h (last: {last['hook']}: "
                     f"{last['error']}). Hooks fail open, so some protection may be off; "
                     "tell the user and suggest `keel doctor`.")
        out["hookSpecificOutput"]["additionalContext"] = "\n".join(lines)
        out["systemMessage"] = kl.notice("LỖI", [f"{len(errors)} lỗi hook trong 24h qua (gần nhất: {last['hook']}); "
                                                 "một phần bảo vệ có thể đang không chạy"], "xem `keel doctor`")
    _emit(out)
    return 0


def stop(payload: dict) -> int:
    """verify-on-stop: one reminder when the turn ends on untested or weakened code."""
    import session_track as st
    cfg = kl.load_config(kl.repo_root(payload.get("cwd") or "."))
    reason = st.stop_reason(payload, cfg)
    if reason:
        notify = cfg.get("verify_on_stop") == "notify"
        kl.audit_write({"event": "gate", "session": payload.get("session_id"),
                        "cwd": payload.get("cwd"), "rule": "verify-on-stop",
                        "level": "notify" if notify else "remind",
                        "verdict": "notify" if notify else "remind"}, cfg)
        if notify:  # tell the user only: no extra model turn, no tokens
            _emit({"systemMessage": reason})
        else:
            _emit({"decision": "block", "reason": reason})
    return 0


HANDLERS = {"pre-bash": pre_bash, "pre-edit": pre_edit, "audit": audit,
            "session-start": session_start, "stop": stop}


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else ""
    handler = HANDLERS.get(name)
    if handler is None:
        sys.stderr.write(f"keel: unknown hook '{name}'\n")
        return 0
    try:
        raw = sys.stdin.read()
        # Fast path: answer without importing anything when no rule can fire.
        if name == "pre-bash":
            from fastpath import might_match
            if not might_match(raw):
                return 0
        elif name == "pre-edit" and not any(m in raw for m in EDIT_MARKERS):
            return 0
        _load()
        payload = json.loads(raw) if raw.strip() else {}
        return handler(payload)
    except Exception as exc:  # noqa: BLE001 - fail open, never lock the session
        sys.stderr.write(f"keel: hook '{name}' error (ignored): {exc}\n")
        try:  # ...but never silently: session-start and `keel doctor` report it
            if kl is None:
                _load()
            kl.record_hook_error(name, exc)
        except Exception:  # noqa: BLE001
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
