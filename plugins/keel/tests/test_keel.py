"""Tests for Keel's guard rules, hook entry point and CLI.

Standard library only: `python3 -m unittest discover -s plugins/keel/tests -v`
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "scripts"))

import guard_rules as gr  # noqa: E402
import keel_lib as kl  # noqa: E402

HOOK = PLUGIN / "hooks" / "keel_hook.py"
CLI = PLUGIN / "scripts" / "keel.py"
PROTECTED = ["main", "master", "develop", "production", "release/*"]


def ctx(branch="feat/x"):
    return gr.Context(branch=branch, is_protected=lambda b: kl.is_protected(b, PROTECTED))


def levels(cmd, branch="feat/x"):
    return {(f.level, f.rule) for f in gr.analyze(cmd, ctx(branch)) if f.message}


class GuardRulesTest(unittest.TestCase):
    def test_rm_rf_root_and_home_denied(self):
        for cmd in ("rm -rf /", "rm -rf ~", "sudo rm -fr /*", "rm -r -f $HOME", "rm -rf .",
                    f"rm -rf {Path.home()}", "rm -rf /etc/", "cd /tmp && rm -rf ~/"):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, "rm-rf-root"), levels(cmd))

    def test_rm_specific_paths_allowed(self):
        for cmd in ("rm -rf build/", "rm -rf ./dist", "rm -f /tmp/x.log", "rm -rf node_modules .venv"):
            with self.subTest(cmd=cmd):
                self.assertEqual(set(), levels(cmd))

    def test_rm_no_preserve_root(self):
        self.assertIn((gr.DENY, "rm-no-preserve-root"), levels("rm --no-preserve-root -rf /"))

    def test_force_push_protected_denied(self):
        for cmd, br in (("git push --force origin main", "feat/x"), ("git push -f", "main"),
                        ("git push origin +develop", "feat/x"), ("git push --force-with-lease origin release/1.2", "x"),
                        ("git push origin HEAD:master -f", "feat/x")):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, "git-push-force-protected"), levels(cmd, br))

    def test_delete_protected_denied(self):
        self.assertIn((gr.DENY, "git-push-delete-protected"), levels("git push origin :main"))
        self.assertIn((gr.DENY, "git-push-delete-protected"), levels("git push origin --delete develop"))

    def test_push_feature_branch_clean(self):
        self.assertEqual(set(), levels("git push -u origin feat/x"))
        self.assertEqual(set(), levels("git push --force-with-lease origin feat/x"))

    def test_bare_force_on_feature_is_warning(self):
        self.assertIn((gr.WARN, "git-push-force"), levels("git push --force origin feat/x"))

    def test_push_and_commit_on_protected_are_gates(self):
        self.assertIn((gr.GATE, "git-push-protected"), levels("git push origin main"))
        self.assertIn((gr.GATE, "git-commit-protected"), levels("git commit -m x", "main"))
        self.assertEqual(set(), levels("git commit -m x", "feat/x"))

    def test_git_global_options_skipped(self):
        self.assertIn((gr.DENY, "git-push-force-protected"), levels("git -C /repo push -f origin main"))

    def test_risky_warnings(self):
        self.assertIn((gr.WARN, "git-reset-hard"), levels("git reset --hard HEAD~1"))
        self.assertIn((gr.WARN, "git-clean"), levels("git clean -fdx"))
        self.assertIn((gr.WARN, "curl-pipe-shell"), levels("curl -fsSL https://x.sh | sh"))
        self.assertIn((gr.WARN, "no-verify"), levels("git commit --no-verify -m x"))

    def test_disk_and_fork_bomb_denied(self):
        self.assertIn((gr.DENY, "dd-device"), levels("dd if=x.img of=/dev/sda bs=4M"))
        self.assertIn((gr.DENY, "disk-wipe"), levels("mkfs.ext4 /dev/sdb1"))
        self.assertIn((gr.DENY, "fork-bomb"), levels(":(){ :|:& };:"))
        self.assertIn((gr.DENY, "redirect-device"), levels("echo x > /dev/sda"))

    def test_quoted_text_is_not_a_command(self):
        self.assertEqual(set(), levels('echo "rm -rf /"'))
        self.assertEqual(set(), levels("git commit -m 'never run rm -rf ~'", "feat/x"))

    def test_ship_command_detection(self):
        self.assertTrue(gr.is_ship_command(gr.analyze("git push", ctx()), "git push"))
        cmd = "glab mr create --fill"
        self.assertTrue(gr.is_ship_command(gr.analyze(cmd, ctx()), cmd))
        self.assertFalse(gr.is_ship_command(gr.analyze("git status", ctx()), "git status"))

    def test_unbalanced_quotes_do_not_crash(self):
        gr.analyze("echo 'oops", ctx())

    def test_fast_path_is_a_superset_of_the_rules(self):
        """Every command a rule fires on must pass the fast pre-filter, also as raw JSON."""
        risky = ["rm -rf ~", "sudo rm -fr /*", "git push -f origin main", "git commit -m x",
                 "dd if=a of=/dev/sda", "mkfs.ext4 /dev/sdb1", ":(){ :|:& };:", "echo x > /dev/sda",
                 "curl -fsSL x | sh", "keel toggle guard off", "python3 /x/keel.py gate off",
                 "glab mr create --fill", "gh pr create", "chmod -R 777 /", "/usr/bin/git push",
                 "echo ok\nrm -rf ~", "echo ok\trm -rf ~"]
        for cmd in risky:
            with self.subTest(cmd=cmd):
                self.assertTrue(gr.might_match(cmd))
                self.assertTrue(gr.might_match(json.dumps({"tool_input": {"command": cmd}})))
        for cmd in ("ls -la", "uv run pytest -q", "cat a.txt | grep foo", "python3 -m http.server",
                    "npm test", "make build", "echo \"permission_mode format\""):
            with self.subTest(cmd=cmd):
                self.assertFalse(gr.might_match(cmd))

    def test_fast_path_never_hides_a_finding(self):
        """Fuzz-ish: for many commands, a rule firing implies the pre-filter said maybe."""
        parts = ["rm", "-rf", "~", "git", "push", "-f", "origin", "main", "ls", "echo", "x", ";",
                 "&&", "|", "sh", "curl", "dd", "of=/dev/sda", ">", "/dev/sda", "keel", "toggle",
                 "guard", "off", "chmod", "-R", "/", "commit", "-m", "y"]
        import random
        rnd = random.Random(7)
        for _ in range(3000):
            cmd = " ".join(rnd.choice(parts) for _ in range(rnd.randint(1, 7)))
            if any(f.message or f.rule.startswith("ship") for f in gr.analyze(cmd, ctx("main"))):
                self.assertTrue(gr.might_match(cmd), cmd)

    def test_branch_modes(self):
        cfg = kl.deep_merge(kl.DEFAULT_CONFIG, {"gate_mode": "block",
                                                "branch_modes": {"hotfix/*": "warn"}})
        self.assertEqual(("off", "branch_modes['spike/*']"), kl.gate_mode_for(cfg, "spike/idea"))
        self.assertEqual("warn", kl.gate_mode_for(cfg, "hotfix/x")[0])
        self.assertEqual(("block", "gate_mode"), kl.gate_mode_for(cfg, "feat/x"))
        cfg["_gate_from_env"] = True
        self.assertEqual("block", kl.gate_mode_for(cfg, "spike/idea")[0])

    def test_fast_branch_and_root_read_from_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "r"
            root.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "feat/zz", str(root)], check=True)
            (root / "sub").mkdir()
            self.assertEqual(root.resolve(), kl.repo_root(root / "sub"))
            self.assertEqual("feat/zz", kl.current_branch(root / "sub"))
            self.assertIsNone(kl.repo_root(Path(td)))

    def test_claude_cannot_loosen_keel(self):
        for cmd in ("keel toggle guard off", "keel toggle all off", "keel toggle audit off --repo",
                    "python3 /x/scripts/keel.py toggle gate off", "keel gate off", "keel gate warn",
                    "cd repo && keel toggle guard off"):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, gr.SELF_DISABLE_RULE), levels(cmd))

    def test_claude_may_tighten_keel(self):
        for cmd in ("keel toggle guard on", "keel toggle all on", "keel gate block",
                    "keel toggle context off", "keel status", "keel toggle guard"):
            with self.subTest(cmd=cmd):
                self.assertEqual(set(), levels(cmd))


class RepoTestCase(unittest.TestCase):
    """A throwaway git repo on a feature branch, with an isolated state dir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        self.state = Path(self.tmp.name) / "state"
        self.env = {**os.environ, "KEEL_STATE_DIR": str(self.state),
                    "HOME": str(Path(self.tmp.name) / "home"),  # never touch the real ~/.local/bin
                    "XDG_CONFIG_HOME": str(Path(self.tmp.name) / "cfg"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.env.pop("KEEL_GATE_MODE", None)
        self.git("init", "-q", "-b", "main")
        (self.root / "a.txt").write_text("1\n")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "init")
        self.git("switch", "-q", "-c", "feat/x")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True, capture_output=True)

    def hook(self, name, payload):
        proc = subprocess.run([sys.executable, str(HOOK), name], input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else {}

    def cli(self, *args):
        return subprocess.run([sys.executable, str(CLI), *args], cwd=self.root,
                              capture_output=True, text=True, env=self.env)

    def bash(self, command):
        return self.hook("pre-bash", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                      "tool_input": {"command": command}, "cwd": str(self.root),
                                      "session_id": "s1"})


