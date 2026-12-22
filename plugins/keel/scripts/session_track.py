"""verify-on-stop: notice when Claude ends a turn on code it changed but never tested.

The async audit hook appends one line per relevant event to
`<state>/sessions/<session>.jsonl`:  edit (a code file inside the repo), test (a Bash
command that runs tests), remind (Keel asked once). Appending keeps parallel tool
calls safe without locks.

The Stop hook folds that log. If code was edited after the last test run (and after
the last reminder), or the edits weaken tests (skip/xfail/only added, test functions
removed), it answers `decision: block` once with a short reason: Claude then runs the
tests or says in one line why none are needed. `stop_hook_active` guarantees it never
loops, and a reminder covers its edits, so the next turn is not nagged again.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import keel_lib as kl

CODE_SUFFIXES = (".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".go", ".rs", ".java",
                 ".kt", ".kts", ".rb", ".php", ".cs", ".c", ".cc", ".cpp", ".h", ".hpp", ".swift",
                 ".scala", ".sql", ".sh", ".vue", ".svelte", ".dart", ".ex", ".exs", ".lua")
SKIP_PARTS = {kl.KEEL_DIR, ".claude", "docs", "node_modules", ".venv", "venv", ".git"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
TEST_RUN = re.compile(
    r"\b(pytest|py\.test|unittest|tox|nox|jest|vitest|mocha|ava|rspec|phpunit|ctest"
    r"|go\s+test|cargo\s+(test|nextest)|(npm|pnpm|yarn|bun)\s+(run\s+)?test\w*|make\s+(test|check)\w*"
    r"|mvn\s+(-\S+\s+)*(test|verify)|gradlew?\s+(\S+\s+)*test|dotnet\s+test|mix\s+test|deno\s+test"
    r"|keel(\.py)?\s+(evidence\s+record|affected\s+--run|mutate|proof\s+run))\b")
WEAKEN = [
    (re.compile(r"@pytest\.mark\.(skip|xfail)|pytest\.(skip|xfail)\(|@unittest\.(skip|expectedFailure)"
                r"|self\.skipTest\(|\b(it|test|describe)\.(skip|todo)\(|\bx(it|describe|test)\("
                r"|t\.Skip(Now|f)?\(|#\[ignore\]|@Disabled\b|@Ignore\b"), "skip/xfail"),
    (re.compile(r"\b(it|test|describe)\.only\(|\bf(it|describe)\("), ".only (chạy lẻ, bỏ các test khác)"),
    (re.compile(r"^\s*assert\s+True\s*$|^\s*assert\s+1\s*$|expect\(true\)\.toBe\(true\)"), "assert vô nghĩa"),
]
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\(|^\s*(?:it|test)\(\s*['\"]([^'\"]+)['\"]"
                      r"|^\s*func\s+(Test\w+)\s*\(|^\s*fn\s+(test_\w+)\s*\(")


def log_path(session: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session or "none")[:80]
    return kl.state_dir() / "sessions" / f"{safe}.jsonl"


def _append(session: str, rec: dict) -> None:
    p = log_path(session)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.time(), **rec}, ensure_ascii=False) + "\n")


def is_code_file(rel: str) -> bool:
    parts = rel.split("/")
    return rel.endswith(CODE_SUFFIXES) and not (set(parts[:-1]) & SKIP_PARTS)


def record(payload: dict, cfg: dict) -> None:
    """Called from the async PostToolUse hook. Never raises."""
    try:
        if not cfg.get("enabled", True) or not cfg.get("verify_on_stop", True):
            return
        session = payload.get("session_id")
        tool = payload.get("tool_name")
        inp = payload.get("tool_input") or {}
        if not session:
            return
        if tool in EDIT_TOOLS:
            raw = inp.get("file_path") or inp.get("notebook_path")
            root = kl.repo_root(payload.get("cwd") or ".")
            if not raw or not root:
                return
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = Path(payload.get("cwd") or ".") / path
            try:
                rel = path.resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                return  # outside the repo (scratch files)
            if is_code_file(rel):
                _append(session, {"k": "edit", "root": str(root), "p": rel})
        elif tool == "Bash":
            cmd = str(inp.get("command", ""))
            configured = cfg.get("test_command")
            if TEST_RUN.search(cmd) or (configured and configured in cmd):
                _append(session, {"k": "test"})
    except Exception:  # noqa: BLE001
        pass


def forget(session: str) -> None:
    try:
        log_path(session).unlink()
    except OSError:
        pass


def prune(days: int = 7) -> None:
    cutoff = time.time() - days * 86400
    try:
        for p in (kl.state_dir() / "sessions").glob("*.jsonl"):
            if p.stat().st_mtime < cutoff:
                p.unlink()
    except OSError:
        pass


def _read(session: str) -> list[dict]:
    try:
        lines = log_path(session).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def weakened(root: Path, files: list[str], base: str = "HEAD") -> list[str]:
    """Signs that the edits to these files since `base` (default: uncommitted) weaken tests."""
    if not files:
        return []
    diff = kl.git(["diff", "-U0", "--no-color", "--no-ext-diff", base, "--", *files], root) or ""
    notes, removed, added, current = [], {}, set(), None
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            current = raw[6:] if raw.startswith("+++ b/") else None
            continue
        if raw.startswith(("---", "@@")) or not current:
            continue
        body = raw[1:]
        m = TEST_DEF.search(body)
        name = next((g for g in m.groups() if g), None) if m else None
        if raw.startswith("+"):
            if name:
                added.add(name)
            for rx, label in WEAKEN:
                if rx.search(body):
                    notes.append(f"{current}: thêm {label} (`{body.strip()[:60]}`)")
        elif raw.startswith("-") and name:
            removed.setdefault(name, current)
    for name, path in removed.items():
        if name not in added:
            notes.append(f"{path}: xoá test `{name}`")
    return notes[:8]


def stop_reason(payload: dict, cfg: dict) -> str | None:
    """The reminder text if Claude should not stop yet, else None. Records the reminder."""
    if payload.get("stop_hook_active"):
        return None
    if not cfg.get("enabled", True) or not cfg.get("verify_on_stop", True):
        return None
    session = payload.get("session_id")
    root = kl.repo_root(payload.get("cwd") or ".")
    if not session or not root:
        return None
    mode, _src = kl.gate_mode_for(cfg, kl.current_branch(root))
    if mode == "off":
        return None  # exploration branch or process gates switched off
    events = _read(session)
    last_test = max((e["t"] for e in events if e.get("k") == "test"), default=0.0)
    last_remind = max((e["t"] for e in events if e.get("k") == "remind"), default=0.0)
    since_remind, untested = {}, {}
    for e in events:
        if e.get("k") != "edit" or e.get("root") != str(root):
            continue
        if e["t"] > last_remind:
            since_remind[e["p"]] = e["t"]
            if e["t"] > last_test:
                untested[e["p"]] = e["t"]
    if not since_remind:
        return None
    existing = [p for p in since_remind if (root / p).exists()]
    notes = weakened(root, existing)
    if not untested and not notes:
        return None
    parts = ["⚓ KEEL ▸ TEST · trước khi kết thúc lượt này"]
    if untested:
        names = sorted(untested)
        shown = ", ".join(names[:6]) + (f" (+{len(names) - 6})" if len(names) > 6 else "")
        parts.append(f"- Bạn đã sửa {len(names)} file code sau lần chạy test cuối trong phiên: {shown}. "
                     "Chạy test bao phủ chúng (`keel affected --run` hoặc lệnh test của repo) và báo kết quả, "
                     "hoặc nói rõ một dòng vì sao không cần (vd. chỉ đổi comment, chưa xong việc).")
    if notes:
        parts.append("- Dấu hiệu làm yếu test trong thay đổi chưa commit:")
        parts.extend(f"    {n}" for n in notes)
        parts.append("  Nếu cố ý, nói rõ lý do với người dùng; nếu không, khôi phục test.")
    _append(session, {"k": "remind"})
    return "\n".join(parts)
