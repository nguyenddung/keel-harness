#!/usr/bin/env python3
"""Record the Keel eval baseline from one full `claude plugin eval` run.

  claude plugin eval plugins/keel --ablation none --runs 3 --output-dir DIR
  python3 tools/eval_baseline.py DIR            # or DIR/aggregate-result.json

Writes plugins/keel/evals/baseline.json: date, Claude Code version, keel version, runs and the
pass rate per case. Eval results stay gitignored; this small file is committed so the daily
health bot (tools/health.py) can tell when the baseline is old enough to measure again: every
harness rule encodes an assumption about what the model cannot do alone, and a new Claude Code
or model can make a rule dead weight or wrong. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "plugins" / "keel" / "evals" / "baseline.json"


def summarize(agg: dict) -> dict:
    """Baseline dict from an aggregate-result.json; refuses partial or filtered runs."""
    suite = agg.get("suite") or {}
    if agg.get("partial") or suite.get("caseFilter"):
        raise ValueError("baseline needs a full, unfiltered run (no --case, not partial)")
    broken = sorted({c.get("name", "?") for c in agg.get("cases") or []
                     for r in (c.get("arms") or {}).get("with") or [] if r.get("error")})
    if broken:  # an errored run (rate limit, crash) is not a measurement
        raise ValueError(f"runs ended in an error, rerun them first: {', '.join(broken)}")
    cases, runs, passed, total = {}, 0, 0, 0
    for case in agg.get("cases") or []:
        arm = (case.get("arms") or {}).get("with") or []
        if not arm:
            continue
        ok = sum(1 for r in arm if r.get("passed"))
        cases[case["name"]] = round(ok / len(arm), 2)
        runs, passed, total = max(runs, len(arm)), passed + ok, total + len(arm)
    keel = next((p.get("version") for p in suite.get("plugins") or [] if p.get("name") == "keel"), None)
    return {
        "date": (agg.get("startedAt") or "")[:10],
        "claudeVersion": agg.get("claudeVersion"),
        "keel": keel,
        "runs": runs,
        "passRate": round(passed / total, 2) if total else 0.0,
        "cases": dict(sorted(cases.items())),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("result", help="aggregate-result.json or the directory holding it")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    src = Path(a.result)
    if src.is_dir():
        src = src / "aggregate-result.json"
    try:
        base = summarize(json.loads(src.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        print(f"eval_baseline: {e}", file=sys.stderr)
        return 1
    Path(a.out).write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"baseline {base['date']} · Claude Code {base['claudeVersion']} · keel {base['keel']} · "
          f"{len(base['cases'])} case × {base['runs']} run · pass {base['passRate']:.0%} → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