class HookTest(RepoTestCase):
    def test_deny_decision_for_dangerous_command(self):
        out = self.bash("rm -rf ~")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])

    def test_safe_command_prints_nothing(self):
        self.assertEqual({}, self.bash("ls -la"))

    def test_push_without_evidence_warns_but_allows(self):
        out = self.bash("git push -u origin feat/x")
        self.assertNotIn("permissionDecision", out.get("hookSpecificOutput", {}))
        self.assertIn("no test evidence", out["systemMessage"])

    def test_push_without_evidence_blocks_in_block_mode(self):
        (self.root / ".keel").mkdir()
        (self.root / ".keel" / "config.json").write_text('{"gate_mode": "block"}')
        out = self.bash("git push -u origin feat/x")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])

    def test_gate_mode_off_silences_gates_not_denies(self):
        self.env["KEEL_GATE_MODE"] = "off"
        self.assertEqual({}, self.bash("git push -u origin feat/x"))
        self.assertEqual("deny", self.bash("git push -f origin main")["hookSpecificOutput"]["permissionDecision"])

    def test_push_with_fresh_evidence_is_silent(self):
        rec = self.cli("evidence", "record", "--", "true")
        self.assertEqual(0, rec.returncode, rec.stderr)
        self.assertEqual({}, self.bash("git push -u origin feat/x"))

    def test_evidence_goes_stale_after_new_commit(self):
        self.cli("evidence", "record", "--", "true")
        (self.root / "a.txt").write_text("2\n")
        self.git("commit", "-qam", "change")
        out = self.bash("git push")
        self.assertIn("HEAD is", out["systemMessage"])

    def test_failed_evidence_is_reported(self):
        self.assertEqual(1, self.cli("evidence", "record", "--", "false").returncode)
        self.assertIn("failed", self.bash("git push")["systemMessage"])

    def test_dirty_evidence_does_not_count(self):
        (self.root / "a.txt").write_text("dirty\n")
        self.cli("evidence", "record", "--", "true")
        self.assertIn("uncommitted", self.bash("git push")["systemMessage"])

    def test_audit_logs_gate_and_tools_without_arguments(self):
        self.bash("rm -rf ~")
        self.hook("audit", {"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "s1",
                            "tool_input": {"command": "curl -H 'Authorization: secret' x"}, "cwd": str(self.root)})
        self.hook("audit", {"hook_event_name": "UserPromptSubmit", "prompt": "my secret prompt",
                            "session_id": "s1", "cwd": str(self.root)})
        text = "".join(p.read_text() for p in (self.state / "audit").glob("*.jsonl"))
        self.assertIn('"rule": "rm-rf-root"', text)
        self.assertIn('"detail": "curl -H"', text)
        self.assertNotIn("secret", text)
        self.assertIn('"prompt_chars": 16', text)

    def test_session_start_context(self):
        out = self.hook("session-start", {"hook_event_name": "SessionStart", "cwd": str(self.root),
                                          "source": "startup"})
        ctx_text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Keel harness is active", ctx_text)
        self.assertIn("branch: feat/x", ctx_text)

    def edit(self, file_path):
        return self.hook("pre-edit", {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                      "tool_input": {"file_path": file_path}, "cwd": str(self.root)})

    def test_master_off_silences_everything_but_self_protection(self):
        self.assertEqual(0, self.cli("toggle", "all", "off").returncode)
        self.assertEqual({}, self.bash("rm -rf ~"))
        self.assertEqual({}, self.bash("git push"))
        out = self.bash("keel toggle all on && keel toggle guard off")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])
        self.assertEqual({}, self.hook("session-start", {"cwd": str(self.root)}))

    def test_guard_off_keeps_gate(self):
        self.cli("toggle", "guard", "off")
        self.assertEqual({}, self.bash("rm -rf ~"))
        self.assertIn("no test evidence", self.bash("git push")["systemMessage"])

    def test_repo_toggle_only_affects_repo(self):
        self.cli("toggle", "gate", "off", "--repo")
        self.assertEqual({}, self.bash("git push"))
        cfg = json.loads((self.root / ".keel" / "config.json").read_text())
        self.assertEqual("off", cfg["gate_mode"])

    def test_context_toggle(self):
        self.cli("toggle", "context", "off")
        self.assertEqual({}, self.hook("session-start", {"cwd": str(self.root)}))

    def test_editing_keel_config_asks_user(self):
        for p in (str(self.root / ".keel" / "config.json"), ".keel/config.json",
                  str(Path(self.tmp.name) / "cfg" / "keel" / "config.json")):
            with self.subTest(path=p):
                out = self.edit(p)
                self.assertEqual("ask", out["hookSpecificOutput"]["permissionDecision"])
        self.assertEqual({}, self.edit(str(self.root / "a.txt")))

    def test_bad_input_fails_open(self):
        proc = subprocess.run([sys.executable, str(HOOK), "pre-bash"], input="not json: git push",
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(0, proc.returncode)
        self.assertIn("ignored", proc.stderr)


class PrePushTest(RepoTestCase):
    """Real pushes to a local bare remote through the installed git hook."""

    def setUp(self):
        super().setUp()
        self.remote = Path(self.tmp.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True, capture_output=True)
        self.git("remote", "add", "origin", str(self.remote))
        self.env["HOME"] = str(Path(self.tmp.name) / "home")
        out = self.cli("prepush", "install")
        self.assertEqual(0, out.returncode, out.stderr)

    def push(self, *args):
        return subprocess.run(["git", "push", "-q", "origin", *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def remote_has(self, branch):
        return subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                              cwd=self.remote, capture_output=True).returncode == 0

    def commit(self, text):
        (self.root / "a.txt").write_text(text)
        self.git("commit", "-qam", text.strip())

    def test_hook_installed_and_launcher_written(self):
        hook = self.root / ".git" / "hooks" / "pre-push"
        self.assertIn("keel-prepush", hook.read_text())
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertTrue((Path(self.env["HOME"]) / ".local" / "bin" / "keel").exists())
        self.assertIn("đã cài", self.cli("prepush", "status").stdout)

    def test_push_without_evidence_warns(self):
        p = self.push("feat/x")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertIn("chưa có evidence", p.stderr)
        self.assertTrue(self.remote_has("feat/x"))

    def test_hook_falls_back_without_launcher(self):
        (Path(self.env["HOME"]) / ".local" / "bin" / "keel").unlink()
        p = self.push("feat/x")
        self.assertIn("chưa có evidence", p.stderr)

    def test_push_without_evidence_blocked_in_block_mode(self):
        self.cli("gate", "block")
        p = self.push("feat/x")
        self.assertEqual(1, p.returncode)
        self.assertIn("CHẶN", p.stderr)
        self.assertFalse(self.remote_has("feat/x"))

    def test_push_with_evidence_is_silent(self):
        self.cli("gate", "block")
        self.cli("evidence", "record", "--", "true")
        p = self.push("feat/x")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertNotIn("keel", p.stderr)

    def test_evidence_must_match_pushed_commit(self):
        self.cli("evidence", "record", "--", "true")
        self.commit("2\n")
        p = self.push("feat/x")
        self.assertIn("chưa có evidence", p.stderr)

    def test_evidence_for_other_branch_still_counts(self):
        self.cli("evidence", "record", "--", "true")       # evidence for feat/x
        self.git("switch", "-q", "-c", "feat/y")
        self.commit("y\n")
        self.cli("evidence", "record", "--", "true")       # latest.json now for feat/y
        self.cli("gate", "block")
        p = self.push("feat/x")                            # found in log.jsonl
        self.assertEqual(0, p.returncode, p.stderr)

    def test_force_push_protected_denied_even_in_warn_mode(self):
        self.git("switch", "-q", "main")
        self.assertEqual(0, self.push("main").returncode)  # gate warnings only
        self.git("commit", "-q", "--amend", "-m", "rewritten")
        p = self.push("--force", "main")
        self.assertEqual(1, p.returncode)
        self.assertIn("force push", p.stderr)

    def test_delete_protected_denied(self):
        self.push("main")
        p = self.push(":main")
        self.assertEqual(1, p.returncode)
        self.assertTrue(self.remote_has("main"))

    def test_force_on_feature_branch_warns(self):
        self.cli("evidence", "record", "--", "true")
        self.push("feat/x")
        self.git("commit", "-q", "--amend", "-m", "again")
        self.cli("evidence", "record", "--", "true")
        p = self.push("--force", "feat/x")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertIn("ghi đè lịch sử", p.stderr)

    def test_spike_branch_has_no_gates_but_guard_stays(self):
        self.cli("gate", "block")
        self.git("switch", "-q", "-c", "spike/idea")
        p = self.push("spike/idea")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertNotIn("keel", p.stderr)
        out = self.bash("git push -u origin spike/idea")
        self.assertEqual({}, out)
        self.assertEqual("deny", self.bash("rm -rf ~")["hookSpecificOutput"]["permissionDecision"])

    def test_worktree_branch_is_read(self):
        wt = Path(self.tmp.name) / "wt"
        self.git("worktree", "add", "-q", "-b", "feat/wt", str(wt))
        self.assertEqual("feat/wt", kl.current_branch(wt))
        self.assertEqual(wt.resolve(), kl.repo_root(wt))

    def test_master_switch_off_lets_everything_through(self):
        self.cli("gate", "block")
        self.cli("toggle", "all", "off")
        p = self.push("feat/x")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertNotIn("keel", p.stderr)

    def test_tags_are_not_checked(self):
        self.cli("gate", "block")
        self.git("tag", "v1")
        self.assertEqual(0, self.push("v1").returncode)

    def test_chain_existing_hook(self):
        self.cli("prepush", "uninstall")
        hook = self.root / ".git" / "hooks" / "pre-push"
        hook.write_text("#!/bin/sh\ncat >/dev/null\necho prev-ran >&2\nexit ${PREV_RC:-0}\n")
        hook.chmod(0o755)
        self.assertNotEqual(0, self.cli("prepush", "install").returncode)
        self.assertEqual(0, self.cli("prepush", "install", "--chain").returncode)
        p = self.push("feat/x")
        self.assertIn("prev-ran", p.stderr)
        self.assertIn("chưa có evidence", p.stderr)
        self.env["PREV_RC"] = "3"
        self.assertNotEqual(0, self.push("feat/x").returncode)
        self.cli("prepush", "uninstall")
        self.assertIn("prev-ran", hook.read_text())

    def test_refuses_custom_hooks_path(self):
        self.cli("prepush", "uninstall")
        self.git("config", "core.hooksPath", ".husky")
        out = self.cli("prepush", "install")
        self.assertNotEqual(0, out.returncode)
        self.assertIn("core.hooksPath", out.stderr)

    def test_push_with_secret_is_refused_even_in_warn_mode(self):
        (self.root / "cfg.py").write_text(f"T = '{FAKE['slack']}'\n")
        self.git("add", "cfg.py")
        self.git("commit", "-qm", "oops")
        p = self.push("feat/x")
        self.assertEqual(1, p.returncode, p.stderr)
        self.assertIn("secret", p.stderr)
        self.assertIn("cfg.py:1", p.stderr)
        self.assertFalse(self.remote_has("feat/x"))

    def test_claude_push_no_verify_is_a_gate(self):
        self.assertIn("systemMessage", self.bash("git push --no-verify origin feat/x"))
        self.cli("gate", "block")
        out = self.bash("git push --no-verify origin feat/x")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])


class PhaseTwoTest(RepoTestCase):
    """Affected-test selection, mutation testing and bug proofs on a small package."""

    def setUp(self):
        super().setUp()
        w = lambda rel, text: (self.root / rel).parent.mkdir(parents=True, exist_ok=True) or \
            (self.root / rel).write_text(text)
        self.w = w
        w("pkg/__init__.py", "")
        w("tests/__init__.py", "")
        w("pkg/age.py", "# boundary lives here\ndef is_adult(age):\n    return age >= 18\n")
        w("pkg/greet.py", "from .age import is_adult\n\n\ndef greet(n, a):\n"
                          "    return f'Hi {n}' if is_adult(a) else 'Hi kid'\n")
        w("pkg/other.py", "def add(a, b):\n    return a + b\n")
        w("tests/test_greet.py", "import unittest\nfrom pkg.greet import greet\n\n\nclass T(unittest.TestCase):\n"
                                 "    def test_adult(self):\n        self.assertEqual('Hi A', greet('A', 30))\n\n"
                                 "    def test_kid(self):\n        self.assertEqual('Hi kid', greet('B', 5))\n")
        w("tests/test_other.py", "import unittest\nfrom pkg.other import add\n\n\nclass T(unittest.TestCase):\n"
                                 "    def test_add(self):\n        self.assertEqual(3, add(1, 2))\n")
        w(".keel/config.json", '{"test_command": "%s -m unittest -q"}' % sys.executable)
        self.git("add", "-A")
        self.git("commit", "-qm", "pkg")
        self.base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                                   text=True).stdout.strip()

    def affected(self, *extra):
        out = self.cli("affected", "--base", self.base, "--json", *extra)
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout[: out.stdout.rindex("}") + 1])

    def test_transitive_relative_import_selects_only_importers(self):
        self.w("pkg/age.py", "def is_adult(age):\n    return age >= 21\n")
        sel = self.affected()
        self.assertFalse(sel["full"])
        self.assertEqual(["tests/test_greet.py"], sel["tests"])
        self.assertIn("tests/test_greet.py", sel["command"])

    def test_unrelated_change_selects_nothing_and_untracked_test_is_selected(self):
        self.w("README.md", "docs\n")
        self.assertEqual([], self.affected()["tests"])
        self.w("tests/test_new.py", "import unittest\n")
        self.assertEqual(["tests/test_new.py"], self.affected()["tests"])

    def test_config_changes_run_everything(self):
        self.w("pyproject.toml", "[project]\nname='x'\n")
        self.assertTrue(self.affected()["full"])

    def test_conftest_covers_its_folder(self):
        self.w("tests/conftest.py", "from pkg import other\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "conftest")
        self.base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                                   text=True).stdout.strip()
        self.w("pkg/other.py", "def add(a, b):\n    return b + a\n")
        self.assertEqual(["tests/test_greet.py", "tests/test_other.py"], self.affected()["tests"])

    def test_src_layout(self):
        self.w("src/lib2/__init__.py", "")
        self.w("src/lib2/core.py", "X = 1\n")
        self.w("tests/test_core.py", "from lib2.core import X\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "src")
        self.base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                                   text=True).stdout.strip()
        self.w("src/lib2/core.py", "X = 2\n")
        self.assertEqual(["tests/test_core.py"], self.affected()["tests"])

    def test_selective_command(self):
        import affected as af
        self.assertEqual("uv run pytest -q a.py b.py", af.selective_command("uv run pytest -q", ["a.py", "b.py"]))
        self.assertEqual("python3 -m unittest a.py", af.selective_command("python3 -m unittest discover -s t", ["a.py"]))
        self.assertIsNone(af.selective_command("npm test", ["a.py"]))

    def test_affected_run_exit_code(self):
        self.w("pkg/age.py", "def is_adult(age):\n    return age >= 99\n")
        out = self.cli("affected", "--base", self.base, "--run")
        self.assertNotEqual(0, out.returncode)
        self.assertIn("không ghi evidence", out.stdout)
        self.assertFalse((self.root / ".keel" / "evidence").exists())

    def mutate(self, *extra):
        out = self.cli("mutate", "--base", self.base, "--json", "--timeout", "30", *extra)
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout)

    def test_mutation_finds_untested_boundary_and_restores_file(self):
        new = "# boundary lives here\ndef is_adult(age):\n    return age >= 18 and age < 150  # upper\n"
        self.w("pkg/age.py", new)
        rep = self.mutate()
        self.assertGreater(rep["total"], 3)
        survived = {s["mutation"] for s in rep["survived"]}
        self.assertIn("18 → 19", survived)             # no test at exactly 18
        self.assertNotIn(">= → <", survived)           # the flipped comparison is caught
        self.assertEqual(new, (self.root / "pkg" / "age.py").read_text())   # comments kept, bytes equal
        self.assertEqual([], list((self.root / ".keel/cache/mutate-backup").rglob("*.orig")))

    def test_mutation_score_rises_with_a_boundary_test(self):
        self.w("pkg/age.py", "# boundary lives here\ndef is_adult(age):\n    return 18 <= age\n")
        weak = self.mutate()
        self.assertIn("18 → 19", {s["mutation"] for s in weak["survived"]})
        self.w("tests/test_edge.py", "import unittest\nfrom pkg.age import is_adult\n\n\nclass T(unittest.TestCase):\n"
                                     "    def test_18(self):\n        self.assertTrue(is_adult(18))\n"
                                     "        self.assertFalse(is_adult(17))\n")
        strong = self.mutate()
        self.assertGreater(strong["score"], weak["score"])
        self.assertEqual([], strong["survived"])

    def test_mutation_restores_leftover_backup(self):
        orig = (self.root / "pkg" / "other.py").read_text()
        b = self.root / ".keel/cache/mutate-backup/pkg/other.py.orig"
        b.parent.mkdir(parents=True)
        b.write_text(orig)
        (self.root / "pkg" / "other.py").write_text("def add(a, b):\n    return a - b\n")  # crash leftover
        rep = self.mutate()
        self.assertEqual(["pkg/other.py"], rep["restored"])
        self.assertEqual(orig, (self.root / "pkg" / "other.py").read_text())

    def test_mutation_skips_untested_and_red_files(self):
        self.w("pkg/lonely.py", "def f(x):\n    return x > 1\n")
        self.w("pkg/other.py", "def add(a, b):\n    return a * b\n")      # breaks test_other
        rep = self.mutate()
        reasons = {s["file"]: s["reason"] for s in rep["skipped"]}
        self.assertIn("không test nào", reasons["pkg/lonely.py"])
        self.assertIn("fail sẵn", reasons["pkg/other.py"])

    def test_proofs_confirm_and_reject(self):
        proofs = self.root / ".keel" / "proofs"
        proofs.mkdir(parents=True)
        (proofs / "test_proof_bug.py").write_text(
            "import unittest\nfrom pkg.age import is_adult\n\n\nclass P(unittest.TestCase):\n"
            "    def test_17_is_minor(self):\n        self.assertFalse(is_adult(17.5))\n"
            "    def test_dummy(self):\n        self.assertTrue(is_adult(18))\n")
        (proofs / "test_proof_ok.py").write_text(
            "import unittest\nfrom pkg.age import is_adult\n\n\nclass P(unittest.TestCase):\n"
            "    def test_30(self):\n        self.assertTrue(is_adult(30))\n")
        (proofs / "test_proof_broken.py").write_text("import nope_missing_module\n")
        self.w("pkg/age.py", "def is_adult(age):\n    return age >= 17\n")    # the bug
        out = json.loads(self.cli("proof", "run", "--json").stdout)
        verdicts = {Path(r["proof"]).name: r["verdict"] for r in out}
        self.assertEqual({"test_proof_bug.py": "confirmed", "test_proof_ok.py": "not-reproduced",
                          "test_proof_broken.py": "error"}, verdicts)

    def test_gitignore_upgrade(self):
        (self.root / ".keel" / ".gitignore").write_text("evidence/\nhandoff/\n")
        kl.ensure_keel_dir(self.root)
        text = (self.root / ".keel" / ".gitignore").read_text()
        self.assertIn("cache/", text)
        self.assertIn("proofs/", text)


