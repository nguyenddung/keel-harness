"""Tests for tools/eval_baseline.py — run: python3 -m unittest tools/test_eval_baseline.py -v"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import eval_baseline  # noqa: E402


def agg(cases, *, partial=False, case_filter=None):
    return {
        "schemaVersion": 1, "claudeVersion": "2.1.351", "startedAt": "2026-12-17T03:00:00.000Z",
        "partial": partial,
        "suite": {"caseFilter": case_filter, "plugins": [{"name": "keel", "version": "1.0.4"}]},
        "cases": [{"name": n, "arms": {"with": [{"passed": p} for p in runs]}} for n, runs in cases],
    }


class EvalBaselineTest(unittest.TestCase):
    def test_summarize_pass_rate_per_case(self):
        b = eval_baseline.summarize(agg([("fix-small", [True, True, False]), ("plain-question", [True, True, True])]))
        self.assertEqual("2026-12-17", b["date"])
        self.assertEqual("2.1.351", b["claudeVersion"])
        self.assertEqual("1.0.4", b["keel"])
        self.assertEqual(3, b["runs"])
        self.assertEqual({"fix-small": 0.67, "plain-question": 1.0}, b["cases"])
        self.assertEqual(0.83, b["passRate"])

    def test_refuses_partial_or_filtered_run(self):
        with self.assertRaises(ValueError):
            eval_baseline.summarize(agg([("a", [True])], partial=True))
        with self.assertRaises(ValueError):
            eval_baseline.summarize(agg([("a", [True])], case_filter="fix-*"))

    def test_refuses_run_with_errors(self):
        a = agg([("a", [True]), ("b", [False])])
        a["cases"][1]["arms"]["with"][0]["error"] = "exit 1: You've hit your 5-hour limit"
        with self.assertRaisesRegex(ValueError, "b"):
            eval_baseline.summarize(a)

    def test_main_writes_json(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "aggregate-result.json"
            src.write_text(json.dumps(agg([("a", [True, False])])), encoding="utf-8")
            out = Path(d) / "baseline.json"
            self.assertEqual(0, eval_baseline.main([d, "--out", str(out)]))
            self.assertEqual({"a": 0.5}, json.loads(out.read_text())["cases"])


if __name__ == "__main__":
    unittest.main()
