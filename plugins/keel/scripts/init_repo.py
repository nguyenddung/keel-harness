"""keel init / keel state — set a repo up in one command, and read its Keel state.

`keel init` detects the stack and test command, adds protected-branch patterns
seen on the remote, writes .keel/config.json (only keys that are missing, unless
--force) and installs the git pre-push hook. `--dry-run` shows the plan only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import keel_lib as kl


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def detect(root: Path) -> dict:
    """Best guess of stack, test command and branch layout. Reads files only (plus git)."""
    stack, test_cmd, notes = [], None, []
    pyproject = _read(root / "pyproject.toml")
    if pyproject or (root / "setup.py").exists() or (root / "requirements.txt").exists():
        stack.append("python")
        has_pytest = "pytest" in pyproject or (root / "pytest.ini").exists() or \
            (root / "tests").is_dir() or (root / "conftest.py").exists()
        runner = "pytest -q" if has_pytest else "-m unittest -q"
        if (root / "uv.lock").exists():
            test_cmd = f"uv run {runner}" if has_pytest else "uv run python -m unittest -q"
        elif (root / "poetry.lock").exists():
            test_cmd = f"poetry run {runner}" if has_pytest else "poetry run python -m unittest -q"
        else:
            test_cmd = "python3 -m pytest -q" if has_pytest else "python3 -m unittest -q"
    pkg = _read(root / "package.json")
    if pkg:
        stack.append("node")
        try:
            scripts = json.loads(pkg).get("scripts") or {}
        except ValueError:
            scripts = {}
        if not test_cmd and "test" in scripts:
            mgr = "pnpm" if (root / "pnpm-lock.yaml").exists() else \
                "yarn" if (root / "yarn.lock").exists() else \
                "bun" if (root / "bun.lockb").exists() else "npm"
            test_cmd = f"{mgr} test"
    if (root / "go.mod").exists():
        stack.append("go")
        test_cmd = test_cmd or "go test ./..."
    if (root / "Cargo.toml").exists():
        stack.append("rust")
        test_cmd = test_cmd or "cargo test"
    if not test_cmd and re.search(r"(?m)^test\s*:", _read(root / "Makefile")):
        test_cmd = "make test"

    ci = None
    for name in (".gitlab-ci.yml", ".github/workflows"):
        if (root / name).exists():
            ci = name
            break
    ci_test = None
    if ci == ".gitlab-ci.yml":
        for line in _read(root / ".gitlab-ci.yml").splitlines():
            s = line.strip().lstrip("-").strip()
            if re.search(r"\b(pytest|npm test|go test|cargo test|make test)\b", s):
                ci_test = s
                break
        if ci_test:
            notes.append(f"CI chạy: {ci_test}")

    default_branch = None
    ref = kl.git(["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], root)
    if ref and "/" in ref:
        default_branch = ref.split("/", 1)[1]
    remote_branches = (kl.git(["branch", "-r", "--format=%(refname:short)"], root) or "").splitlines()
    names = [b.split("/", 1)[1] for b in remote_branches if "/" in b and not b.endswith("/HEAD")]
    extra_protected = []
    if default_branch and not kl.is_protected(default_branch, kl.DEFAULT_CONFIG["protected_branches"]):
        extra_protected.append(default_branch)
    if any(n.startswith("release-") for n in names):
        extra_protected.append("release-*")
    if any(n.startswith("hotfix/") for n in names):
        notes.append("có nhánh hotfix/*: cân nhắc branch_modes {'hotfix/*': 'block'}")
    return {"stack": stack, "test_command": test_cmd, "ci": ci, "ci_test": ci_test,
            "default_branch": default_branch, "extra_protected": extra_protected, "notes": notes}


def plan_config(root: Path, found: dict, force: bool) -> tuple[dict, dict]:
    """Return (current project config, keys to set)."""
    path = kl.project_config_path(root)
    current = {}
    if path.exists():
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            current = {}
    changes = {}
    if found["test_command"] and (force or not current.get("test_command")):
        changes["test_command"] = found["test_command"]
    if found["extra_protected"]:
        base = current.get("protected_branches") or list(kl.DEFAULT_CONFIG["protected_branches"])
        merged = base + [p for p in found["extra_protected"] if p not in base]
        if merged != base or force:
            changes["protected_branches"] = merged
    return current, changes


EXCLUDE_LINE = "/.keel/"


def _exclude_file(root: Path) -> Path | None:
    common = kl.git(["rev-parse", "--git-common-dir"], root)
    if not common:
        return None
    base = Path(common)
    return (base if base.is_absolute() else root / base) / "info" / "exclude"


def is_private(root: Path) -> bool:
    """True when .keel/ is hidden by this clone's .git/info/exclude (private mode)."""
    f = _exclude_file(root)
    try:
        return f is not None and EXCLUDE_LINE in f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False