class KeelCliUiTest(RepoTestCase):
    """The `keel` launcher (Claude Code dressed as Keel) and its status line."""

    def statusline(self, payload):
        proc = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "statusline.py")],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env={**self.env, "NO_COLOR": "1"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout.strip()

    def test_statusline_items(self):
        plan = self.root / ".keel" / "plans" / "261130-x" / "plan.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("# X\n\nStatus: in-progress\n\n- [x] T1\n- [ ] T2\n- [ ] T3\n")
        line = self.statusline({"workspace": {"current_dir": str(self.root)},
                                "model": {"display_name": "Opus 5.5"},
                                "context_window": {"used_percentage": 41.6}, "cost": {"total_cost_usd": 0.5}})
        self.assertEqual("⚓ keel │ repo ⎇ feat/x │ ✗ chưa test │ gate warn │ plan 1/3 │ Opus 5.5 │ ctx 42% │ $0.50", line)
        self.cli("evidence", "record", "--", "true")
        line = self.statusline({"workspace": {"current_dir": str(self.root)}})
        self.assertIn("✓ test ", line)
        self.git("switch", "-q", "-c", "spike/y")
        self.assertIn("gate khám phá", self.statusline({"cwd": str(self.root)}))

    def test_statusline_outside_repo_and_bad_input(self):
        self.assertEqual("⚓ keel", self.statusline({"cwd": self.tmp.name}))
        proc = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "statusline.py")], input="{bad",
                              capture_output=True, text=True, env=self.env)
        self.assertEqual("⚓ keel", proc.stdout.strip())

    def test_statusline_items_configurable(self):
        cfg_dir = Path(self.tmp.name) / "cfg" / "keel"
        cfg_dir.mkdir(parents=True)
        (cfg_dir / "cli.json").write_text(json.dumps({"statusline": {"items": ["model", "brand"],
                                                                     "brand": "KEEL"}}))
        self.assertEqual("Haiku │ KEEL", self.statusline({"cwd": str(self.root), "model": {"display_name": "Haiku"}}))

    def test_head_sha_fast_matches_git(self):
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        self.assertEqual(sha, kl.head_sha_fast(self.root))
        self.git("pack-refs", "--all")
        self.assertEqual(sha, kl.head_sha_fast(self.root))
        wt = Path(self.tmp.name) / "wt2"
        self.git("worktree", "add", "-q", "-b", "feat/wt2", str(wt))
        self.assertEqual(sha, kl.head_sha_fast(wt))

    def launch(self, *args, env=None):
        proc = subprocess.run([sys.executable, str(CLI), *args, "--dry-run"], cwd=self.root,
                              capture_output=True, text=True, env={**self.env, **(env or {})})
        return proc

    def test_bare_keel_launches_with_session_settings(self):
        proc = self.launch("-c", "--permission-mode", "plan")
        self.assertEqual(0, proc.returncode, proc.stderr)
        d = json.loads(proc.stdout)
        self.assertEqual(["claude", "--settings"], d["command"][:2])
        self.assertEqual(["-c", "--permission-mode", "plan"], d["command"][3:])
        self.assertIn("statusline.py", d["settings"]["statusLine"]["command"])
        self.assertEqual("replace", d["settings"]["spinnerVerbs"]["mode"])
        self.assertEqual("keel", d["settings"]["outputStyle"])
        self.assertTrue(Path(d["command"][2]).exists())

    def test_profiles(self):
        d = json.loads(self.launch("-P", "sonnet").stdout)
        self.assertEqual(["--model", "sonnet"], d["command"][3:5])
        missing = self.launch("-P", "deepseek")
        self.assertNotEqual(0, missing.returncode)
        self.assertIn("DEEPSEEK_API_KEY", missing.stderr)
        no_model = self.launch("-P", "deepseek", env={"DEEPSEEK_API_KEY": "k"})
        self.assertIn("chưa có tên model", no_model.stderr)
        ok = json.loads(self.launch("--profile=deepseek", env={"DEEPSEEK_API_KEY": "secret-k",
                                                               "DEEPSEEK_MODEL": "ds-x"}).stdout)
        self.assertEqual("https://api.deepseek.com/anthropic", ok["env"]["ANTHROPIC_BASE_URL"])
        self.assertEqual("***", ok["env"]["ANTHROPIC_AUTH_TOKEN"])   # never printed
        self.assertNotIn("secret-k", json.dumps(ok))
        self.assertNotIn("--model", ok["command"])
        self.assertNotEqual(0, self.launch("-P", "nope").returncode)

    def test_ccs_profile_runs_ccs_with_the_shim(self):
        fake = Path(self.tmp.name) / "bin"
        fake.mkdir()
        for tool in ("ccs", "claude"):
            (fake / tool).write_text("#!/bin/sh\n")
            (fake / tool).chmod(0o755)
        env = {"PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "CCS_CLAUDE_PATH": ""}
        proc = self.launch("-P", "ccs", "-c", env=env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        d = json.loads(proc.stdout)
        self.assertEqual(["ccs", "claude", "-c"], d["command"])
        self.assertNotIn("--settings", d["command"])          # ccs would strip it anyway
        launcher = Path(d["env"]["CCS_CLAUDE_PATH"])
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertIn("ccs_shim.py", launcher.read_text())
        self.assertEqual(str(fake / "claude"), d["env"]["KEEL_REAL_CLAUDE"])
        self.assertIn("statusLine", json.loads(Path(d["env"]["KEEL_CCS_SETTINGS"]).read_text()))
        self.assertNotIn("ANTHROPIC_BASE_URL", d["env"])       # routing stays ccs's

    def picker(self, answer, *args, cfg=None):
        if cfg is not None:
            path = Path(self.tmp.name) / "cfg" / "keel" / "cli.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cfg))
        fake = Path(self.tmp.name) / "pbin"
        fake.mkdir(exist_ok=True)
        for tool in ("ccs", "claude"):
            (fake / tool).write_text("#!/bin/sh\n")
            (fake / tool).chmod(0o755)
        (fake / "my-run").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.tmp.name}/ran"\n')
        (fake / "my-run").chmod(0o755)
        env = {**self.env, "KEEL_PICKER": "1", "CCS_CLAUDE_PATH": "",
               "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"}
        return subprocess.run([sys.executable, str(CLI), *args, "--dry-run"], cwd=self.root, input=answer,
                              capture_output=True, text=True, env=env)

    def test_bare_keel_asks_which_profile(self):
        proc = self.picker("2\n")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("1  keel ", proc.stdout)
        self.assertIn("2  keel -P ccs", proc.stdout)
        d = json.loads(proc.stdout[proc.stdout.index("{"):])
        self.assertEqual("ccs", d["profile"])
        self.assertEqual("default", json.loads(self.picker("\n").stdout.split("› ", 1)[1])["profile"])

    def test_picker_quits_and_reasks(self):
        self.assertEqual(130, self.picker("q\n").returncode)
        self.assertEqual(130, self.picker("").returncode)        # end of input
        again = self.picker("9\n1\n")
        self.assertIn("chọn 1–2", again.stdout)
        self.assertEqual(0, again.returncode)

    def test_picker_runs_a_command_entry_with_the_arguments(self):
        cfg = {"picker": ["default", {"run": "my-run", "label": "Mine"}, "ccs", "nope"]}
        proc = self.picker("2\n", "-c", cfg=cfg)
        self.assertNotIn("nope", proc.stdout)                   # an unknown profile is not offered
        self.assertIn("2  my-run", proc.stdout)
        self.assertEqual(["-c"], (Path(self.tmp.name) / "ran").read_text().split())   # Keel's own flags stay

    def test_profile_flag_or_short_picker_skips_the_menu(self):
        self.assertNotIn("mở phiên nào", self.picker("", "-P", "sonnet").stdout)
        one = self.picker("", cfg={"picker": ["default"]})
        self.assertEqual(0, one.returncode)
        self.assertNotIn("mở phiên nào", one.stdout)

    def test_ccs_profile_refuses_base_url_and_unknown_via(self):
        path = Path(self.tmp.name) / "cfg" / "keel" / "cli.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"profiles": {"bad": {"via": "ccs", "base_url": "http://x"},
                                                 "odd": {"via": "nope"}}}))
        self.assertIn("base_url", self.launch("-P", "bad").stderr)
        self.assertIn("via='nope'", self.launch("-P", "odd").stderr)

    def test_cli_config_overrides_and_init(self):
        self.assertEqual(0, self.cli("cli", "init").returncode)
        path = Path(self.tmp.name) / "cfg" / "keel" / "cli.json"
        data = json.loads(path.read_text())
        self.assertIn("_note", data)
        data["profile"] = "haiku"
        data["spinner_verbs"] = ["Đang chèo"]
        data["output_style"] = None
        data["claude_args"] = ["--verbose"]
        path.write_text(json.dumps(data))
        d = json.loads(self.launch().stdout)
        self.assertEqual("haiku", d["profile"])
        self.assertEqual(["Đang chèo"], d["settings"]["spinnerVerbs"]["verbs"])
        self.assertNotIn("outputStyle", d["settings"])
        self.assertIn("--verbose", d["command"])
        self.assertNotEqual(0, self.cli("cli", "init").returncode)      # no overwrite without --force

    def test_subcommands_and_help_still_work(self):
        self.assertIn("affected", self.cli("-h").stdout)
        self.assertEqual(0, self.cli("status").returncode)

    def test_output_style_ships_with_plugin(self):
        text = (PLUGIN / "output-styles" / "keel.md").read_text()
        self.assertIn("name: keel", text)
        self.assertIn("keep-coding-instructions: true", text)


