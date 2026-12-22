"""Tests for `keel run` and `keel plan check`, with a scripted stand-in for the claude CLI.

Every command in these plans must be harmless if it runs: a bug in the runner's refusal would run it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import run_plan as rp  # noqa: E402
import test_keel as base  # noqa: E402

PLAN = """# Demo

Status: approved

## Goal
Two files.

## Done when
- [ ] one exists — verified by: `test -f one.txt`
- [ ] two exists — verified by: `test -f two.txt`

## Tasks
### T1 — write one
- Files: `one.txt`
- Verify: `test -f one.txt`
- [ ] done

### T2 — write two
- Verify: `test -f two.txt`
- [ ] done

## Log
"""

# Reads a list of steps; call N performs step N. A step is
# {"sh": shell to run in the repo, "out": result fields, "raw": literal stdout, "rc": exit code}.
FAKE = """\
#!{python}
import json, os, subprocess, sys, pathlib
here = pathlib.Path(os.environ["FAKE_DIR"])
n = len(list(here.glob("call-*.json")))
(here / f"call-{{n:02}}.json").write_text(json.dumps({{"argv": sys.argv[1:], "prompt": sys.stdin.read(),
    "run_env": os.environ.get("KEEL_RUN")}}))
steps = json.loads((here / "steps.json").read_text())
step = steps[n] if n < len(steps) else {{}}
if step.get("sh"):
    subprocess.run(step["sh"], shell=True, check=True)
if "raw" in step:
    print(step["raw"])
else:
    out = {{"type": "result", "subtype": "success", "is_error": False, "result": "ok",
           "session_id": f"s{{n}}", "total_cost_usd": 0.5}}
    out.update(step.get("out", {{}}))
    print(json.dumps(out))
