"""`keel learnings check`: lines in .keel/learnings.md that name a path or keel command that is gone.

Run: python3 -m unittest discover -s plugins/keel/tests -q
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "scripts"))

import keel_lib as kl  # noqa: E402


class LearningsCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tools" / "health.py").write_text("", encoding="utf-8")
        (self.root / "src" / "deep").mkdir(parents=True)
        (self.root / "src" / "deep" / "keel_hook.py").write_text("", encoding="utf-8")
        (self.root / ".keel").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, *lines):
        (self.root / ".keel" / "learnings.md").write_text("# Learnings\n\n" + "\n".join(lines) + "\n",
                                                          encoding="utf-8")
        return kl.stale_learnings(self.root, {"bench", "plan", "state"})

    def test_existing_paths_and_commands_are_fine(self):
        self.assertEqual([], self.check(
            "- run `python3 tools/health.py --fix` daily",
            "- keep checks in `keel_hook.py` main()",          # bare file name found anywhere in the repo
            "- a mod's `deep/keel_hook.py` sits under src",    # path relative to a subfolder
            "- compare with `keel bench`; see `keel plan new <slug>`",
            "- mods use `prompt.autocomplete`, not `prompt.edit`",  # API names, not files
            "- `.github/workflows/**` and `docs/<x>.md` are patterns",
            "- format is `{\"modules\": [...]}`",
        ))

    def test_missing_path_and_unknown_command_are_reported(self):
        stale = self.check(
            "- fine: `tools/health.py`",
            "- gone: `tools/old_bot.py` does the sync",
            "- gone: run `keel nosuch --x`",
        )
        self.assertEqual([4, 5], [s[0] for s in stale])
        self.assertIn("tools/old_bot.py", stale[0][2])
        self.assertIn("keel nosuch", stale[1][2])

    def test_no_learnings_file_is_empty(self):
        self.assertEqual([], kl.stale_learnings(self.root, set()))

    def test_keel_commands_read_from_cli_source(self):
        cmds = kl.keel_commands()
        self.assertTrue({"plan", "bench", "state", "learnings", "ccs"} <= cmds)

    def test_cli_reports_and_exits_nonzero(self):
        (self.root / ".keel" / "learnings.md").write_text("- `tools/gone.py`\n", encoding="utf-8")
        p = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "keel.py"), "learnings", "check"],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(1, p.returncode, p.stdout + p.stderr)
        self.assertIn("tools/gone.py", p.stdout)


if __name__ == "__main__":
    unittest.main()