class KeelCcsTest(unittest.TestCase):
    """`keel ccs`: a thin menu over the ccs / CLIProxy commands. Keel never reads or prints a token."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "home"
        self.log = base / "ccs.log"
        fake = base / "bin"
        fake.mkdir()
        (fake / "ccs").write_text(f'#!/bin/sh\necho "$*" >> "{self.log}"\necho "ccs ran: $*"\n'
                                  'case "$*" in "cliproxy quota") exit 3;; esac\n')
        (fake / "ccs").chmod(0o755)
        self.env = {**os.environ, "HOME": str(self.home), "XDG_CONFIG_HOME": str(base / "cfg"),
                    "KEEL_STATE_DIR": str(base / "state"), "NO_COLOR": "1",
                    "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"}

    def tearDown(self):
        self.tmp.cleanup()

    def ccs(self, *args, answer=""):
        return subprocess.run([sys.executable, str(CLI), "ccs", *args], input=answer,
                              capture_output=True, text=True, env=self.env)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_direct_commands_map_to_ccs(self):
        for args, want in [(["ui"], ["config"]),
                           (["start"], ["cliproxy start"]), (["stop"], ["cliproxy stop"]),
                           (["restart"], ["cliproxy restart"]), (["doctor"], ["doctor --fix"]),
                           (["accounts"], ["claude --accounts"]), (["accounts", "codex"], ["codex --accounts"]),
                           (["auth", "codex"], ["codex --auth"]),
                           (["auth", "claude", "--paste"], ["claude --auth --paste-callback"])]:
            self.log.unlink(missing_ok=True)
            proc = self.ccs(*args)
            self.assertEqual(0, proc.returncode, (args, proc.stderr))
            self.assertEqual(want, self.calls(), args)

    def test_status_runs_status_then_quota_and_keeps_the_failure_code(self):
        proc = self.ccs("status")
        self.assertEqual(["cliproxy status", "cliproxy quota"], self.calls())
        self.assertEqual(3, proc.returncode)

    def test_refuses_unknown_provider_and_second_account_flags(self):
        self.assertNotEqual(0, self.ccs("auth", "claude;rm").returncode)
        self.assertNotEqual(0, self.ccs("auth", "claude", "--add").returncode)
        self.assertNotEqual(0, self.ccs("auth").returncode)
        self.assertEqual([], self.calls())

    def test_without_ccs_says_how_to_get_it(self):
        self.env["PATH"] = "/usr/bin:/bin"
        proc = self.ccs("status")
        self.assertEqual(1, proc.returncode)
        self.assertIn("chưa cài ccs", proc.stderr)

    def test_menu_runs_actions_until_quit(self):
        proc = self.ccs(answer="2\n4\n2\n9\nq\n")        # status · auth → codex · bad choice · quit
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(["cliproxy status", "cliproxy quota", "codex --auth"], self.calls())
        self.assertIn("Mở trang quản lý", proc.stdout)
        self.assertIn("chọn 1–", proc.stdout)
        self.assertEqual(0, self.ccs(answer="").returncode)          # end of input quits

    def test_menu_header_shows_whether_the_proxy_listens(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        self.addCleanup(srv.close)
        cfg = self.home / ".ccs" / "cliproxy" / "config.yaml"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(f'api-keys:\n  - "sk-secret"\nhost: "127.0.0.1"\nport: {srv.getsockname()[1]}\n')
        up = self.ccs(answer="q\n").stdout
        self.assertIn(f"đang chạy (127.0.0.1:{srv.getsockname()[1]})", up)
        self.assertNotIn("sk-secret", up)
        srv.close()
        self.assertIn("chưa chạy", self.ccs(answer="q\n").stdout)

    def test_guide_opens_the_html_page_with_the_proxy_port_even_without_ccs(self):
        opened = Path(self.tmp.name) / "opened"
        browser = Path(self.tmp.name) / "browser"
        browser.write_text(f'#!/bin/sh\necho "$1" > "{opened}"\n')
        browser.chmod(0o755)
        cfg = self.home / ".ccs" / "cliproxy" / "config.yaml"
        cfg.parent.mkdir(parents=True)
        cfg.write_text("port: 9411\n")
        path = self.env["PATH"]
        self.env.update({"BROWSER": str(browser), "PATH": "/usr/bin:/bin"})
        proc = self.ccs("guide")
        self.env["PATH"] = path
        self.assertEqual(0, proc.returncode, proc.stderr)
        url = opened.read_text().strip()
        self.assertTrue(url.startswith("file://") and url.endswith("ccs.html?port=9411"), url)
        page = (PLUGIN / "docs" / "ccs.html").read_text()
        self.assertIn("<title>", page)
        self.assertIn("keel ccs auth", page)
        self.assertNotIn("--add", page.split("<script")[0].replace("(--add)", ""))  # only named in the limits note
        self.assertIn("Mở hướng dẫn", self.ccs(answer="q\n").stdout)

    def fake_npm(self, rc=0):
        npm_dir = Path(self.tmp.name) / "npmbin"
        npm_dir.mkdir(exist_ok=True)
        (npm_dir / "npm").write_text(f'#!/bin/sh\necho "$*" >> "{self.log}.npm"\nexit {rc}\n')
        (npm_dir / "npm").chmod(0o755)
        return npm_dir

    def test_install_runs_npm_global_install_without_a_shell(self):
        npm_dir = self.fake_npm()
        self.env["PATH"] = f"{npm_dir}{os.pathsep}/usr/bin:/bin"          # no ccs yet
        for action in ("install", "update"):
            proc = self.ccs(action)
            self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(["install -g @kaitranntt/ccs@latest"] * 2,
                         Path(f"{self.log}.npm").read_text().splitlines())
        self.assertIn("chưa có trong PATH", proc.stdout)
        self.assertIn("keel ccs auth claude", proc.stdout)

    def test_install_without_npm_or_with_npm_error(self):
        self.env["PATH"] = "/nonexistent"
        proc = subprocess.run(["/bin/sh", "-c", f'"{sys.executable}" "{CLI}" ccs install'],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(1, proc.returncode)
        self.assertIn("Node.js 18+", proc.stderr)
        self.env["PATH"] = f"{self.fake_npm(rc=243)}{os.pathsep}/usr/bin:/bin"
        proc = self.ccs("install")
        self.assertEqual(243, proc.returncode)
        self.assertIn("EACCES", proc.stderr)

    def test_missing_ccs_points_to_keel_ccs_install(self):
        self.env["PATH"] = "/usr/bin:/bin"
        self.assertIn("keel ccs install", self.ccs("status").stderr)

    def test_install_cli_with_ccs(self):
        npm_dir = self.fake_npm()
        self.env["PATH"] = f"{npm_dir}{os.pathsep}/usr/bin:/bin"
        proc = subprocess.run([sys.executable, str(CLI), "install-cli", "--with-ccs"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertTrue((self.home / ".local" / "bin" / "keel").exists())
        self.assertEqual(["install -g @kaitranntt/ccs@latest"], Path(f"{self.log}.npm").read_text().splitlines())
        plain = subprocess.run([sys.executable, str(CLI), "install-cli"], capture_output=True, text=True,
                               env=self.env)
        self.assertIn("keel ccs install", plain.stdout)

    def test_listed_in_keel_help(self):
        proc = subprocess.run([sys.executable, str(CLI), "-h"], capture_output=True, text=True, env=self.env)
        self.assertIn("ccs", proc.stdout)
        own = self.ccs("-h")
        self.assertEqual(0, own.returncode, own.stderr)
        self.assertIn("keel ccs auth", own.stdout)


class CcsShimTest(unittest.TestCase):
    """ccs_shim: the `claude` ccs starts when Keel launches through a ccs profile."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        # a fake claude that records its args and the settings file it was given
        self.claude = self.dir / "claude"
        self.claude.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$@" > "{self.dir}/args"\n'
            'prev=""; for a in "$@"; do\n'
            f'  if [ "$prev" = "--settings" ]; then cp "$a" "{self.dir}/seen.json"; '
            f'stat -c %a "$a" > "{self.dir}/mode"; fi; prev="$a"; done\n'
            "exit 7\n")
        self.claude.chmod(0o755)
        self.keel = self.dir / "keel.json"
        self.keel.write_text(json.dumps({"statusLine": {"type": "command", "command": "k"},
                                         "outputStyle": "keel", "env": {"A": "keel", "B": "keel"}}))
        self.state = self.dir / "state"

    def run_shim(self, *args):
        env = {**os.environ, "KEEL_REAL_CLAUDE": str(self.claude), "KEEL_CCS_SETTINGS": str(self.keel),
               "KEEL_CCS_STATE_DIR": str(self.state)}
        return subprocess.run([sys.executable, str(PLUGIN / "scripts" / "ccs_shim.py"), *args],
                              env=env, capture_output=True, text=True)

    def test_merges_keel_under_ccs_and_removes_the_file(self):
        ccs = self.dir / "ccs.json"
        ccs.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:1", "B": "ccs"},
                                   "outputStyle": "ccs-style"}))
        before = ccs.read_text()
        proc = self.run_shim("--plugin-dir", "x", "--settings", str(ccs), "-c")
        self.assertEqual(7, proc.returncode, proc.stderr)      # claude's exit code comes back
        seen = json.loads((self.dir / "seen.json").read_text())
        self.assertEqual("k", seen["statusLine"]["command"])   # Keel's look
        self.assertEqual("ccs-style", seen["outputStyle"])     # ccs wins a key it sets
        self.assertEqual({"A": "keel", "B": "ccs", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1"}, seen["env"])
        self.assertEqual("600", (self.dir / "mode").read_text().strip())
        args = (self.dir / "args").read_text().split("\n")
        self.assertEqual(["--plugin-dir", "x", "--settings"], args[:3])
        self.assertNotEqual(str(ccs), args[3])
        self.assertEqual("-c", args[4])
        self.assertEqual(before, ccs.read_text())               # ccs's own file is never edited
        self.assertEqual([], list(self.state.glob("ccs-settings-*.json")))   # token file gone

    def test_settings_equals_spelling(self):
        ccs = self.dir / "ccs.json"
        ccs.write_text("{}")
        self.run_shim(f"--settings={ccs}")
        args = (self.dir / "args").read_text().split("\n")
        self.assertTrue(args[0].startswith("--settings="))
        self.assertNotEqual(f"--settings={ccs}", args[0])

    def test_subcommand_without_settings_passes_through(self):
        proc = self.run_shim("doctor")
        self.assertEqual(7, proc.returncode)
        self.assertEqual("doctor", (self.dir / "args").read_text().strip())
        self.assertFalse(self.state.exists())

    def test_sweeps_stale_token_files(self):
        self.state.mkdir()
        old = self.state / "ccs-settings-old.json"
        old.write_text("{}")
        os.utime(old, (0, 0))
        ccs = self.dir / "ccs.json"
        ccs.write_text("{}")
        self.run_shim("--settings", str(ccs))
        self.assertFalse(old.exists())

    def test_refuses_to_call_itself(self):
        shim = PLUGIN / "scripts" / "ccs_shim.py"
        env = {**os.environ, "KEEL_REAL_CLAUDE": str(shim), "PATH": str(self.dir / "empty")}
        proc = subprocess.run([sys.executable, str(shim), "x"], env=env, capture_output=True, text=True)
        self.assertEqual(127, proc.returncode)


class CliTest(RepoTestCase):
    def test_plan_goal_turns_done_items_into_one_goal_line(self):
        name = Path(self.cli("plan", "new", "csv").stdout.strip()).parent.name
        self.assertEqual(1, self.cli("plan", "goal", name).returncode)          # template placeholder only
        plan = self.root / ".keel" / "plans" / name / "plan.md"
        text = plan.read_text().replace(
            "- [ ] ... — verified by: `...`",
            "- [ ] CSV import skips duplicate rows — verified by: `pytest tests/test_import.py`\n"
            "- [x] Old rows untouched — verified by: `pytest tests/test_old.py -q`\n"
            "- [ ] Docs mention the flag")
        plan.write_text(text)
        proc = self.cli("plan", "goal", name, "--turns", "12")
        self.assertEqual(0, proc.returncode, proc.stderr)
        line = proc.stdout.strip()
        self.assertEqual(1, len(line.splitlines()))
        self.assertTrue(line.startswith("/goal "))
        for part in ("CSV import skips duplicate rows", "`pytest tests/test_import.py`",
                     "`pytest tests/test_old.py -q`", "Docs mention the flag", "stop after 12 turns",
                     "output", name):
            self.assertIn(part, line)
        self.assertIn("Docs mention the flag", proc.stderr)                   # no command: warned
        self.assertNotEqual(0, self.cli("plan", "goal", "nope").returncode)

    def test_plan_lifecycle(self):
        out = self.cli("plan", "new", "Add Retry Logic", "--title", "Add retry")
        self.assertEqual(0, out.returncode, out.stderr)
        plan = Path(out.stdout.strip())
        self.assertTrue(plan.exists())
        self.assertIn("# Add retry", plan.read_text())
        name = plan.parent.name
        self.assertTrue(name.endswith("-add-retry-logic"))
        self.assertIn("draft", self.cli("plan", "list").stdout)
        self.cli("plan", "status", name, "approved")
        self.assertIn("Status: approved", plan.read_text())
        self.assertEqual([(name, "approved")], kl.active_plans(self.root))
        self.cli("plan", "status", name, "done")
        self.assertEqual([], kl.active_plans(self.root))

    def test_evidence_status_exit_codes(self):
        self.assertEqual(1, self.cli("evidence", "status").returncode)
        self.cli("evidence", "record", "--", "echo", "ok")
        self.assertEqual(0, self.cli("evidence", "status").returncode)

    def test_evidence_is_gitignored_and_does_not_dirty_tree(self):
        self.cli("evidence", "record", "--", "true")
        self.assertIn("evidence/", (self.root / ".keel" / ".gitignore").read_text())
        self.assertFalse(kl.tree_dirty(self.root))
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root,
                                capture_output=True, text=True).stdout
        self.assertNotIn("evidence", status)

    def test_audit_summary(self):
        self.bash("rm -rf ~")
        out = self.cli("audit", "--days", "1")
        self.assertIn("deny:rm-rf-root", out.stdout)

    def test_doctor(self):
        self.assertEqual(0, self.cli("doctor").returncode)

    def test_toggle_flip_and_status(self):
        out = self.cli("status").stdout
        self.assertIn("Keel BẬT", out)
        self.assertIn("● guard", out)
        self.cli("toggle", "guard")                       # flip → off
        self.assertIn("○ guard", self.cli("status").stdout)
        self.cli("toggle", "guard")                       # flip → on
        self.assertIn("● guard", self.cli("status").stdout)
        self.cli("gate", "block")
        self.assertIn("(block)", self.cli("status").stdout)
        self.cli("toggle", "all", "off")
        self.assertIn("Keel TẮT", self.cli("status").stdout)
        user_cfg = json.loads((Path(self.tmp.name) / "cfg" / "keel" / "config.json").read_text())
        self.assertEqual({"enabled": False, "guard": {"enabled": True}, "gate_mode": "block"}, user_cfg)

    def test_init_python_uv_repo(self):
        (self.root / "pyproject.toml").write_text('[project]\nname="x"\ndependencies=["pytest"]\n')
        (self.root / "uv.lock").write_text("")
        (self.root / ".gitlab-ci.yml").write_text("t:\n  script:\n    - uv run pytest -q --cov\n")
        dry = self.cli("init", "--dry-run")
        self.assertEqual(0, dry.returncode, dry.stderr)
        self.assertIn("uv run pytest -q", dry.stdout)
        self.assertIn("CI chạy: uv run pytest -q --cov", dry.stdout)
        self.assertFalse((self.root / ".keel" / "config.json").exists())
        out = self.cli("init")
        self.assertEqual(0, out.returncode, out.stderr)
        cfg = json.loads((self.root / ".keel" / "config.json").read_text())
        self.assertEqual("uv run pytest -q", cfg["test_command"])
        self.assertIn("keel-prepush", (self.root / ".git" / "hooks" / "pre-push").read_text())
        self.assertTrue((Path(self.env["HOME"]) / ".local" / "bin" / "keel").exists())

    def test_init_keeps_existing_values_and_existing_hook(self):
        (self.root / "package.json").write_text('{"scripts": {"test": "vitest run"}}')
        (self.root / "pnpm-lock.yaml").write_text("")
        (self.root / ".keel").mkdir()
        (self.root / ".keel" / "config.json").write_text('{"test_command": "make ci"}')
        hook = self.root / ".git" / "hooks" / "pre-push"
        hook.write_text("#!/bin/sh\nexit 0\n")
        hook.chmod(0o755)
        out = self.cli("init")
        self.assertEqual(1, out.returncode)                      # hook exists, no --chain
        self.assertIn("--chain", out.stdout + out.stderr)
        self.assertEqual("make ci", json.loads((self.root / ".keel" / "config.json").read_text())["test_command"])
        self.assertEqual(0, self.cli("init", "--chain").returncode)
        self.cli("init", "--force", "--no-prepush")
        self.assertEqual("pnpm test", json.loads((self.root / ".keel" / "config.json").read_text())["test_command"])

    def test_init_detects_release_branches(self):
        remote = Path(self.tmp.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "--no-verify", "origin", "HEAD:refs/heads/release-feature-x")
        self.git("fetch", "-q", "origin")
        out = self.cli("init", "--no-prepush")
        self.assertIn("release-*", json.loads((self.root / ".keel" / "config.json").read_text())["protected_branches"])

    def test_state_json(self):
        st = json.loads(self.cli("state").stdout)
        self.assertEqual("feat/x", st["branch"])
        self.assertFalse(st["initialised"])
        self.assertFalse(st["evidence_ok"])
        self.git("switch", "-q", "-c", "spike/try")
        st = json.loads(self.cli("state").stdout)
        self.assertTrue(st["exploration"])
        self.assertEqual("off", st["gate_mode"])

    def test_session_start_suggests_init_and_explains_spike(self):
        ctx_text = self.hook("session-start", {"cwd": str(self.root)})["hookSpecificOutput"]["additionalContext"]
        self.assertIn("keel init", ctx_text)
        self.git("switch", "-q", "-c", "spike/try")
        ctx_text = self.hook("session-start", {"cwd": str(self.root)})["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Exploration branch", ctx_text)

    def test_bench_runs(self):
        out = self.cli("bench", "-n", "2", "--json")
        self.assertEqual(0, out.returncode, out.stderr)
        rows = json.loads(out.stdout)["rows"]
        self.assertEqual(9, len(rows))
        self.assertTrue(all(r["keel_ms"]["p50"] > 0 for r in rows))

    def test_toggle_rejects_unknown_part(self):
        self.assertNotEqual(0, self.cli("toggle", "nope", "on").returncode)

    def test_install_cli_respects_foreign_file(self):
        home = Path(self.tmp.name) / "home"
        (home / ".local" / "bin").mkdir(parents=True)
        self.env["HOME"] = str(home)
        out = self.cli("install-cli")
        self.assertEqual(0, out.returncode, out.stderr)
        launcher = home / ".local" / "bin" / "keel"
        self.assertIn("keel-launcher", launcher.read_text())
        self.assertTrue(os.access(launcher, os.X_OK))
        launcher.write_text("#!/bin/sh\necho mine\n")
        self.assertNotEqual(0, self.cli("install-cli").returncode)
        self.assertEqual("#!/bin/sh\necho mine\n", launcher.read_text())




class CiGateTest(RepoTestCase):
    """`keel ci check` / `keel ci init`: the fail-closed gate a pipeline runs."""

    def setUp(self):
        super().setUp()
        self.git("switch", "-q", "main")
        self.write("pkg/__init__.py", "")
        self.write("pkg/age.py", "def is_adult(age):\n    return age >= 18\n")
        self.write("tests/__init__.py", "")
        self.write("tests/test_age.py", "import unittest\nfrom pkg.age import is_adult\n\n\nclass T(unittest.TestCase):\n"
                   "    def test_adult(self):\n        self.assertTrue(is_adult(30))\n\n"
                   "    def test_kid(self):\n        self.assertFalse(is_adult(5))\n")
        self.base_policy({})
        self.git("switch", "-q", "feat/x")
        self.git("reset", "-q", "--hard", "main")
        for k in [k for k in self.env if k.startswith(("GITLAB_", "CI_", "GITHUB_"))]:
            self.env.pop(k)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def base_policy(self, ci, **top):
        """Commit a policy on main (the base the gate reads it from)."""
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=self.root, capture_output=True,
                                text=True).stdout.strip()
        self.git("switch", "-q", "main")
        cfg = {"test_command": f"{sys.executable} -m unittest -q", "ci": ci, **top}
        self.write(".keel/config.json", json.dumps(cfg))
        self.git("add", "-A")
        self.git("commit", "-qm", "policy")
        if branch and branch != "main":
            self.git("switch", "-q", branch)
            self.git("rebase", "-q", "main")

    def gate(self, *args, env=None):
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--base", "main", "--json", *args],
                              cwd=self.root, capture_output=True, text=True, env={**self.env, **(env or {})})
        data = None
        if proc.stdout.strip().startswith("{") or "{\n" in proc.stdout:
            data = json.loads(proc.stdout[proc.stdout.index("{\n"):])
        return proc.returncode, data, proc

    def status(self, data, name):
        return {r["name"]: r["status"] for r in data["results"]}[name]

    def commit(self, msg="change"):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def test_clean_change_passes_and_writes_junit(self):
        self.write("pkg/age.py", "def is_adult(age):\n    return age >= 18  # same\n")
        self.commit()
        report = Path(self.tmp.name) / "r.xml"
        rc, data, proc = self.gate("--junit", str(report))
        self.assertEqual(0, rc, proc.stdout + proc.stderr)
        self.assertTrue(data["passed"])
        self.assertIn('failures="0"', report.read_text())

    def test_failing_tests_block(self):
        self.write("pkg/age.py", "def is_adult(age):\n    return age > 99\n")
        self.commit()
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(data, "tests"))

    def test_zero_tests_block(self):
        # a runner that exits 0 without running anything (e.g. a wrong path or filter)
        self.base_policy({}, test_command=f"{sys.executable} -c \"print('Ran 0 tests in 0.000s')\"")
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertIn("không chạy test nào", {r["name"]: r["summary"] for r in data["results"]}["tests"])

    def test_forbidden_files_block_but_deleting_them_is_fine(self):
        self.write(".env", "SECRET=1\n")
        self.commit()
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(data, "forbidden"))
        self.git("rm", "-q", ".env")
        self.commit("remove")
        rc, data, _ = self.gate()
        self.assertEqual("pass", self.status(data, "forbidden"))

    def test_secrets_in_added_lines_block(self):
        self.write("pkg/settings.py", "TOKEN = '%s'\n" % FAKE["github"])
        self.commit("oops")
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(data, "secrets"))
        self.assertIn("pkg/settings.py", {r["name"]: r["summary"] for r in data["results"]}["secrets"])
        self.write("pkg/settings.py", "TOKEN = '%s'  # keel:allow-secret\n" % FAKE["github"])
        self.commit("mark as fake")
        rc, data, _ = self.gate()
        self.assertEqual("pass", self.status(data, "secrets"))

    def test_mr_cannot_loosen_its_own_policy(self):
        # the MR switches tests off and breaks the code: the base policy still runs the tests
        self.write(".keel/config.json", json.dumps({"test_command": "true", "ci": {"run_tests": False}}))
        self.write("pkg/age.py", "def is_adult(age):\n    return False\n")
        self.commit("sneaky")
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(data, "tests"))
        self.assertEqual("fail", self.status(data, "policy"))
        self.assertTrue(data["policy_source"].startswith("base"))

    def test_policy_change_allowed_with_label_on_gitlab_mr(self):
        self.write(".keel/config.json", json.dumps({"test_command": f"{sys.executable} -m unittest -q",
                                                     "ci": {"min_mutation_score": 0.5}}))
        self.commit("tighten")
        base = subprocess.run(["git", "rev-parse", "main"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        mr = {"GITLAB_CI": "true", "CI_MERGE_REQUEST_DIFF_BASE_SHA": base,
              "CI_MERGE_REQUEST_SOURCE_BRANCH_NAME": "feat/x", "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "main"}
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--json"], cwd=self.root,
                              capture_output=True, text=True, env={**self.env, **mr})
        data = json.loads(proc.stdout[proc.stdout.index("{\n"):])
        self.assertEqual("gitlab", data["platform"])
        self.assertEqual("fail", self.status(data, "policy"))
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--json"], cwd=self.root, capture_output=True,
                              text=True, env={**self.env, **mr, "CI_MERGE_REQUEST_LABELS": "bug,keel-policy-change"})
        data = json.loads(proc.stdout[proc.stdout.index("{\n"):])
        self.assertEqual("pass", self.status(data, "policy"))
        self.assertEqual(0, proc.returncode, proc.stdout)

    def test_push_pipeline_skips_policy_check(self):
        self.write(".github/workflows/x.yml", "name: x\n")
        self.commit()
        base = subprocess.run(["git", "rev-parse", "main"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        ev = Path(self.tmp.name) / "event.json"
        ev.write_text(json.dumps({"before": base}))
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--json"], cwd=self.root, capture_output=True,
                              text=True, env={**self.env, "GITHUB_ACTIONS": "true", "GITHUB_REF_NAME": "main",
                                              "GITHUB_EVENT_PATH": str(ev)})
        data = json.loads(proc.stdout[proc.stdout.index("{\n"):])
        self.assertEqual(("github", base), (data["platform"], data["base"]))
        self.assertEqual("skip", self.status(data, "policy"))

    def test_github_pr_reads_labels_and_base(self):
        remote = Path(self.tmp.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "--no-verify", "origin", "main")
        self.git("fetch", "-q", "origin")
        self.write(".keel/config.json", json.dumps({"test_command": f"{sys.executable} -m unittest -q"}))
        self.commit()
        ev = Path(self.tmp.name) / "event.json"
        ev.write_text(json.dumps({"pull_request": {"labels": [{"name": "keel-policy-change"}]}}))
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--json"], cwd=self.root, capture_output=True,
                              text=True, env={**self.env, "GITHUB_ACTIONS": "true", "GITHUB_BASE_REF": "main",
                                              "GITHUB_HEAD_REF": "feat/x", "GITHUB_EVENT_PATH": str(ev)})
        data = json.loads(proc.stdout[proc.stdout.index("{\n"):])
        self.assertEqual("feat/x", data["branch"])
        self.assertEqual("pass", self.status(data, "policy"))

    def test_plan_required_and_must_be_done(self):
        self.base_policy({"require_plan": ["feat/*"]})
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertIn("cần một plan", {r["name"]: r["summary"] for r in data["results"]}["plan"])
        self.write(".keel/plans/261130-x/plan.md", "# X\n\nStatus: in-progress\nBranch: feat/x\n\n- [x] T1\n- [ ] T2\n")
        self.commit("plan")
        rc, data, _ = self.gate()
        self.assertEqual("fail", self.status(data, "plan"))
        self.write(".keel/plans/261130-x/plan.md", "# X\n\nStatus: done\nBranch: feat/x\n\n- [x] T1\n- [x] T2\n")
        self.commit("done")
        rc, data, _ = self.gate()
        self.assertEqual("pass", self.status(data, "plan"))

    def test_mutation_threshold(self):
        self.base_policy({"min_mutation_score": 1.0})
        self.write("pkg/age.py", "# v2\ndef is_adult(age):\n    return 18 <= age\n")
        self.commit()
        rc, data, _ = self.gate()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(data, "mutation"))
        self.write("tests/test_edge.py", "import unittest\nfrom pkg.age import is_adult\n\n\nclass E(unittest.TestCase):\n"
                   "    def test_18(self):\n        self.assertTrue(is_adult(18))\n        self.assertFalse(is_adult(17))\n")
        self.commit("edge")
        rc, data, proc = self.gate()
        self.assertEqual("pass", self.status(data, "mutation"), proc.stdout)

    def test_internal_error_fails_closed(self):
        report = Path(self.tmp.name) / "r.xml"
        proc = subprocess.run([sys.executable, str(CLI), "ci", "check", "--base", "no-such-ref", "--junit", str(report)],
                              cwd=self.root, capture_output=True, text=True, env=self.env)
        self.assertEqual(2, proc.returncode)
        self.assertIn("fail-closed", proc.stderr)
        self.assertIn('failures="1"', report.read_text())

    def test_init_gitlab_vendors_keel_that_runs_standalone(self):
        out = self.cli("ci", "init", "--platform", "gitlab")
        self.assertEqual(0, out.returncode, out.stderr)
        yml = (self.root / ".keel" / "ci" / "keel.gitlab-ci.yml").read_text()
        self.assertIn("python3 .keel/ci/keel/keel.py ci check --junit keel-gate.xml", yml)
        self.assertIn('GIT_DEPTH: "0"', yml)
        vendored = self.root / ".keel" / "ci" / "keel"
        self.assertTrue((vendored / "ci_gate.py").exists())
        self.assertFalse((vendored / "bench.py").exists())
        self.commit("add keel ci")
        proc = subprocess.run([sys.executable, str(vendored / "keel.py"), "ci", "check", "--base", "main",
                               "--only", "tests", "--only", "forbidden"],
                              cwd=self.root, capture_output=True, text=True, env=self.env)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("KẾT QUẢ: QUA", proc.stdout)

    def test_init_github_writes_workflow(self):
        self.assertEqual(0, self.cli("ci", "init", "--platform", "github").returncode)
        wf = (self.root / ".github" / "workflows" / "keel.yml").read_text()
        self.assertIn("fetch-depth: 0", wf)
        self.assertIn("ci check", wf)
        # the policy label is read from the event payload, so labelling must fire a new run
        self.assertIn("types: [opened, synchronize, reopened, labeled, unlabeled]", wf)

    def test_repo_own_workflow_reruns_on_label(self):
        wf = (PLUGIN.parent.parent / ".github" / "workflows" / "keel.yml").read_text()
        self.assertIn("types: [opened, synchronize, reopened, labeled, unlabeled]", wf)
        self.assertNotEqual("", self.cli("ci", "init", "--platform", "github").stdout)  # refuses overwrite quietly
