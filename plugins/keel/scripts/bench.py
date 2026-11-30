"""keel bench — measure what Keel costs per tool call and per session.

Runs Keel's hook entry point as Claude Code would (a fresh process per event, the
payload on stdin) inside a throwaway git repo, and reports wall-clock latency.
A `python3 -c pass` row shows the interpreter-startup floor no Python hook can beat.
`--compare CMD` times any other hook command (for example another harness's
dispatcher) with the same payloads, so numbers are comparable.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "keel_hook.py"

SCENARIOS = [
    # (label, hook subcommand, payload builder)
    ("bash: ls -la (thường)", "pre-bash", lambda cwd: _bash(cwd, "ls -la")),
    ("bash: uv run pytest -q", "pre-bash", lambda cwd: _bash(cwd, "uv run pytest -q")),
    ("bash: git status", "pre-bash", lambda cwd: _bash(cwd, "git status")),
    ("bash: git push (ship gate)", "pre-bash", lambda cwd: _bash(cwd, "git push -u origin feat/x")),
    ("bash: rm -rf ~ (bị chặn)", "pre-bash", lambda cwd: _bash(cwd, "rm -rf ~")),
    ("edit: src/app.py", "pre-edit", lambda cwd: {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                                  "tool_input": {"file_path": f"{cwd}/src/app.py"}, "cwd": cwd}),
    ("audit: PostToolUse (async)", "audit", lambda cwd: {"hook_event_name": "PostToolUse", "tool_name": "Read",
                                                         "tool_input": {"file_path": "x"}, "cwd": cwd,
                                                         "session_id": "bench"}),
    ("session-start", "session-start", lambda cwd: {"hook_event_name": "SessionStart", "cwd": cwd,
                                                    "source": "startup"}),
]


def _bash(cwd: str, command: str) -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
            "cwd": cwd, "session_id": "bench"}


def _time(argv: list[str], payload: dict, env: dict, cwd: str, n: int) -> list[float]:
    data = json.dumps(payload)
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        subprocess.run(argv, input=data, capture_output=True, text=True, env=env, cwd=cwd)
        samples.append((time.perf_counter() - t0) * 1000)
    return samples


def _stats(samples: list[float]) -> dict:
    s = sorted(samples)
    p95 = s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]
    return {"p50": round(statistics.median(s), 1), "p95": round(p95, 1), "mean": round(statistics.mean(s), 1)}


def _repo(tmp: Path) -> Path:
    root = tmp / "repo"
    root.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "b", "GIT_AUTHOR_EMAIL": "b@x.invalid",
           "GIT_COMMITTER_NAME": "b", "GIT_COMMITTER_EMAIL": "b@x.invalid"}
    for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "i"],
                 ["switch", "-q", "-c", "feat/x"]):
        subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True)
    return root


def _tokens() -> str:
    try:
        out = subprocess.run(["claude", "--plugin-dir", str(PLUGIN), "plugin", "details", "keel"],
                             capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return "không đo được (thiếu claude CLI)"
    m = re.search(r"Always-on:\s*(~?[\d,]+ tok)", out)
    return m.group(1) if m else "không đọc được"


def run(n: int, compare: str | None, as_json: bool, tokens: bool) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        root = _repo(tmp)
        env = {**os.environ, "KEEL_STATE_DIR": str(tmp / "state"), "HOME": str(tmp / "home"),
               "XDG_CONFIG_HOME": str(tmp / "cfg")}
        env.pop("KEEL_GATE_MODE", None)
        cwd = str(root)
        rows = [("python3 -c pass (sàn khởi động)", _stats(_time([sys.executable, "-c", "pass"], {}, env, cwd, n)), None)]
        for label, sub, build in SCENARIOS:
            payload = build(cwd)
            keel = _stats(_time([sys.executable, str(HOOK), sub], payload, env, cwd, n))
            other = None
            if compare and sub == "pre-bash":
                other = _stats(_time(shlex.split(compare), payload, env, cwd, n))
            rows.append((label, keel, other))

    result = {"n": n, "rows": [{"scenario": l, "keel_ms": k, "compare_ms": c} for l, k, c in rows]}
    if tokens:
        result["always_on_tokens"] = _tokens()
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"keel bench — {n} lần mỗi kịch bản, mỗi lần một process mới (như Claude Code gọi hook)\n")
    head = f"{'kịch bản':34} {'p50':>7} {'p95':>7} {'mean':>7}"
    if compare:
        head += f"   {'so sánh p50':>11} {'p95':>7}"
    print(head + "   (ms)")
    for label, k, c in rows:
        line = f"{label:34} {k['p50']:7} {k['p95']:7} {k['mean']:7}"
        if c:
            line += f"   {c['p50']:11} {c['p95']:7}"
        print(line)
    if tokens:
        print(f"\nToken luôn nạp mỗi phiên: {result['always_on_tokens']}")
    return 0
