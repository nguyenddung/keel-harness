"""Tests for tools/health.py — run: python3 -m unittest tools/test_health.py -v"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import health  # noqa: E402


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_row_and_message(self):
        r = health.Result(date="2026-12-11", cli="2.1.342", tests=180, tests_ok=True,
                          validate={"marketplace": True, "keel": True, "keel-panel": False})
        self.assertEqual("| 2026-12-11 | 2.1.342 | 180 ✔ | ✔ · ✔ · ✘ |", health.row(r))
        self.assertEqual("chore(health): 2026-12-11 · Claude Code 2.1.342 · 180 test ✔ · validate ✘ keel-panel",
                         health.message(r))
        none = health.Result(date="2026-12-11", cli=None, tests=0, tests_ok=False, validate={})
        self.assertEqual("| 2026-12-11 | – | 0 ✘ | – |", health.row(none))

    def test_record_creates_month_file_and_replaces_same_day(self):
        r = health.Result(date="2026-12-11", cli="2.1.342", tests=180, tests_ok=True, validate={"keel": True})
        path, changed = health.record(self.root, r)
        self.assertTrue(changed)
        self.assertEqual(self.root / "docs" / "health" / "2026-12.md", path)
        text = path.read_text()
        self.assertIn("# Sức khoẻ Keel · 2026-12", text)
        self.assertEqual(1, text.count("| 2026-12-11 |"))
        self.assertEqual((path, False), health.record(self.root, r))          # same result: no change
        r2 = health.Result(date="2026-12-11", cli="2.1.343", tests=181, tests_ok=True, validate={"keel": True})
        health.record(self.root, r2)
        text = path.read_text()
        self.assertEqual(1, text.count("| 2026-12-11 |"))                     # replaced, not appended
        self.assertIn("2.1.343", text)
        health.record(self.root, health.Result(date="2026-12-12", cli="2.1.343", tests=181, tests_ok=True,
                                                validate={"keel": True}))
        rows = [ln for ln in path.read_text().splitlines() if ln.startswith("| 2026-12-1")]
        self.assertEqual(["2026-12-11", "2026-12-12"], [ln.split("|")[1].strip() for ln in rows])

    def _baseline(self, version, date):
        import json
        f = self.root / "plugins" / "keel" / "evals" / "baseline.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"claudeVersion": version, "date": date}), encoding="utf-8")

    def test_eval_stale_when_claude_moved_on_or_baseline_old(self):
        self.assertIn("chưa có eval baseline", health.eval_note(self.root, "2.1.351", "2026-12-17"))
        self._baseline("2.1.318", "2026-12-10")
        self.assertIn("eval cũ", health.eval_note(self.root, "2.1.351", "2026-12-17"))  # 33 bản patch
        self._baseline("2.1.340", "2026-11-01")
        self.assertIn("eval cũ", health.eval_note(self.root, "2.1.351", "2026-12-17"))  # 46 ngày
        self._baseline("2.0.990", "2026-12-16")
        self.assertIn("eval cũ", health.eval_note(self.root, "2.1.351", "2026-12-17"))  # khác minor

    def test_eval_fresh_gives_no_note(self):
        self._baseline("2.1.340", "2026-12-10")
        self.assertIsNone(health.eval_note(self.root, "2.1.351", "2026-12-17"))
        self.assertIsNone(health.eval_note(self.root, None, "2026-12-17"))

    def test_parse_test_count(self):
        self.assertEqual(180, health.ran_count("....\n------\nRan 180 tests in 22.5s\n\nOK\n"))
        self.assertEqual(0, health.ran_count("boom"))

    def test_cli_without_claude_records_dashes(self):
        env = {**os.environ, "PATH": "/usr/bin:/bin", "HEALTH_SKIP_TESTS": "1"}
        msg = self.root / "msg.txt"
        proc = subprocess.run([sys.executable, str(REPO / "tools" / "health.py"), "--root", str(self.root),
                               "--date", "2026-12-11", "--message", str(msg)],
                              capture_output=True, text=True, env=env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("| 2026-12-11 | – |", (self.root / "docs" / "health" / "2026-12.md").read_text())
        self.assertTrue(msg.read_text().startswith("chore(health): 2026-12-11"))


if __name__ == "__main__":
    unittest.main()