class HardenedGuardTest(unittest.TestCase):
    """0.7.0: commands hidden one level down, self-disable via env, forged evidence."""

    def test_nested_shell_strings_are_analysed(self):
        for cmd in ("bash -c 'rm -rf ~'", 'sh -c "rm -rf /"', "zsh -lc 'rm -rf $HOME'",
                    "eval 'rm -rf ~'", "echo $(rm -rf ~)", "echo `rm -rf /`",
                    "sudo bash -c 'cd / && rm -rf /etc'", "bash -c \"bash -c 'rm -rf ~'\"",
                    "x=$(git push -f origin main)"):
            with self.subTest(cmd=cmd):
                self.assertTrue({lv for lv, _ in levels(cmd)} & {gr.DENY}, levels(cmd))
                self.assertTrue(gr.might_match(cmd))

    def test_find_and_xargs_deletes(self):
        for cmd in ("find / -delete", "find ~ -type f -delete", "find $HOME -exec rm -rf {} +",
                    "find . -name x | xargs rm -rf /", "xargs rm -rf ~ < list", "find /etc -delete"):
            with self.subTest(cmd=cmd):
                self.assertTrue({lv for lv, _ in levels(cmd)} & {gr.DENY}, levels(cmd))
                self.assertTrue(gr.might_match(cmd))
        for cmd in ("find . -name '*.pyc' -delete", "find build -type f -delete",
                    "find . -name x | xargs grep y", "find . -exec rm -f {} +", "bash -c 'ls -la'",
                    "echo $(date)", "eval \"$(ssh-agent -s)\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(set(), levels(cmd))

    def test_claude_cannot_loosen_gate_through_env(self):
        for cmd in ("KEEL_GATE_MODE=off git push", "export KEEL_GATE_MODE=warn",
                    "env KEEL_GATE_MODE=off git push origin feat/x", "export KEEL_GATE_MODE='off'"):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, gr.SELF_DISABLE_RULE), levels(cmd))
                self.assertTrue(gr.might_match(cmd))
        self.assertEqual(set(), levels("KEEL_GATE_MODE=block git push origin feat/x"))

    def test_forging_evidence_is_denied(self):
        for cmd in ("echo '{}' > .keel/evidence/latest.json", "cp /tmp/x .keel/evidence/latest.json",
                    "tee .keel/evidence/log.jsonl < x", "rm -rf .keel/evidence",
                    "sed -i s/1/0/ .keel/evidence/latest.json", "mv f /r/.keel/evidence/latest.json",
                    "python3 -c 'open(\".keel/evidence/latest.json\",\"w\")'"):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, "evidence-tamper"), levels(cmd))
                self.assertTrue(gr.might_match(cmd))
        for cmd in ("cat .keel/evidence/latest.json", "keel evidence record -- pytest -q",
                    "python3 /x/keel.py evidence status", "jq . .keel/evidence/latest.json"):
            with self.subTest(cmd=cmd):
                self.assertEqual(set(), levels(cmd))