sys.exit(step.get("rc", 0))
"""


def verdict(*statuses, findings=()):
    return {"out": {"structured_output": {
        "items": [{"n": i, "status": s, "evidence": "e"} for i, s in enumerate(statuses, 1)],
        "findings": list(findings)}}}


OK2 = verdict("met", "met")
ONE, TWO = {"sh": "echo 1 > one.txt"}, {"sh": "echo 2 > two.txt"}


class RunCase(base.RepoTestCase):
    def setUp(self):
        super().setUp()
        self.fake = Path(self.tmp.name) / "fake"
        self.fake.mkdir()
        exe = self.fake / "claude"
        exe.write_text(FAKE.format(python=sys.executable))
        exe.chmod(0o755)
        self.env.update(FAKE_DIR=str(self.fake), PATH=f"{self.fake}{os.pathsep}{self.env['PATH']}")
        self.env.pop("KEEL_RUN", None)
        self.plan = self.root / ".keel" / "plans" / "p" / "plan.md"
        self.plan.parent.mkdir(parents=True)
        self.write_plan(PLAN)

    def write_plan(self, text):
        self.plan.write_text(text, encoding="utf-8")

    def steps(self, *steps):
        for old in self.fake.glob("call-*.json"):
            old.unlink()
        (self.fake / "steps.json").write_text(json.dumps(steps))

    def calls(self):
        return [json.loads(p.read_text()) for p in sorted(self.fake.glob("call-*.json"))]

    def run_plan(self, *args):
        return self.cli("run", "p", *args)

    def out(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def events(self):
        log = next((self.state / "runs").glob("*/events.jsonl"))
        return [json.loads(ln) for ln in log.read_text().splitlines()]


class RunPlanTest(RunCase):
    def test_run_plan_completes_and_commits_each_task(self):
        self.steps(ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertEqual(3, len(self.calls()))
        self.assertNotIn("- [ ]", self.plan.read_text())
        log = self.out("log", "--format=%s", "main..HEAD")
        self.assertIn("T1 — write one", log)
        self.assertIn("T2 — write two", log)
        self.assertIn("in-progress", self.plan.read_text())  # shipping, not the runner, closes a plan

    def test_run_plan_session_flags(self):
        self.steps(ONE, TWO, OK2)
        self.run_plan("--model", "sonnet", "--judge-model", "opus")
        gen, _, judge = self.calls()
        self.assertEqual("1", gen["run_env"])
        self.assertIn("auto", gen["argv"])
        self.assertIn("sonnet", gen["argv"])
        self.assertIn("opus", judge["argv"])
        self.assertIn("dontAsk", judge["argv"])
        tools = judge["argv"][judge["argv"].index("--tools") + 1]
        self.assertEqual("Read,Grep,Glob", tools)
        self.assertNotIn("bypassPermissions", json.dumps(self.calls()))

    def test_run_plan_claim_without_passing_check_is_retried_with_the_output(self):
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`", "- Verify: `cat one.txt`"))
        self.steps({"out": {"result": "All done!"}}, ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertIn("No such file", self.calls()[1]["prompt"])

    def test_run_plan_stops_after_attempts_and_resumes(self):
        self.steps({}, {"sh": "echo wip > part.txt"})
        p = self.run_plan("--attempts", "2")
        self.assertEqual(rp.BLOCKED, p.returncode, p.stdout)
        self.assertIn("- [ ]", self.plan.read_text())
        self.steps(ONE, TWO, OK2)  # the half-done tree belongs to the run: resuming accepts it
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertIn("part.txt", self.out("ls-files"))

    def test_run_plan_blocked_reply_stops_at_once(self):
        self.steps({"out": {"result": "I looked.\nBLOCKED: needs a database"}})
        p = self.run_plan()
        self.assertEqual(rp.BLOCKED, p.returncode)
        self.assertIn("needs a database", p.stdout)
        self.assertEqual(1, len(self.calls()))

    def test_run_plan_budget_is_shared_across_resumes(self):
        self.steps({"sh": "echo 1 > one.txt", "out": {"total_cost_usd": 1.0}})
        p = self.run_plan("--max-usd", "1")
        self.assertEqual(rp.BUDGET, p.returncode, p.stdout)
        self.assertEqual(1, len(self.calls()))
        self.steps(TWO, OK2)
        self.assertEqual(rp.BUDGET, self.run_plan("--max-usd", "1").returncode)
        p = self.run_plan("--max-usd", "5")
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        argv = self.calls()[0]["argv"]
        self.assertEqual("4.00", argv[argv.index("--max-budget-usd") + 1])

    def test_run_plan_api_error_does_not_burn_attempts(self):
        self.steps({"out": {"is_error": True, "result": "rate limit"}, "rc": 1})
        p = self.run_plan()
        self.assertEqual(rp.SESSION, p.returncode)
        self.assertIn("rate limit", p.stdout)
        self.assertEqual(1, len(self.calls()))

    def test_run_plan_unreadable_output_is_a_session_error(self):
        self.steps({"raw": "error: unknown option", "rc": 1})
        self.assertEqual(rp.SESSION, self.run_plan().returncode)
        self.steps({"raw": "{}"})
        self.assertEqual(rp.SESSION, self.run_plan().returncode)

    def test_run_plan_name_must_be_a_plan_folder(self):
        for name in ("../plans/p", "nope"):
            with self.subTest(name):
                self.assertEqual(1, self.cli("run", name, "--dry-run").returncode)

    def test_run_plan_restores_a_plan_the_session_edited(self):
        cheat = ("python3 -c \"import pathlib; p = pathlib.Path('.keel/plans/p/plan.md'); "
                 "p.write_text(p.read_text().replace('[ ]', '[x]').replace('test -f two.txt', 'true'))\""
                 "; echo 1 > one.txt")
        self.steps({"sh": cheat}, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertEqual(3, len(self.calls()))
        self.assertIn("`test -f two.txt`", self.plan.read_text())
        self.assertTrue(any(e["e"] == "restored" for e in self.events()))

    def test_run_plan_evaluator_finding_triggers_a_repair(self):
        bad = verdict("met", "met", findings=[{"severity": "major", "where": "one.txt:1",
                                              "scenario": "wrong number"}])
        self.steps(ONE, TWO, bad, {"sh": "echo 11 > one.txt"}, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertIn("wrong number", self.calls()[3]["prompt"])
        self.assertEqual("11\n", self.out("show", "HEAD:one.txt"))

    def test_run_plan_minor_findings_do_not_block(self):
        self.steps(ONE, TWO, verdict("met", "met", findings=[
            {"severity": "minor", "where": "x", "scenario": "naming"}]))
        p = self.run_plan()
        self.assertEqual(0, p.returncode)
        self.assertIn("naming", p.stdout)

    def test_run_plan_item_nobody_could_check_needs_the_user(self):
        self.write_plan(PLAN.replace("## Tasks", "- [ ] looks nice on a phone\n\n## Tasks", 1))
        self.steps(ONE, TWO, verdict("met", "met", "unknown"))
        p = self.run_plan()
        self.assertEqual(rp.BLOCKED, p.returncode)
        self.assertIn("looks nice on a phone", p.stdout)
        self.assertIn("- [ ] looks nice", self.plan.read_text())
        self.assertIn("- [x] one exists", self.plan.read_text())

    def test_run_plan_missing_structured_output_is_not_a_pass(self):
        self.steps(ONE, TWO, {"out": {"result": "looks great"}})
        self.assertEqual(rp.SESSION, self.run_plan().returncode)

    def test_run_plan_no_review_skips_the_evaluator(self):
        self.steps(ONE, TWO)
        p = self.run_plan("--no-review")
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertEqual(2, len(self.calls()))

    def test_run_plan_refusals(self):
        self.steps(ONE)
        cases = {
            "draft": PLAN.replace("Status: approved", "Status: draft"),
            "no check": PLAN.replace("- Verify: `test -f two.txt`\n", ""),
            "no box": PLAN.replace("- Verify: `test -f two.txt`\n- [ ] done", "- Verify: `test -f two.txt`"),
            # refused by the guard; with no remote in this throwaway repo it could do nothing anyway
            "guard rule": PLAN.replace("- Verify: `test -f two.txt`", "- Verify: `git push --force origin main`"),
            "no tasks": PLAN.split("## Tasks")[0],
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.write_plan(text)
                self.assertEqual(1, self.run_plan().returncode)
        self.write_plan(PLAN)
        (self.root / "mine.txt").write_text("user work\n")
        with self.subTest("dirty tree"):
            self.assertEqual(1, self.run_plan().returncode)
        (self.root / "mine.txt").unlink()
        with self.subTest("protected branch"):
            self.git("switch", "-q", "main")
            self.assertEqual(1, self.run_plan().returncode)
            self.git("switch", "-q", "feat/x")
        with self.subTest("inside another run"):
            self.env["KEEL_RUN"] = "1"
            self.assertEqual(1, self.run_plan().returncode)
        self.assertEqual([], self.calls())

    def test_run_plan_refuses_to_commit_a_secret(self):
        key = "AKIA" + "Q3EGR7TPLM2XWZ5K"  # made up; split so this file has no key-shaped string
        self.steps({"sh": f"echo 'aws_key = \"{key}\"' > one.txt"}, ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertNotIn(key, self.out("log", "-p", "main..HEAD"))
        self.assertIn("secret", self.calls()[1]["prompt"].lower())
        self.assertNotIn(key, json.dumps(self.events()))

    def test_run_plan_takes_back_commits_the_session_made(self):
        key = "AKIA" + "Q3EGR7TPLM2XWZ5K"
        commit = "git add one.txt; git commit -q -m sneaky"
        self.steps({"sh": f"echo 'aws_key = \"{key}\"' > one.txt; {commit}"}, ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        log = self.out("log", "-p", "main..HEAD")
        self.assertNotIn("sneaky", log)
        self.assertNotIn(key, log)

    def test_run_plan_stops_when_the_session_switches_branch(self):
        self.steps({"sh": "git switch -q main; echo 1 > one.txt"})
        p = self.run_plan()
        self.assertEqual(rp.BLOCKED, p.returncode)
        self.assertEqual("", self.out("log", "--format=%s", "feat/x..main").strip())

    def test_run_plan_check_that_already_passes_is_flagged(self):
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`", "- Verify: `true`"))
        self.steps(ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertIn("already passes", self.calls()[0]["prompt"])
        self.assertNotIn("already passes", self.calls()[1]["prompt"])  # T2's check was red, as it should be
        self.assertIn("already passed", self.calls()[2]["prompt"])

    def test_run_plan_skips_ticked_tasks_that_still_pass(self):
        (self.root / "one.txt").write_text("1\n")
        self.git("add", "one.txt")
        self.git("commit", "-q", "-m", "one")
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`\n- [ ]", "- Verify: `test -f one.txt`\n- [x]"))
        self.steps(TWO, OK2)
        self.assertEqual(0, self.run_plan().returncode)
        self.assertEqual(2, len(self.calls()))

    def test_run_plan_reopens_a_ticked_task_whose_check_fails(self):
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`\n- [ ]", "- Verify: `test -f one.txt`\n- [x]"))
        self.steps(ONE, TWO, OK2)
        self.assertEqual(0, self.run_plan().returncode)
        self.assertEqual(3, len(self.calls()))

    def test_run_plan_leaves_other_keel_files_and_junk_out_of_commits(self):
        other = self.root / ".keel" / "plans" / "other" / "plan.md"
        other.parent.mkdir(parents=True)
        other.write_text("# mine\n")
        self.steps({"sh": "mkdir -p pkg/__pycache__; echo x > pkg/__pycache__/a.pyc; echo 1 > one.txt"}, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        files = self.out("ls-files")
        self.assertIn(".keel/plans/p/plan.md", files)
        self.assertNotIn("other", files)
        self.assertNotIn("__pycache__", files)

    def test_run_plan_records_evidence_for_the_final_commit(self):
        (self.root / ".keel" / "config.json").write_text(json.dumps({"test_command": "echo '3 passed'"}))
        self.steps(ONE, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertEqual(0, self.cli("evidence", "status").returncode, self.cli("evidence", "status").stdout)

    def test_run_plan_zero_tests_is_a_failed_check(self):
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`", "- Verify: `echo 'Ran 0 tests in 0.0s'`"))
        self.steps({}, TWO, OK2)
        p = self.run_plan("--attempts", "1")
        self.assertEqual(rp.BLOCKED, p.returncode)
        self.assertIn("no test ran", p.stdout)

    def test_run_plan_hands_a_refused_commit_back_to_the_next_session(self):
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\ntest -f formatted || { echo 'run the formatter'; exit 1; }\n")
        hook.chmod(0o755)
        self.steps(ONE, {"sh": "touch formatted"}, TWO, OK2)
        p = self.run_plan()
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertIn("run the formatter", self.calls()[1]["prompt"])

    def test_run_plan_evaluator_sees_work_done_before_the_first_run(self):
        (self.root / "one.txt").write_text("written by cook\n")
        self.git("add", "one.txt")
        self.git("commit", "-q", "-m", "one")
        self.write_plan(PLAN.replace("- Verify: `test -f one.txt`\n- [ ]", "- Verify: `test -f one.txt`\n- [x]"))
        self.steps(TWO, OK2)
        self.assertEqual(0, self.run_plan().returncode)
        diff = next((self.state / "runs").glob("*/review.diff")).read_text()
        self.assertIn("written by cook", diff)

    def test_run_plan_session_timeout_stops_the_whole_process_group(self):
        res = rp.spawn(["sh", "-c", "trap '' INT; sleep 60 & wait; sleep 60"], self.root, timeout=0.3, grace=0.2)
        self.assertTrue(res.timed_out)
        self.assertLess(res.seconds, 10)

    @unittest.skipUnless(rp.BASH, "needs bash")
    def test_run_plan_checks_are_bash_and_syntax_errors_are_found_first(self):
        self.assertTrue(rp.run_check(self.root, "diff <(echo a) <(echo a)", 10, lambda _t: None).ok)
        self.write_plan(PLAN.replace("- Verify: `test -f two.txt`", "- Verify: `if test -f two.txt`"))
        self.steps(ONE)
        p = self.run_plan()
        self.assertEqual(1, p.returncode)
        self.assertIn("cú pháp", p.stderr)
        self.assertEqual([], self.calls())

    def test_run_plan_dry_run_and_status_start_no_session(self):
        self.steps(ONE)
        p = self.run_plan("--dry-run")
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertIn("T2 — write two", p.stdout)
        self.assertEqual(0, self.run_plan("--status").returncode)
        self.assertEqual([], self.calls())


class PlanCheckTest(RunCase):
    def test_plan_check_runs_each_done_command(self):
        (self.root / "one.txt").write_text("1\n")
        p = self.cli("plan", "check", "p", "--json")
        self.assertEqual(1, p.returncode)
        items = json.loads(p.stdout)
        self.assertEqual(["pass", "fail"], [i["status"] for i in items])
        self.assertIsNone(items[0]["tail"])
        self.assertIn("exit 1", items[1]["tail"])
        (self.root / "two.txt").write_text("2\n")
        self.assertEqual(0, self.cli("plan", "check", "p").returncode)

    def test_plan_check_lists_items_without_a_command(self):
        self.write_plan(PLAN.replace("## Tasks", "- [ ] looks nice\n\n## Tasks", 1))
        items = json.loads(self.cli("plan", "check", "p", "--json").stdout)
        self.assertEqual("manual", items[-1]["status"])

    def test_plan_check_never_runs_a_draft(self):
        self.write_plan(PLAN.replace("Status: approved", "Status: draft").replace("test -f one.txt", "touch ran"))
        self.assertEqual(1, self.cli("plan", "check", "p").returncode)
        self.assertFalse((self.root / "ran").exists())


class ParseTest(unittest.TestCase):
    def test_run_plan_parse_ignores_template_comments_and_placeholders(self):
        text = (Path(__file__).resolve().parent.parent / "templates" / "plan.md").read_text(encoding="utf-8")
        plan = rp.parse(text)
        self.assertEqual([], [i.cmd for i in plan.done if i.cmd])
        self.assertTrue(rp.problems(plan))

    def test_run_plan_parse_reads_phases(self):
        plan = rp.parse(textwrap.dedent("""\
            Status: approved
            ## Phase 1
            ### T1 — a
            - Verify: `x`
            - [x] done
            ## Phase 2
            ### T2 — b
            - Files: `b.py`
            - Verify: `y && z`
            - [ ] done
            ### T3 — c
            - Files: `c.py`
            - [ ] done
            ## Risks
            ### not a task
            """))
        self.assertEqual([("T1 — a", "x", True), ("T2 — b", "y && z", False), ("T3 — c", None, False)],
                         [(t.title, t.cmd, t.ticked) for t in plan.tasks])


if __name__ == "__main__":
    unittest.main()
