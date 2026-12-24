"""Tests for tools/maintain.py — run: python3 -m unittest tools/test_maintain.py -v"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "maintain.py"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class MaintainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        # a minimal copy of the repo layout maintain.py reads
        for rel in ("plugins/keel/skills", "plugins/keel/agents", "plugins/keel/tests",
                    "plugins/keel/.claude-plugin", ".claude-plugin"):
            shutil.copytree(REPO / rel, self.root / rel)
        for rel in ("README.md", "docs/HUONG-DAN.md", "docs/kien-truc.html", "plugins/keel/README.md"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / rel, self.root / rel)
        self.skills = len(list((self.root / "plugins/keel/skills").glob("*/SKILL.md")))
        self.env = {**os.environ, **GIT_ENV, "KEEL_REPO_ROOT": str(self.root)}
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.run_tool("--fix")                     # start from a synced tree
        self.git("commit", "-qam", "synced", check=False)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None, check=True, env=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, env={**self.env, **(env or {})},
                              capture_output=True, text=True, check=check)

    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def test_synced_tree_is_clean(self):
        self.assertEqual(0, self.run_tool("--check").returncode)

    def test_stale_learnings_reported_not_failed(self):
        shutil.copytree(REPO / "plugins/keel/scripts", self.root / "plugins/keel/scripts")
        (self.root / ".keel").mkdir()
        (self.root / ".keel" / "learnings.md").write_text("- run `tools/gone.py` daily\n", encoding="utf-8")
        out = self.run_tool("--check")
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn("learnings dòng 1: `tools/gone.py` không còn", out.stdout)

    def test_doc_counts_drift_is_fixed(self):
        guide = self.root / "docs" / "HUONG-DAN.md"
        text = guide.read_text()
        guide.write_text(text.replace(f"danh sách {self.skills} skill", "danh sách 3 skill", 1))
        out = self.run_tool("--check")
        self.assertEqual(1, out.returncode)
        self.assertIn(f"skills 3 → {self.skills}", out.stdout)
        msg = Path(self.tmp.name) / "msg.txt"
        self.assertEqual(0, self.run_tool("--fix", "--message", str(msg)).returncode)
        self.assertIn(f"danh sách {self.skills} skill", guide.read_text())
        self.assertTrue(msg.read_text().startswith("chore(maintenance):"))
        self.assertEqual(0, self.run_tool("--check").returncode)

    def test_new_skill_updates_every_count(self):
        (self.root / "plugins/keel/skills/extra").mkdir()
        (self.root / "plugins/keel/skills/extra/SKILL.md").write_text("---\nname: extra\n---\n")
        self.run_tool("--fix")
        self.assertIn(f"danh sách {self.skills + 1} skill", (self.root / "docs/HUONG-DAN.md").read_text())
        self.assertIn(f"<b>{self.skills + 1}</b><span>skill</span>", (self.root / "docs/kien-truc.html").read_text())
        self.assertIn(f"It provides {self.skills + 1} skills", (self.root / "plugins/keel/README.md").read_text())

    def test_marketplace_version_follows_plugin_but_never_down(self):
        mk = self.root / ".claude-plugin" / "marketplace.json"
        data = json.loads(mk.read_text())
        data["plugins"][0]["version"] = "0.0.1"
        data["metadata"]["version"] = "99.0.0"
        mk.write_text(json.dumps(data))
        out = self.run_tool("--fix")
        self.assertEqual(2, out.returncode)                       # the higher one is a problem
        self.assertIn("không tự hạ", out.stdout)
        data = json.loads(mk.read_text())
        plugin_v = json.loads((self.root / "plugins/keel/.claude-plugin/plugin.json").read_text())["version"]
        self.assertEqual(plugin_v, data["plugins"][0]["version"])  # raised
        self.assertEqual("99.0.0", data["metadata"]["version"])    # untouched

    def test_tracked_junk_is_untracked_not_deleted(self):
        junk = self.root / "plugins/keel/__pycache__/x.cpython-312.pyc"
        junk.parent.mkdir()
        junk.write_bytes(b"\0")
        self.git("add", "-f", str(junk))
        self.assertIn("gỡ file rác", self.run_tool("--fix").stdout)
        self.assertEqual("", self.git("ls-files", "*.pyc").stdout)
        self.assertTrue(junk.exists())

    def test_broken_json_is_reported(self):
        (self.root / "bad.json").write_text("{nope")
        self.git("add", "bad.json")
        self.assertEqual(2, self.run_tool("--check").returncode)

    def test_prune_only_old_merged_branches(self):
        remote = Path(self.tmp.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        old = {"GIT_COMMITTER_DATE": "2020-01-01T00:00:00", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00"}
        for name, merged, env in (("feat/old-merged", True, old), ("feat/new-merged", True, {}),
                                  ("feat/unmerged", False, old), ("release-1.0", True, old)):
            self.git("switch", "-q", "-c", name, "main")
            self.git("commit", "-q", "--allow-empty", "-m", name, env=env)
            if merged:
                self.git("switch", "-q", "main")
                self.git("merge", "-q", "--no-ff", "-m", f"merge {name}", name)
            self.git("switch", "-q", "main")
        self.git("push", "-q", "origin", "main", "feat/old-merged", "feat/new-merged", "feat/unmerged", "release-1.0")
        dry = self.run_tool("--prune-branches", "--dry-run")
        self.assertIn("feat/old-merged", dry.stdout)
        self.assertNotIn("feat/new-merged", dry.stdout)
        self.assertNotIn("feat/unmerged", dry.stdout)
        self.assertNotIn("release-1.0", dry.stdout)
        self.assertIn("feat/old-merged", self.git("ls-remote", "--heads", "origin").stdout)
        self.run_tool("--prune-branches")
        heads = self.git("ls-remote", "--heads", "origin").stdout
        self.assertNotIn("feat/old-merged", heads)
        for kept in ("main", "feat/new-merged", "feat/unmerged", "release-1.0"):
            self.assertIn(kept, heads)


class ReleaseNotesTest(unittest.TestCase):
    """release_notes.py: the README's "Mới ở x.y.z" section becomes the GitHub Release body."""

    README = """# Keel

**Mới ở 1.0.0 (giao diện):**
- Thanh trạng thái khối màu.
- Bảng plan.

**Mới ở 0.9.1:** `keel upgrade`: một lệnh cập nhật.

**Mới ở 0.9.0 (học từ Anthropic):**
- Không dời đích.

Nhánh `spike/*` là chế độ khám phá.

## Quy trình
"""

    def notes(self, version):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import release_notes
        return release_notes.notes(self.README, version)

    def test_list_section(self):
        text = self.notes("1.0.0")
        self.assertIn("- Thanh trạng thái khối màu.", text)
        self.assertIn("- Bảng plan.", text)
        self.assertNotIn("0.9.1", text.split("## Cài")[0])
        self.assertIn("keel upgrade", text)            # footer tells people how to get it

    def test_single_line_and_last_section(self):
        self.assertIn("`keel upgrade`: một lệnh cập nhật.", self.notes("0.9.1"))
        last = self.notes("0.9.0")
        self.assertIn("- Không dời đích.", last)
        self.assertNotIn("spike", last)

    def test_unknown_version_still_gives_notes(self):
        self.assertIn("keel upgrade", self.notes("9.9.9"))


if __name__ == "__main__":
    unittest.main()