# Fake credentials are assembled at runtime so this file never holds a real-looking secret.
FAKE = {
    "gitlab": "gl" + "pat-" + "Ab3dE5gH7jK9mN1pQ3sT",
    "github": "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8",
    "aws": "AK" + "IA" + "Z7QW3ERTY5UIOP2L",
    "anthropic": "sk-" + "ant-api03-" + "x" * 30,
    "slack": "xo" + "xb-" + "1234567890-abcdefghij",
    "google": "AI" + "za" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
    "key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
}


class SecretScanTest(unittest.TestCase):
    def test_finds_high_confidence_secrets_in_added_lines(self):
        import secret_scan as ss
        for kind, value in FAKE.items():
            with self.subTest(kind=kind):
                diff = f"+++ b/app/cfg.py\n@@ -0,0 +1,2 @@\n+x = 1\n+TOKEN = '{value}'\n"
                hits = ss.scan_diff(diff)
                self.assertEqual(1, len(hits), hits)
                self.assertEqual(("app/cfg.py", 2), (hits[0]["file"], hits[0]["line"]))
                self.assertNotIn(value, json.dumps(hits))  # never echo the secret itself

    def test_ignores_removed_lines_examples_and_pragma(self):
        import secret_scan as ss
        diff = ("+++ b/a.py\n@@ -1,1 +1,3 @@\n-old = '" + FAKE["gitlab"] + "'\n"
                "+aws = 'AKIAIOSFODNN7EXAMPLE'\n"
                "+tok = '" + FAKE["github"] + "'  # keel:allow-secret\n+ok = 'glpat-short'\n")
        self.assertEqual([], ss.scan_diff(diff))


class SecretGateTest(RepoTestCase):
    def test_commit_with_staged_secret_is_denied(self):
        (self.root / "cfg.py").write_text(f"TOKEN = '{FAKE['gitlab']}'\n")
        self.git("add", "cfg.py")
        out = self.bash("git commit -m 'add cfg'")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])
        self.assertIn("cfg.py:1", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_commit_all_scans_tracked_changes(self):
        (self.root / "a.txt").write_text(FAKE["key"] + "\n")
        out = self.bash("git commit -am wip")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])

    def test_clean_commit_and_push_pass(self):
        (self.root / "cfg.py").write_text("TOKEN = os.environ['TOKEN']\n")
        self.git("add", "cfg.py")
        self.assertEqual({}, self.bash("git commit -m ok"))

    def test_push_with_committed_secret_is_denied(self):
        (self.root / "cfg.py").write_text(f"KEY = '{FAKE['aws']}'\n")
        self.git("add", "cfg.py")
        self.git("commit", "-qm", "oops")
        out = self.bash("git push -u origin feat/x")
        self.assertEqual("deny", out["hookSpecificOutput"]["permissionDecision"])

    def test_adding_env_file_warns(self):
        self.assertIn((gr.WARN, "sensitive-file-add"), levels("git add .env"))
        self.assertIn((gr.WARN, "sensitive-file-add"), levels("git add config/prod.pem src/x.py"))
        self.assertEqual(set(), levels("git add .env.example src/app.py"))



class EvidenceIntegrityTest(RepoTestCase):
    def set_test_command(self, cmd):
        (self.root / ".keel").mkdir(exist_ok=True)
        (self.root / ".keel" / "config.json").write_text(json.dumps({"test_command": cmd}))

    def test_evidence_from_another_command_does_not_count(self):
        self.set_test_command("python3 -c pass")
        self.assertEqual(0, self.cli("evidence", "record", "--", "true").returncode)
        out = self.bash("git push -u origin feat/x")
        self.assertIn("test_command", out["systemMessage"])
        self.assertEqual(1, self.cli("evidence", "status").returncode)
        self.assertEqual(0, self.cli("evidence", "record").returncode)  # no args: the configured one
        self.assertEqual({}, self.bash("git push -u origin feat/x"))

    def test_zero_tests_is_not_evidence(self):
        self.cli("evidence", "record", "--", "echo 'Ran 0 tests in 0.000s'")
        self.assertIn("no tests", self.bash("git push -u origin feat/x")["systemMessage"])

    def test_test_count_is_recorded(self):
        for out, n in (("5 passed, 1 skipped in 0.2s", 5), ("Ran 12 tests in 1.0s", 12),
                       ("Tests:       3 passed, 3 total", 3), ("test result: ok. 7 passed; 0 failed", 7)):
            with self.subTest(out=out):
                self.cli("evidence", "record", "--", f"echo '{out}'")
                rec = json.loads((self.root / ".keel" / "evidence" / "latest.json").read_text())
                self.assertEqual(n, rec["tests"])

    def test_prepush_ignores_evidence_from_another_command(self):
        self.set_test_command("python3 -c pass")
        self.cli("evidence", "record", "--", "true")
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                             text=True).stdout.strip()
        self.assertIsNone(kl.evidence_for_sha(self.root, sha))
        self.cli("evidence", "record")
        self.assertIsNotNone(kl.evidence_for_sha(self.root, sha))


class StopHookTest(RepoTestCase):
    """verify-on-stop: Claude may not end a turn on untested code edits without saying why."""

    def tool(self, name, **inp):
        self.hook("audit", {"hook_event_name": "PostToolUse", "tool_name": name, "tool_input": inp,
                            "cwd": str(self.root), "session_id": "s1"})

    def edit(self, rel, text=None):
        path = self.root / rel
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.tool("Edit", file_path=str(path))

    def stop(self, active=False):
        return self.hook("stop", {"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.root),
                                  "stop_hook_active": active})

    def test_untested_code_edit_blocks_once(self):
        self.edit("app/core.py", "x = 1\n")
        out = self.stop()
        self.assertEqual("block", out.get("decision"))
        self.assertIn("app/core.py", out["reason"])
        self.assertEqual({}, self.stop(active=True))   # Claude answered: let it stop
        self.assertEqual({}, self.stop())              # next turn, no new edit: no nagging

    def test_test_run_after_edit_clears_it(self):
        self.edit("app/core.py", "x = 1\n")
        self.tool("Bash", command="uv run pytest -q tests/test_core.py")
        self.assertEqual({}, self.stop())
        self.edit("app/core.py", "x = 2\n")             # edited again after the run
        self.assertEqual("block", self.stop().get("decision"))
        self.tool("Bash", command="python3 /p/scripts/keel.py affected --run")
        self.assertEqual({}, self.stop())

    def test_docs_and_files_outside_repo_are_ignored(self):
        self.edit("README.md", "# hi\n")
        self.edit(".keel/plans/x/plan.md", "x\n")
        self.tool("Write", file_path=str(Path(self.tmp.name) / "scratch.py"))
        self.assertEqual({}, self.stop())

    def test_off_on_spike_branch_and_by_switch(self):
        self.git("switch", "-q", "-c", "spike/idea")
        self.edit("app/core.py", "x = 1\n")
        self.assertEqual({}, self.stop())
        self.git("switch", "-q", "feat/x")
        self.cli("toggle", "verify", "off")
        self.assertEqual({}, self.stop())
        self.assertIn((gr.DENY, gr.SELF_DISABLE_RULE), levels("keel toggle verify off"))

    def test_weakened_tests_are_called_out_even_after_a_green_run(self):
        t = self.root / "tests" / "test_core.py"
        t.parent.mkdir()
        t.write_text("def test_a():\n    assert f() == 1\n\n\ndef test_b():\n    assert f() == 2\n")
        self.git("add", "tests")
        self.git("commit", "-qm", "tests")
        self.edit("tests/test_core.py",
                  "import pytest\n\n\n@pytest.mark.skip\ndef test_a():\n    assert f() == 1\n")
        self.tool("Bash", command="uv run pytest -q")
        out = self.stop()
        self.assertEqual("block", out.get("decision"))
        self.assertIn("skip", out["reason"])
        self.assertIn("test_b", out["reason"])

    def test_notify_mode_tells_the_user_without_an_extra_turn(self):
        (self.root / ".keel").mkdir(exist_ok=True)
        (self.root / ".keel" / "config.json").write_text(json.dumps({"verify_on_stop": "notify"}))
        self.edit("app/core.py", "x = 1\n")
        out = self.stop()
        self.assertNotIn("decision", out)
        self.assertIn("app/core.py", out["systemMessage"])
        self.assertEqual({}, self.stop())

    def test_session_end_removes_tracking(self):
        self.edit("app/core.py", "x = 1\n")
        self.hook("audit", {"hook_event_name": "SessionEnd", "session_id": "s1", "cwd": str(self.root)})
        self.assertEqual({}, self.stop())


