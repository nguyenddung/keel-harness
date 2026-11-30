#!/usr/bin/env python3
"""keel — small CLI the Keel skills call.

  keel.py plan new <slug> [--title T]   create .keel/plans/<YYMMDD>-<slug>/plan.md
  keel.py plan list                     list plans and their status
  keel.py plan status <dir> <status>    set a plan's status (draft|approved|in-progress|done|abandoned)
  keel.py evidence record -- <cmd...>   run the test command, record the result for HEAD
  keel.py evidence status               does recorded evidence cover HEAD?
  keel.py audit [--days N]              summarise the local audit log
  keel.py doctor                        check the environment and config
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keel_lib as kl  # noqa: E402

PLAN_STATUSES = ("draft", "approved", "in-progress", "done", "abandoned")
TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "plan.md"


def _root() -> Path:
    root = kl.repo_root(Path.cwd())
    if not root:
        sys.exit("keel: not inside a git repository")
    return root


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "plan"


# ── plan ────────────────────────────────────────────────────────────────────

def plan_new(args) -> int:
    root = _root()
    name = f"{dt.date.today():%y%m%d}-{_slugify(args.slug)}"
    d = kl.plans_dir(root) / name
    if d.exists():
        print(d / "plan.md")
        print("keel: plan already exists, edit it instead", file=sys.stderr)
        return 1
    kl.ensure_keel_dir(root)
    d.mkdir(parents=True)
    body = TEMPLATE.read_text(encoding="utf-8") if TEMPLATE.exists() else "# {title}\n\nStatus: draft\n"
    body = body.replace("{title}", args.title or args.slug).replace(
        "{date}", f"{dt.date.today():%Y-%m-%d}").replace("{branch}", kl.current_branch(root) or "")
    (d / "plan.md").write_text(body, encoding="utf-8")
    print(d / "plan.md")
    return 0


def plan_list(_args) -> int:
    root = _root()
    base = kl.plans_dir(root)
    plans = sorted(base.glob("*/plan.md")) if base.is_dir() else []
    if not plans:
        print("(no plans yet: /keel:plan creates one)")
    for p in plans:
        print(f"{p.parent.name:40} {kl.read_plan_status(p)}")
    return 0


def plan_status(args) -> int:
    if args.status not in PLAN_STATUSES:
        sys.exit(f"keel: status must be one of {', '.join(PLAN_STATUSES)}")
    root = _root()
    plan = kl.plans_dir(root) / args.plan / "plan.md"
    if not plan.exists():
        sys.exit(f"keel: no plan at {plan}")
    text = plan.read_text(encoding="utf-8")
    if re.search(r"(?im)^status:.*$", text):
        text = re.sub(r"(?im)^status:.*$", f"Status: {args.status}", text, count=1)
    else:
        text = f"Status: {args.status}\n" + text
    plan.write_text(text, encoding="utf-8")
    kl.audit_write({"event": "plan_status", "plan": args.plan, "status": args.status, "cwd": str(root)})
    print(f"{args.plan}: {args.status}")
    return 0


# ── evidence ────────────────────────────────────────────────────────────────

def evidence_record(args) -> int:
    root = _root()
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        cfg = kl.load_config(root)
        if not cfg.get("test_command"):
            sys.exit("keel: give the test command after --, or set test_command in .keel/config.json")
        shell_cmd = cfg["test_command"]
    else:
        shell_cmd = " ".join(cmd) if len(cmd) > 1 else cmd[0]

    dirty = kl.tree_dirty(root)
    started = time.time()
    proc = subprocess.run(shell_cmd, shell=True, cwd=str(root), capture_output=True, text=True)
    duration = round(time.time() - started, 2)
    output = (proc.stdout or "") + (proc.stderr or "")
    sys.stdout.write(output)

    record = {
        "command": shell_cmd,
        "exit_code": proc.returncode,
        "head": kl.head_sha(root),
        "branch": kl.current_branch(root),
        "dirty": dirty,
        "duration_s": duration,
        "recorded_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "output_tail": output[-2000:],
        "plan": args.plan,
    }
    kl.ensure_keel_dir(root)
    d = kl.evidence_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / "latest.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    with (d / "log.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({k: v for k, v in record.items() if k != "output_tail"}, ensure_ascii=False) + "\n")
    kl.audit_write({"event": "evidence", "cwd": str(root), "exit_code": proc.returncode,
                    "head": record["head"], "dirty": dirty})

    verdict = "PASS" if proc.returncode == 0 else "FAIL"
    note = " (uncommitted changes: commit, then record again before shipping)" if dirty else ""
    print(f"\nkeel evidence: {verdict} exit={proc.returncode} head={str(record['head'])[:8]} "
          f"in {duration}s{note}")
    return proc.returncode


def evidence_status(_args) -> int:
    root = _root()
    ok, msg = kl.evidence_verdict(root)
    print(("OK: " if ok else "MISSING: ") + msg)
    return 0 if ok else 1


# ── audit ───────────────────────────────────────────────────────────────────

def audit(args) -> int:
    d = kl.state_dir() / "audit"
    files = sorted(d.glob("*.jsonl")) if d.is_dir() else []
    cutoff = (dt.date.today() - dt.timedelta(days=args.days - 1)).isoformat()
    files = [f for f in files if f.stem >= cutoff]
    if not files:
        print(f"(no audit records in {d} for the last {args.days} day(s))")
        return 0
    events, tools, skills, agents, gates, failures = (collections.Counter() for _ in range(6))
    sessions = set()
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if args.project and args.project not in str(r.get("cwd", "")):
                continue
            events[r.get("event")] += 1
            if r.get("session"):
                sessions.add(r["session"])
            if r.get("tool"):
                tools[r["tool"]] += 1
                if r.get("ok") is False:
                    failures[r["tool"]] += 1
                if r["tool"] == "Skill" and r.get("detail"):
                    skills[r["detail"]] += 1
                if r["tool"] in ("Agent", "Task") and r.get("detail"):
                    agents[r["detail"]] += 1
            if r.get("event") == "gate":
                gates[f"{r.get('verdict')}:{r.get('rule')}"] += 1

    def show(title, counter, n=10):
        if counter:
            print(f"\n{title}")
            for k, v in counter.most_common(n):
                print(f"  {v:6}  {k}")

    print(f"Audit {files[0].stem} → {files[-1].stem}: {sum(events.values())} events, {len(sessions)} sessions")
    show("Tools", tools)
    show("Tool failures", failures)
    show("Skills", skills)
    show("Subagents", agents)
    show("Gate decisions", gates)
    return 0


def doctor(_args) -> int:
    ok = True
    print(f"python   {sys.version.split()[0]}")
    if sys.version_info < (3, 9):
        print("  ! Keel needs Python >= 3.9")
        ok = False
    print(f"git      {kl.git(['--version'], '.') or 'NOT FOUND'}")
    root = kl.repo_root(Path.cwd())
    cfg = kl.load_config(root)
    print(f"repo     {root or '(not in a git repo)'}")
    print(f"config   user={kl.user_config_path()} {'(found)' if kl.user_config_path().exists() else '(none)'}")
    if root:
        pc = root / kl.KEEL_DIR / "config.json"
        print(f"         project={pc} {'(found)' if pc.exists() else '(none)'}")
    print(f"settings gate_mode={cfg['gate_mode']} protected={cfg['protected_branches']} "
          f"audit={cfg['audit']} language={cfg['language']}")
    print(f"audit    {kl.state_dir() / 'audit'}")
    if os.environ.get("KEEL_GATE_MODE"):
        print(f"  note: KEEL_GATE_MODE={os.environ['KEEL_GATE_MODE']} overrides config")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="keel", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="group", required=True)

    pp = sub.add_parser("plan").add_subparsers(dest="action", required=True)
    a = pp.add_parser("new"); a.add_argument("slug"); a.add_argument("--title"); a.set_defaults(fn=plan_new)
    a = pp.add_parser("list"); a.set_defaults(fn=plan_list)
    a = pp.add_parser("status"); a.add_argument("plan"); a.add_argument("status"); a.set_defaults(fn=plan_status)

    ep = sub.add_parser("evidence").add_subparsers(dest="action", required=True)
    a = ep.add_parser("record"); a.add_argument("--plan"); a.add_argument("cmd", nargs=argparse.REMAINDER)
    a.set_defaults(fn=evidence_record)
    a = ep.add_parser("status"); a.set_defaults(fn=evidence_status)

    a = sub.add_parser("audit"); a.add_argument("--days", type=int, default=7); a.add_argument("--project")
    a.set_defaults(fn=audit)
    a = sub.add_parser("doctor"); a.set_defaults(fn=doctor)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