def make_private(root: Path) -> str:
    """Hide .keel/ from git in this clone only: nothing is written to tracked files."""
    f = _exclude_file(root)
    if f is None:
        return "không tìm thấy thư mục .git"
    if is_private(root):
        return f"đã private ({f})"
    f.parent.mkdir(parents=True, exist_ok=True)
    text = f.read_text(encoding="utf-8") if f.exists() else ""
    f.write_text(text + ("" if not text or text.endswith("\n") else "\n")
                 + "# Keel private mode: plans, evidence and notes stay on this machine\n"
                 + EXCLUDE_LINE + "\n", encoding="utf-8")
    return f"đã thêm {EXCLUDE_LINE} vào {f}"


def init(root: Path, cli_path: str, dry_run: bool, force: bool, chain: bool, prepush: bool,
         private: bool = False) -> int:
    import prepush as pp
    found = detect(root)
    current, changes = plan_config(root, found, force)
    print(f"Repo:        {root}")
    print(f"Stack:       {', '.join(found['stack']) or '(không nhận ra)'}")
    print(f"Lệnh test:   {found['test_command'] or '(không đoán được — đặt tay: test_command)'}")
    if found["default_branch"]:
        print(f"Nhánh chính: {found['default_branch']}")
    for note in found["notes"]:
        print(f"Ghi chú:     {note}")
    cfg_path = kl.project_config_path(root)
    if changes:
        print(f"\n{'Sẽ ghi' if dry_run else 'Ghi'} {cfg_path}:")
        for k, v in changes.items():
            print(f"  {k} = {json.dumps(v, ensure_ascii=False)}")
    else:
        print(f"\n{cfg_path}: không cần đổi")
    print(f"pre-push:    {pp.status(root)}" + ("" if prepush else " (bỏ qua: --no-prepush)"))
    if dry_run:
        print("\n(--dry-run: chưa ghi gì)")
        return 0

    if private:
        print("✔ private: " + make_private(root))
    kl.ensure_keel_dir(root)
    for k, v in changes.items():
        kl.write_config_value(cfg_path, k, v)
    if not cfg_path.exists():
        cfg_path.write_text("{}\n", encoding="utf-8")
    rc = 0
    if prepush:
        ok, msg = pp.install(root, cli_path, chain, False)
        print(("✔ " if ok else "✘ ") + msg)
        if not ok:
            rc = 1
    kl.audit_write({"event": "init", "cwd": str(root), "changes": sorted(changes)})
    print("\nXong. Kiểm tra: keel state · keel doctor")
    return rc


def state(root: Path | None) -> dict:
    """Everything /keel:go needs to decide the next step, in one call."""
    import prepush as pp
    cfg = kl.load_config(root)
    out = {"repo": str(root) if root else None, "enabled": cfg.get("enabled", True)}
    if not root:
        return out
    branch = kl.current_branch(root)
    mode, src = kl.gate_mode_for(cfg, branch)
    ok, msg = kl.evidence_verdict(root)
    out.update({
        "branch": branch,
        "protected": kl.is_protected(branch, cfg.get("protected_branches") or []),
        "gate_mode": mode, "gate_mode_source": src,
        "exploration": mode == "off" and src.startswith("branch_modes"),
        "evidence_ok": ok, "evidence": msg,
        "dirty": kl.tree_dirty(root),
        "plans": [{"dir": d, "status": s} for d, s in kl.active_plans(root)],
        "test_command": cfg.get("test_command"),
        "initialised": kl.project_config_path(root).exists(),
        "private": is_private(root),
        "prepush": pp.status(root),
        "switches": {"guard": cfg.get("guard", {}).get("enabled", True),
                     "audit": cfg.get("audit", {}).get("enabled", True),
                     "context": cfg.get("session_context", True),
                     "verify": cfg.get("verify_on_stop", True)},
    })
    return out