class SensitiveEditTest(HookTest):
    """0.7.0 pre-edit: evidence is never hand-written; settings, git hooks, ssh, rc files need a yes."""
    # Only the new tests here: do not re-run every HookTest.
    def run(self, result=None):
        if self._testMethodName.startswith("test_sens_"):
            return super().run(result)
        return result

    def decision(self, path):
        return self.edit(path).get("hookSpecificOutput", {}).get("permissionDecision")

    def test_sens_evidence_files_are_denied(self):
        for p in (str(self.root / ".keel" / "evidence" / "latest.json"), ".keel/evidence/log.jsonl"):
            with self.subTest(path=p):
                self.assertEqual("deny", self.decision(p))

    def test_sens_risky_files_ask(self):
        home = Path(self.env["HOME"])
        for p in (str(self.root / ".claude" / "settings.json"), ".claude/settings.local.json",
                  str(home / ".claude" / "settings.json"), str(self.root / ".git" / "hooks" / "pre-push"),
                  str(home / ".ssh" / "authorized_keys"), str(home / ".bashrc"), "~/.zshrc"):
            with self.subTest(path=p):
                self.assertEqual("ask", self.decision(p))
        for p in (str(self.root / "src" / "app.py"), str(self.root / ".github" / "workflows" / "ci.yml"),
                  str(self.root / "docs" / "settings.json")):
            with self.subTest(path=p):
                self.assertIsNone(self.decision(p))

    def test_sens_session_start_after_compact_names_next_task(self):
        plan = self.root / ".keel" / "plans" / "261130-x" / "plan.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("# X\n\nStatus: in-progress\n\n## Tasks\n### T1 — parse input\n- [x] done\n"
                        "### T2 — retry on timeout\n- [ ] done\n")
        out = self.hook("session-start", {"hook_event_name": "SessionStart", "cwd": str(self.root),
                                          "source": "compact"})
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("261130-x", text)
        self.assertIn("T2 — retry on timeout", text)
        self.assertIn("1/2", text)


FORK_BOMB = ":" + "(){ :|:& };:"


class GuardFalsePositiveTest(unittest.TestCase):
    """0.8.0: text that is only data (heredoc bodies, single-quoted strings) is not a command."""

    def test_data_is_not_a_command(self):
        for cmd in ("python3 - <<'EOF'\nprint('rm -rf /')\nEOF",
                    "cat > notes.md <<'EOF'\ngit push -f origin main\nEOF",
                    "cat <<EOF > x.sh\nrm -rf ~\nEOF\necho done",
                    "git commit -m 'doc: never run $(rm -rf ~)'",
                    "echo 'use `rm -rf /` never'",
                    f"echo 'fork bomb looks like {FORK_BOMB}'",
                    f"python3 - <<'EOF'\nx = '{FORK_BOMB}'\nEOF",
                    "git commit -F - <<'EOF'\nfix: guard KEEL_GATE_MODE=off and .keel/evidence\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertEqual(set(), levels(cmd))

    def test_code_fed_to_a_shell_is_still_checked(self):
        for cmd, rule in (("bash <<'EOF'\nrm -rf ~\nEOF", "rm-rf-root"),
                          ("sh -s <<EOF\ngit push -f origin main\nEOF", "git-push-force-protected"),
                          ('echo "$(rm -rf ~)"', "rm-rf-root"),
                          ("cat <<'EOF' | bash\nrm -rf ~\nEOF", "rm-rf-root"),
                          ('bash -c "$(cat <<EOF\nrm -rf ~\nEOF\n)"', "rm-rf-root"),
                          ("cat <<EOF | sudo /bin/sh -s\ngit push -f origin main\nEOF", "git-push-force-protected"),
                          ("cat <<'EOF'\nok\nEOF\nrm -rf ~", "rm-rf-root"),
                          (FORK_BOMB, "fork-bomb"),
                          ("echo hi; " + FORK_BOMB, "fork-bomb")):
            with self.subTest(cmd=cmd):
                self.assertIn((gr.DENY, rule), levels(cmd))


class HookHealthTest(RepoTestCase):
    """0.8.0: a hook that fails open must not fail silently."""

    def broken_call(self):
        proc = subprocess.run([sys.executable, str(HOOK), "pre-bash"], input="not json: git push",
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(0, proc.returncode)  # still fails open

    def test_errors_are_recorded_and_reported_at_session_start(self):
        out = self.hook("session-start", {"cwd": str(self.root), "source": "startup"})
        self.assertNotIn("hook error", json.dumps(out))
        self.broken_call()
        self.broken_call()
        out = self.hook("session-start", {"cwd": str(self.root), "source": "startup"})
        self.assertIn("2 hook error", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("keel doctor", out["systemMessage"])

    def test_doctor_lists_recent_errors(self):
        self.broken_call()
        doc = self.cli("doctor")
        self.assertIn("pre-bash", doc.stdout)
        self.assertIn("hook errors", doc.stdout)


class PrivateModeTest(RepoTestCase):
    """0.8.0: `keel init --private` leaves no trace a teammate could see."""

    def test_private_init_hides_keel_dir(self):
        out = self.cli("init", "--private", "--no-prepush")
        self.assertEqual(0, out.returncode, out.stderr)
        self.cli("plan", "new", "x")
        self.cli("evidence", "record", "--", "true")
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.root,
                                capture_output=True, text=True).stdout
        self.assertEqual("", status)
        self.assertTrue(json.loads(self.cli("state").stdout)["private"])
        self.cli("init", "--private", "--no-prepush")  # idempotent
        exclude = (self.root / ".git" / "info" / "exclude").read_text()
        self.assertEqual(1, exclude.splitlines().count("/.keel/"))

    def test_default_init_is_not_private(self):
        self.cli("init", "--no-prepush")
        self.assertFalse(json.loads(self.cli("state").stdout)["private"])


PLAN_TEXT = """# X

Status: {status}

## Done when
- [ ] CSV import skips duplicate rows — verified by: `pytest tests/test_import.py`
- [ ] Import of 10k rows under 2 s — verified by: `pytest -k perf`

## Tasks
### T1 — dedupe
- [ ] done
"""


class DoneGuardTest(RepoTestCase):
    """0.9.0: an approved plan's Done criteria cannot be quietly dropped or reworded."""

    def plan(self, status="in-progress"):
        p = self.root / ".keel" / "plans" / "261203-x" / "plan.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(PLAN_TEXT.format(status=status))
        return p

    def decide(self, tool, tool_input):
        out = self.hook("pre-edit", {"hook_event_name": "PreToolUse", "tool_name": tool,
                                     "tool_input": tool_input, "cwd": str(self.root)})
        return out.get("hookSpecificOutput", {}).get("permissionDecision")

    def edit(self, path, old, new):
        return self.decide("Edit", {"file_path": str(path), "old_string": old, "new_string": new})

    def test_ticking_a_done_item_is_silent(self):
        p = self.plan()
        self.assertIsNone(self.edit(p, "- [ ] CSV import", "- [x] CSV import"))

    def test_dropping_a_done_item_asks(self):
        p = self.plan()
        line = "- [ ] Import of 10k rows under 2 s — verified by: `pytest -k perf`\n"
        self.assertEqual("ask", self.edit(p, line, ""))

    def test_rewording_a_done_item_asks(self):
        p = self.plan("approved")
        self.assertEqual("ask", self.edit(p, "under 2 s", "under 20 s"))

    def test_write_without_an_item_asks(self):
        p = self.plan()
        text = PLAN_TEXT.format(status="in-progress").replace("- [ ] Import of 10k", "- [x] Import 1k")
        self.assertEqual("ask", self.decide("Write", {"file_path": str(p), "content": text}))

    def test_multiedit_dropping_an_item_asks(self):
        p = self.plan()
        edits = [{"old_string": "### T1 — dedupe\n- [ ] done", "new_string": "### T1 — dedupe\n- [x] done"},
                 {"old_string": "- [ ] CSV import skips duplicate rows", "new_string": "- [x] CSV import"}]
        self.assertEqual("ask", self.decide("MultiEdit", {"file_path": str(p), "edits": edits}))

    def test_adding_items_and_editing_other_sections_is_silent(self):
        p = self.plan()
        self.assertIsNone(self.edit(p, "`pytest -k perf`\n", "`pytest -k perf`\n- [ ] Logs a summary — verified by: x\n"))
        self.assertIsNone(self.edit(p, "### T1 — dedupe", "### T1 — dedupe by key"))

    def test_draft_and_new_plans_are_free(self):
        p = self.plan("draft")
        self.assertIsNone(self.edit(p, "under 2 s", "under 20 s"))
        new = self.root / ".keel" / "plans" / "261203-y" / "plan.md"
        self.assertIsNone(self.decide("Write", {"file_path": str(new), "content": "# Y\n"}))

    def test_status_change_to_done_or_abandoned_with_items_is_silent(self):
        p = self.plan()
        self.assertIsNone(self.edit(p, "Status: in-progress", "Status: abandoned"))


class LearningsTest(RepoTestCase):
    """0.9.0: session start points at the repo's learnings file without pasting it."""

    def start(self):
        out = self.hook("session-start", {"hook_event_name": "SessionStart", "cwd": str(self.root),
                                          "source": "startup"})
        return out["hookSpecificOutput"]["additionalContext"]

    def test_pointer_when_file_exists(self):
        f = self.root / ".keel" / "learnings.md"
        f.parent.mkdir()
        f.write_text("# Learnings\n\n- tests must run from repo root (conftest)\n- staging DB needs VPN\n")
        ctx = self.start()
        self.assertIn(".keel/learnings.md (2 entries)", ctx)
        self.assertNotIn("staging DB needs VPN", ctx)

    def test_silent_without_file(self):
        self.assertNotIn("learnings", self.start())


class SkillRulesTest(unittest.TestCase):
    """0.9.0: convergence and flaky-test rules from Anthropic's verification/review posts."""

    def skill(self, name):
        return (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")

    def test_rules_present(self):
        expect = {"review": ["three rounds", "only the diff since", "Pre-existing", "REVIEW.md"],
                  "test": ["sleep", "retry until"],
                  "verify": ["three rounds"],
                  "debug": [".keel/learnings.md"],
                  "retro": [".keel/learnings.md"]}
        for name, needles in expect.items():
            text = self.skill(name)
            for needle in needles:
                with self.subTest(skill=name, needle=needle):
                    self.assertIn(needle, text)


FAKE_CLAUDE = r"""#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
    fh.write(os.getcwd() + "|" + " ".join(a) + "\n")
state = os.environ["FAKE_CLAUDE_STATE"]
installs = json.load(open(state))
if a[:3] == ["plugin", "list", "--json"]:
    print(json.dumps(installs))
elif a[:2] == ["plugin", "update"]:
    scope = a[a.index("--scope") + 1]
    for i in installs:
        if i["scope"] == scope:
            i["version"] = "0.9.0"
            i["installPath"] = i["installPath"].rsplit("/", 1)[0] + "/0.9.0"
    json.dump(installs, open(state, "w"))
"""


class UpgradeTest(RepoTestCase):
    """0.9.0: `keel upgrade` refreshes the marketplace and every Keel install, then the launcher."""

    def setUp(self):
        super().setUp()
        t = Path(self.tmp.name)
        fakebin = t / "fakebin"
        fakebin.mkdir()
        (fakebin / "claude").write_text(FAKE_CLAUDE)
        (fakebin / "claude").chmod(0o755)
        self.cache = t / "cache" / "keel" / "keel"
        (self.cache / "0.9.0" / "scripts").mkdir(parents=True)
        (self.cache / "0.9.0" / "scripts" / "keel.py").write_text("")
        self.project = t / "proj"
        self.project.mkdir()
        self.log = t / "claude.log"
        self.statefile = t / "installs.json"
        self.statefile.write_text(json.dumps([
            {"id": "keel@keel", "version": "0.6.0", "scope": "user", "installPath": str(self.cache / "0.6.0")},
            {"id": "keel@keel", "version": "0.7.1", "scope": "local", "installPath": str(self.cache / "0.7.1"),
             "projectPath": str(self.project)},
            {"id": "keel@keel", "version": "0.7.0", "scope": "project", "installPath": str(self.cache / "0.7.0"),
             "projectPath": str(t / "gone")},
            {"id": "keel-panel@keel", "version": "1.0.0", "scope": "user", "installPath": str(t / "panel" / "1.0.0")},
            {"id": "other@x", "version": "1.0.0", "scope": "user", "installPath": "/x"}]))
        self.env.update({"PATH": str(fakebin) + os.pathsep + os.environ["PATH"],
                         "FAKE_CLAUDE_LOG": str(self.log), "FAKE_CLAUDE_STATE": str(self.statefile)})
        launcher = Path(self.env["HOME"]) / ".local" / "bin" / "keel"
        launcher.parent.mkdir(parents=True)
        launcher.write_text(f'#!/bin/sh\n# keel-launcher\nexec python3 "{self.cache / "0.6.0" / "scripts" / "keel.py"}" "$@"\n')
        self.launcher = launcher

    def test_upgrades_every_install_in_its_project(self):
        out = self.cli("upgrade")
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        calls = self.log.read_text().splitlines()
        args = [c.split("|", 1)[1] for c in calls]
        self.assertLess(args.index("plugin marketplace update keel"), args.index("plugin update keel@keel --scope user"))
        self.assertIn(f"{self.project}|plugin update keel@keel --scope local", calls)
        self.assertIn("plugin update keel-panel@keel --scope user", args)
        self.assertNotIn("other@x", " ".join(args))
        self.assertFalse(any("--scope project" in a for a in args))  # its project folder is gone
        self.assertIn("0.6.0 → 0.9.0", out.stdout)
        self.assertIn("0.7.1 → 0.9.0", out.stdout)
        self.assertIn("gone", out.stdout)
        self.assertIn(str(self.cache / "0.9.0" / "scripts" / "keel.py"), self.launcher.read_text())

    def test_dry_run_changes_nothing(self):
        out = self.cli("upgrade", "--dry-run")
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn("claude plugin update keel@keel --scope user", out.stdout)
        args = [c.split("|", 1)[1] for c in self.log.read_text().splitlines()]
        self.assertEqual(["plugin list --json"], args)

    def test_without_claude_cli_explains(self):
        self.env["PATH"] = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep)
                                           if not (Path(p) / "claude").exists())
        out = self.cli("upgrade")
        self.assertNotEqual(0, out.returncode)
        self.assertIn("claude", out.stdout + out.stderr)


class ThemeTest(RepoTestCase):
    """1.0.0: colour themes for the status line and banner."""

    def setUp(self):
        super().setUp()
        import themes
        self.th = themes

    def test_palette_and_colour_math(self):
        self.assertEqual(["ocean", "forest", "sunset", "mono"], self.th.names())
        self.assertEqual(16, self.th.to256("#000000"))
        self.assertEqual(231, self.th.to256("#ffffff"))
        tc = self.th.seg("ocean", "ok", "x", depth="truecolor")
        self.assertIn("48;2;46;139;87", tc)
        self.assertTrue(tc.endswith("\033[0m"))
        self.assertIn("48;5;", self.th.seg("ocean", "ok", "x", depth="256"))
        self.assertEqual(" x ", self.th.strip_ansi(tc))

    def test_depth_and_background_detection(self):
        self.assertEqual("truecolor", self.th.color_depth({}, {"COLORTERM": "truecolor"}))
        self.assertEqual("256", self.th.color_depth({}, {}))
        self.assertEqual("256", self.th.color_depth({"color_depth": "256"}, {"COLORTERM": "24bit"}))
        self.assertEqual("light", self.th.background({}, {"COLORFGBG": "0;15"}))
        self.assertEqual("dark", self.th.background({}, {"COLORFGBG": "15;0"}))
        self.assertEqual("dark", self.th.background({}, {}))
        self.assertEqual("light", self.th.background({"background": "light"}, {"COLORFGBG": "15;0"}))
        self.assertNotEqual(self.th.accent("ocean", "dark"), self.th.accent("ocean", "light"))

    def test_cli_theme_lists_and_sets(self):
        out = self.cli("cli", "theme")
        self.assertEqual(0, out.returncode, out.stderr)
        for name in ("ocean", "forest", "sunset", "mono"):
            self.assertIn(name, out.stdout)
        self.assertIn("● ocean", self.th.strip_ansi(out.stdout))
        self.assertEqual(0, self.cli("cli", "theme", "forest").returncode)
        cfg = json.loads((Path(self.tmp.name) / "cfg" / "keel" / "cli.json").read_text())
        self.assertEqual("forest", cfg["theme"])
        self.assertIn("● forest", self.th.strip_ansi(self.cli("cli", "theme").stdout))
        self.assertNotEqual(0, self.cli("cli", "theme", "neon").returncode)


class StatuslineBlocksTest(RepoTestCase):
    """1.0.0: the block-style status line (default when colour is on)."""

    def line(self, payload, **env):
        proc = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "statusline.py")],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env={**{k: v for k, v in self.env.items() if k != "NO_COLOR"},
                                   "COLORTERM": "truecolor", **env})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout.rstrip("\n")

    def setUp(self):
        super().setUp()
        import themes
        self.strip = themes.strip_ansi
        plan = self.root / ".keel" / "plans" / "261203-x" / "plan.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("# X\n\nStatus: in-progress\n\n- [x] T1\n- [ ] T2\n- [ ] T3\n")
        self.base = {"workspace": {"current_dir": str(self.root)}, "model": {"display_name": "Opus 5.5"},
                     "cost": {"total_cost_usd": 0.42}}

    def test_blocks_carry_state_in_colour(self):
        out = self.line({**self.base, "context_window": {"used_percentage": 41.6}})
        self.assertIn("48;2;11;79;108", out)                       # ocean brand block
        plain = self.strip(out)
        for part in (" ⚓ KEEL ", " repo ⎇ feat/x ", " ✗ chưa test ", " ◆ warn ", " plan ▰▰▱▱▱ 1/3 ",
                     " Opus 5.5 ", " ctx ▰▰▰▱▱▱ 42% ", "$0.42"):
            self.assertIn(part, plain)
        self.assertIn("48;2;178;58;72", out)                       # untested → red block
        self.assertIn("48;2;36;50;61", out)                        # context fine → neutral block
        self.assertIn("48;2;201;138;27", self.line({**self.base, "context_window": {"used_percentage": 85}}))
        hot = self.line({**self.base, "context_window": {"used_percentage": 95}})
        self.assertGreaterEqual(hot.count("48;2;178;58;72"), 2)    # red test + red context

    def test_passing_evidence_is_green(self):
        self.cli("evidence", "record", "--", "true")
        out = self.line(self.base)
        self.assertIn("48;2;46;139;87", out)
        self.assertIn("✓ test ", self.strip(out))

    def test_theme_and_fallbacks(self):
        cfg = Path(self.tmp.name) / "cfg" / "keel"
        cfg.mkdir(parents=True)
        (cfg / "cli.json").write_text(json.dumps({"theme": "forest"}))
        self.assertIn("48;2;47;79;47", self.line(self.base))       # forest brand
        self.assertIn("48;5;", self.line(self.base, COLORTERM=""))  # no truecolor → 256 colours
        (cfg / "cli.json").write_text(json.dumps({"statusline": {"style": "classic"}}))
        self.assertIn(" │ ", self.line(self.base))
        self.assertNotIn("48;", self.line(self.base, NO_COLOR="1"))

    def test_powerline_uses_nerd_glyphs_and_arrows(self):
        cfg = Path(self.tmp.name) / "cfg" / "keel"
        cfg.mkdir(parents=True)
        (cfg / "cli.json").write_text(json.dumps({"statusline": {"powerline": True}}))
        out = self.line({**self.base, "context_window": {"used_percentage": 41.6}})
        plain = self.strip(out)
        self.assertNotIn("⎇", plain)                               # not in common mono fonts
        self.assertNotIn("⚓", plain)                               # emoji-width, misaligns
        self.assertIn(" feat/x", plain)
        self.assertIn("", plain)                             # arrow between blocks
        self.assertTrue(plain.endswith(""))                  # closing arrow on terminal bg
        self.assertIn("38;2;11;79;108;48;2;28;110;140m", out)  # brand bg → repo bg
        self.assertIn("", plain)                             # ctx and cost share a bg
        self.assertIn("0.42", plain)


