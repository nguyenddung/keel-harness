#!/usr/bin/env python3
"""Daily health record for the Keel repo (run by .github/workflows/maintenance.yml).

Each day the bot installs the latest Claude Code, then records one row in docs/health/YYYY-MM.md:
the Claude Code version, the test suite result and `claude plugin validate --strict` for the
marketplace, keel and keel-panel. Claude Code ships almost daily; this answers "does Keel still
work with today's Claude Code?" and leaves a dated trail. Re-running on the same day replaces that
day's row; an unchanged row writes nothing.

  python3 tools/health.py [--date YYYY-MM-DD] [--message FILE] [--report FILE] [--root DIR]

It also says when the eval baseline (plugins/keel/evals/baseline.json, written by
tools/eval_baseline.py) is due for a rerun: Claude Code moved EVAL_PATCH_GAP releases past it, to
another major.minor, or it is older than EVAL_MAX_DAYS. The note goes to the report and the commit
body, never into the table. HEALTH_SKIP_TESTS=1 skips the test run (its own tests). Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {"marketplace": ".", "keel": "plugins/keel", "keel-panel": "plugins/keel-panel"}
ICT = dt.timezone(dt.timedelta(hours=7))
BASELINE = Path("plugins/keel/evals/baseline.json")
EVAL_PATCH_GAP = 20
EVAL_MAX_DAYS = 30
EVAL_CMD = "claude plugin eval plugins/keel --ablation none --runs 3 → tools/eval_baseline.py"


@dataclass
class Result:
    date: str
    cli: str | None
    tests: int
    tests_ok: bool
    validate: dict = field(default_factory=dict)


def _mark(ok: bool) -> str:
    return "✔" if ok else "✘"


def row(r: Result) -> str:
    val = " · ".join(_mark(v) for v in r.validate.values()) if r.validate else "–"
    return f"| {r.date} | {r.cli or '–'} | {r.tests} {_mark(r.tests_ok)} | {val} |"


def message(r: Result) -> str:
    bad = [k for k, v in r.validate.items() if not v]
    val = "validate " + ("✔" if r.validate and not bad else "✘ " + ", ".join(bad) if bad else "–")
    return f"chore(health): {r.date} · Claude Code {r.cli or '–'} · {r.tests} test {_mark(r.tests_ok)} · {val}"


def ran_count(output: str) -> int:
    m = re.search(r"^Ran (\d+) tests?", output, re.M)
    return int(m.group(1)) if m else 0


def header(month: str) -> str:
    return (f"# Sức khoẻ Keel · {month}\n\n"
            "Bot `maintenance` ghi mỗi ngày: bản Claude Code mới nhất trên npm, bộ test của plugin, và "
            "`claude plugin validate --strict` cho marketplace · keel · keel-panel.\n\n"
            "| Ngày | Claude Code | Test | Validate (marketplace · keel · keel-panel) |\n"
            "|---|---|---|---|\n")


def record(root: Path, r: Result) -> tuple[Path, bool]:
    path = root / "docs" / "health" / f"{r.date[:7]}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else header(r.date[:7])
    lines = [ln for ln in old.splitlines() if not ln.startswith(f"| {r.date} |")]
    lines.append(row(r))
    body, table = [], []
    for ln in lines:
        (table if re.match(r"^\| \d{4}-\d\d-\d\d \|", ln) else body).append(ln)
    new = "\n".join(body + sorted(table)) + "\n"
    if new == old:
        return path, False
    path.write_text(new, encoding="utf-8")
    return path, True


def _ver(v: str | None) -> tuple[int, ...] | None:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def eval_note(root: Path, cli: str | None, today: str) -> str | None:
    """A one-line reminder when the eval baseline is missing or stale for this Claude Code; else None."""
    if not cli:
        return None
    try:
        base = json.loads((root / BASELINE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"chưa có eval baseline — {EVAL_CMD}"
    now, then = _ver(cli), _ver(base.get("claudeVersion"))
    why = []
    if now and then and (now[:2] != then[:2] or now[2] - then[2] >= EVAL_PATCH_GAP):
        why.append(f"Claude Code {base.get('claudeVersion')} → {cli}")
    try:
        age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(base.get("date", ""))).days
    except ValueError:
        age = EVAL_MAX_DAYS + 1
    if age > EVAL_MAX_DAYS:
        why.append(f"{age} ngày")
    return f"eval cũ ({', '.join(why)}) — {EVAL_CMD}" if why else None


def run_tests(root: Path) -> tuple[int, bool]:
    if os.environ.get("HEALTH_SKIP_TESTS") == "1":
        return 0, False
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "plugins/keel/tests", "-q"],
                       cwd=root, capture_output=True, text=True)
    return ran_count(p.stdout + p.stderr), p.returncode == 0


def claude_facts(root: Path) -> tuple[str | None, dict]:
    if not shutil.which("claude"):
        return None, {}
    v = subprocess.run(["claude", "--version"], capture_output=True, text=True)
    m = re.search(r"\d+\.\d+\.\d+", v.stdout)
    val = {}
    for name, rel in TARGETS.items():
        if (root / rel).exists():
            p = subprocess.run(["claude", "plugin", "validate", "--strict", rel], cwd=root,
                               capture_output=True, text=True)
            val[name] = p.returncode == 0
    return (m.group(0) if m else None), val


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--date", default=dt.datetime.now(ICT).date().isoformat())
    ap.add_argument("--message", help="write the commit message here")
    ap.add_argument("--report", help="append a Markdown line here (e.g. $GITHUB_STEP_SUMMARY)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    tests, ok = run_tests(root)
    cli, val = claude_facts(root)
    r = Result(date=a.date, cli=cli, tests=tests, tests_ok=ok, validate=val)
    path, changed = record(root, r)
    note = eval_note(root, cli, a.date)
    if a.message:
        Path(a.message).write_text(message(r) + "\n" + (f"\n{note}\n" if note else ""), encoding="utf-8")
    if a.report:
        with open(a.report, "a", encoding="utf-8") as f:
            f.write(f"**Sức khoẻ:** `{row(r)}` → {path.relative_to(root)}{'' if changed else ' (không đổi)'}\n")
            if note:
                f.write(f"**Eval:** {note}\n")
    print(message(r) + (f"\n{note}" if note else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