class BannerTest(RepoTestCase):
    """1.0.0: the framed banner `keel` prints before Claude Code starts."""

    def banner(self, color):
        code = ("import sys; sys.path.insert(0, %r); import cli_launch as c; cli = c.load_cli_config(); "
                "n, p, _, _ = c.resolve_profile(cli, None); sys.stdout.write(c.banner(cli, n, p, None, color=%r))"
                % (str(PLUGIN / "scripts"), color))
        proc = subprocess.run([sys.executable, "-c", code], cwd=self.root, capture_output=True, text=True,
                              env={**self.env, "COLORTERM": "truecolor"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout

    def test_framed_banner_lines_up(self):
        import themes
        plan = self.root / ".keel" / "plans" / "261203-giao-dien" / "plan.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("# X\n\nStatus: in-progress\n\n## Tasks\n### T1 — dựng theme\n- [x] done\n"
                        "### T2 — thanh trạng thái khối màu\n- [ ] done\n")
        out = self.banner(True)
        lines = themes.strip_ansi(out).rstrip("\n").split("\n")
        self.assertTrue(lines[0].startswith("╭") and lines[-1].startswith("╰"))
        widths = {themes.display_width(ln) for ln in lines}
        self.assertEqual(1, len(widths), lines)
        text = "\n".join(lines)
        for part in ("K E E L", "repo ⎇ feat/x", "◆ warn", "✗ chưa test", "261203-giao-dien",
                     "1/2", "T2 — thanh trạng thái khối màu", "/keel:go"):
            self.assertIn(part, text)
        self.assertIn("38;2;", out)                                 # accent drawn in truecolor

    def test_plain_banner_without_colour(self):
        out = self.banner(False)
        self.assertIn("⚓ KEEL", out)
        self.assertNotIn("╭", out)
        self.assertNotIn("\033[", out)


class NoticeTest(HookTest):
    """1.0.0: every hook message has the same shape: label line, items, → what to do."""
    def run(self, result=None):
        return super().run(result) if self._testMethodName.startswith("test_notice_") else result

    def test_notice_shapes(self):
        deny = self.bash("rm -rf ~")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertTrue(deny.startswith("⚓ KEEL ▸ CHẶN\n"), deny)
        self.assertIn("\n  ✘ ", deny)
        warn = self.bash("git push -u origin feat/x")["systemMessage"]
        self.assertTrue(warn.startswith("⚓ KEEL ▸ GATE\n"), warn)
        self.assertIn("no test evidence", warn)
        self.assertIn("\n  → gate warn", warn)
        ask = self.edit(str(self.root / ".claude" / "settings.json"))["hookSpecificOutput"]
        self.assertTrue(ask["permissionDecisionReason"].startswith("⚓ KEEL ▸ HỎI\n"))
        self.assertEqual("⚓ KEEL ▸ TEST\n  ! a\n  → b", kl.notice("TEST", ["a"], "b"))


if __name__ == "__main__":
    unittest.main()


class LeanSharpTest(RepoTestCase):
    """1.1.0: Interrupt events reach the audit log; forked and manual-only skills stay consistent."""

    def audit_records(self):
        d = Path(self.env["KEEL_STATE_DIR"]) / "audit"
        return [json.loads(line) for f in sorted(d.glob("*.jsonl")) for line in f.read_text().splitlines()]

    def test_interrupt_is_audited_without_text(self):
        self.hook("audit", {"hook_event_name": "Interrupt", "session_id": "s1", "cwd": str(self.root),
                            "source": "user", "prompt": "secret words"})
        rec = [r for r in self.audit_records() if r.get("event") == "Interrupt"]
        self.assertEqual(1, len(rec))
        self.assertEqual("user", rec[0]["by"])
        self.assertNotIn("secret words", json.dumps(rec[0]))

    def test_interrupt_hook_is_registered_async(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
        entry = hooks["Interrupt"][0]["hooks"][0]
        self.assertTrue(entry.get("async"))
        self.assertIn("audit", entry["command"])

    def test_forked_and_manual_skills(self):
        def front(name):
            text = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            return text.split("---")[1]
        self.assertIn("context: fork", front("research"))
        self.assertIn("$ARGUMENTS", (PLUGIN / "skills" / "research" / "SKILL.md").read_text())
        for name in ("worktree", "toggle"):
            with self.subTest(skill=name):
                self.assertIn("disable-model-invocation: true", front(name))
        # the handoff-day-end eval expects handoff to fire on its own
        self.assertNotIn("disable-model-invocation", front("handoff"))
        # a skill Claude cannot invoke must not be a step other skills tell Claude to run
        for path in (PLUGIN / "skills").glob("*/SKILL.md"):
            if path.parent.name in ("worktree", "toggle"):
                continue
            body = path.read_text(encoding="utf-8")
            for name in ("worktree",):
                with self.subTest(skill=path.parent.name, refers=name):
                    self.assertNotRegex(body, rf"use (the )?`?{name}`? skill|`{name}` if")


class ArtifactSkillTest(unittest.TestCase):
    """1.3.0: the artifact skill reads the live guide first and ships only its own fallback text."""

    ROOT = PLUGIN / "skills" / "artifact"

    def test_linked_references_exist_and_none_is_orphaned(self):
        text = (self.ROOT / "SKILL.md").read_text(encoding="utf-8")
        linked = set(re.findall(r"\]\((references/[^)]+)\)", text))
        shipped = {str(p.relative_to(self.ROOT)) for p in (self.ROOT / "references").rglob("*.md")}
        self.assertTrue(linked)
        self.assertEqual(linked, shipped)

    def test_live_guide_comes_before_the_fallback(self):
        text = (self.ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("describe_capabilities", text)
        self.assertLess(text.index("`guide`"), text.index("references/"))

    def test_starter_page_handles_every_theme_state_and_loads_nothing_external(self):
        text = (self.ROOT / "references" / "du-phong.md").read_text(encoding="utf-8")
        page = re.search(r"```html\n(.*?)```", text, re.S).group(1)
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        for needle in ("prefers-color-scheme: dark", ':not([data-theme="light"])', ':root[data-theme="dark"]',
                       "width=device-width", "overflow-x: auto"):
            with self.subTest(needle=needle):
                self.assertIn(needle, page)
        self.assertNotRegex(page, r"https?://")
