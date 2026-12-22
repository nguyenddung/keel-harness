#!/usr/bin/env python3
"""keel — small CLI the Keel skills call.

  keel.py plan new <slug> [--title T]   create .keel/plans/<YYMMDD>-<slug>/plan.md
  keel.py plan list                     list plans and their status
  keel.py plan status <dir> <status>    set a plan's status (draft|approved|in-progress|done|abandoned)
  keel.py plan check <dir>              run the command of every Done item now
  keel.py run <dir> [--dry-run|--status] carry out an approved plan unattended: a fresh Claude
                                        session per task, checks run outside the model, a
                                        read-only evaluator, a budget; run again to resume
  keel.py evidence record -- <cmd...>   run the test command, record the result for HEAD
  keel.py evidence status               does recorded evidence cover HEAD?
  keel.py audit [--days N]              summarise the local audit log
  keel.py doctor                        check the environment and config
  keel.py status                        show every switch and where its value comes from
  keel.py toggle <part> [on|off] [--repo]
                                        part: all | guard | gate | audit | context | verify
                                        no on/off = flip; --repo = only this repo
  keel.py gate <warn|block|off> [--repo]
  keel.py install-cli [--with-ccs]      put a `keel` command in ~/.local/bin (+ CCS proxy)
  keel.py prepush install [--chain] [--force]
                                        add Keel's git pre-push hook to this clone
  keel.py prepush uninstall | status    remove it (restoring a chained hook) / show it
  keel.py init [--dry-run] [--force] [--chain] [--no-prepush] [--private]
                                        set this repo up in one command
  keel.py state                         repo state as JSON (branch, mode, evidence, plans…)
  keel.py affected [--base REF] [--run] tests the change can affect; --run runs only them
  keel.py mutate [--max N] [--file F]  mutation test the changed lines
  keel.py proof run                     run the bug proofs in .keel/proofs
  keel [-P PROFILE] [claude args…]     start the Keel CLI (Claude Code + Keel look); e.g. keel -c
  keel.py cli init | show               customise it: ~/.config/keel/cli.json
  keel.py ci check [--base REF] [--junit F] hard gate for CI (fail-closed)
  keel.py ci init [--platform gitlab|github] vendor Keel + write the CI job
  keel.py bench [-n N] [--compare CMD] [--tokens]
                                        measure hook latency and token cost
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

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


def plan_goal(args) -> int:
    """One `/goal` line from a plan's Done items, for the user to paste.

    The /goal evaluator is a small model that reads only the conversation and runs no tools, so the condition
    asks for each verification command's output to be shown in the conversation."""
    plan = kl.plans_dir(_root()) / args.plan / "plan.md"
    if not plan.exists():
        sys.exit(f"keel: no plan at {plan}")
    parts, bare = [], []
    for item in kl.done_items(plan.read_text(encoding="utf-8")):
        what, _, how = item.partition("— verified by:")
        what, cmd = what.strip(" —-"), re.search(r"`([^`]+)`", how)
        if not what.strip(". ") or (cmd and not cmd.group(1).strip(". ")):
            continue  # the template placeholder
        if cmd:
            parts.append(f"{what} (`{cmd.group(1)}` passes)")
        else:
            parts.append(what)
            bare.append(what)
    if not parts:
        print(f"keel: plan {args.plan} has no Done items yet: write them under '## Done when' first",
              file=sys.stderr)
        return 1
    for what in bare:
        print(f"keel: «{what}» has no `verified by:` command; the goal evaluator can judge it only from "
              "what Claude writes", file=sys.stderr)
    print(f"/goal Every Done item of plan {args.plan} holds: " + "; ".join(parts)
          + ". Run each command in this session and show its output in the conversation, then tick the items "
          f"in plan.md; stop after {args.turns} turns.")
    return 0


def plan_check(args) -> int:
    import run_plan
    return run_plan.check(_root(), args.plan, args.json, args.minutes, count_tests)


def run_cmd(args) -> int:
    import run_plan
    return run_plan.main(_root(), args, count_tests,
                         lambda plan: evidence_record(argparse.Namespace(cmd=[], plan=plan)))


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

TEST_COUNT_PATTERNS = (
    # (regex, how to combine several matches)
    (re.compile(r"^Ran (\d+) tests? in ", re.M), sum),                        # unittest
    (re.compile(r"^Tests:\s.*?(\d+) total", re.M), sum),                      # jest / vitest
    (re.compile(r"^test result: \w+\. (\d+) passed; (\d+) failed", re.M), sum),  # cargo
    (re.compile(r"(?:^|[ =])(\d+) (?:passed|failed|errors?)\b", re.M), sum),   # pytest
)


def count_tests(output: str) -> Optional[int]:
    """Tests the run executed, read from the runner's summary; None when unknown."""
    for rx, combine in TEST_COUNT_PATTERNS:
        found = rx.findall(output)
        if found:
            nums = [int(x) for m in found for x in (m if isinstance(m, tuple) else (m,))]
            return combine(nums)
    if re.search(r"\bno tests ran\b|collected 0 items", output):
        return 0
    return None


def evidence_record(args) -> int:
    root = _root()
    cmd = args.cmd
    cfg = kl.load_config(root)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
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
        "tests": count_tests(output),
        "config_command": cfg.get("test_command"),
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
    problem = kl.evidence_problem(record, cfg) if proc.returncode == 0 else None
    if problem:
        note += f"\n  ! không được ship gate tính: {problem}"
    if record["tests"] is not None:
        note = f" · {record['tests']} test" + note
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
    if root:
        import prepush as pp
        print(f"prepush  {pp.status(root)}")
    if os.environ.get("KEEL_GATE_MODE"):
        print(f"  note: KEEL_GATE_MODE={os.environ['KEEL_GATE_MODE']} overrides config")
    errors = kl.recent_hook_errors()
    if errors:
        ok = False
        print(f"hook errors (24h): {len(errors)} — hook fail-open, nên phần bảo vệ đó đã không chạy:")
        seen = collections.Counter((e["hook"], e["error"]) for e in errors)
        for (hook, err), n in seen.most_common(5):
            print(f"  ! {n}× {hook}: {err}")
        print(f"  (log: {kl.hook_errors_path()})")
    else:
        print("hooks    không có lỗi trong 24h")
    return 0 if ok else 1


# ── switches ────────────────────────────────────────────────────────────────

# part -> (config key, value when on, value when off, label)
SWITCHES = {
    "all": ("enabled", True, False, "Keel (công tắc tổng)"),
    "guard": ("guard.enabled", True, False, "Guard chặn lệnh nguy hiểm"),
    "gate": ("gate_mode", "warn", "off", "Gate quy trình (evidence, nhánh bảo vệ)"),
    "audit": ("audit.enabled", True, False, "Audit log"),
    "context": ("session_context", True, False, "Trạng thái đầu phiên"),
    "verify": ("verify_on_stop", True, False, "Nhắc chạy test trước khi dừng (Stop hook)"),
}


def _get(cfg: dict, dotted: str):
    node = cfg
    for part in dotted.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def _is_on(part: str, value) -> bool:
    return value != "off" if part == "gate" else bool(value)


def _target_path(args) -> Path:
    if getattr(args, "repo", False):
        return kl.project_config_path(_root())
    return kl.user_config_path()


def status(_args) -> int:
    root = kl.repo_root(Path.cwd())
    cfg = kl.load_config(root)
    master = cfg.get("enabled", True)
    print(f"Keel {'BẬT' if master else 'TẮT'}" + ("" if master else "  (mọi hook đang nghỉ)"))
    for part, (key, _on, _off, label) in SWITCHES.items():
        if part == "all":
            continue
        value = _get(cfg, key)
        on = _is_on(part, value) and master
        extra = f" ({value})" if part == "gate" else ""
        print(f"  {'●' if on else '○'} {part:8} {'on ' if _is_on(part, value) else 'off'}{extra:9} {label}")
    print(f"\nuser config:    {kl.user_config_path()}")
    if root:
        print(f"project config: {kl.project_config_path(root)}"
              f"{'' if kl.project_config_path(root).exists() else ' (chưa có)'}")
    if os.environ.get("KEEL_GATE_MODE"):
        print(f"env: KEEL_GATE_MODE={os.environ['KEEL_GATE_MODE']} (ghi đè gate)")
    return 0


def _set_switch(part: str, turn_on: bool, args) -> int:
    key, on_val, off_val, label = SWITCHES[part]
    path = _target_path(args)
    kl.write_config_value(path, key, on_val if turn_on else off_val)
    kl.audit_write({"event": "toggle", "part": part, "on": turn_on, "file": str(path),
                    "cwd": str(Path.cwd())})
    print(f"{label}: {'BẬT' if turn_on else 'TẮT'}  → {path}")
    if part != "all" and turn_on and not kl.load_config(kl.repo_root(Path.cwd())).get("enabled", True):
        print("  lưu ý: công tắc tổng đang TẮT, bật bằng: keel toggle all on")
    return 0


def toggle(args) -> int:
    part = args.part
    if part not in SWITCHES:
        sys.exit(f"keel: part must be one of {', '.join(SWITCHES)}")
    if args.state in ("on", "off"):
        turn_on = args.state == "on"
    elif args.state is None:
        cfg = kl.load_config(kl.repo_root(Path.cwd()))
        turn_on = not _is_on(part, _get(cfg, SWITCHES[part][0]))
    else:
        sys.exit("keel: state must be on or off")
    return _set_switch(part, turn_on, args)


def gate(args) -> int:
    path = _target_path(args)
    kl.write_config_value(path, "gate_mode", args.mode)
    kl.audit_write({"event": "toggle", "part": "gate", "mode": args.mode, "file": str(path),
                    "cwd": str(Path.cwd())})
    print(f"Gate quy trình: {args.mode}  → {path}")
    return 0


LAUNCHER_MARK = "# keel-launcher"


def launcher_path() -> Path:
    return Path.home() / ".local" / "bin" / "keel"


def install_cli(_args) -> int:
    target = launcher_path()
    if target.exists() and LAUNCHER_MARK not in target.read_text(errors="ignore"):
        sys.exit(f"keel: {target} already exists and was not written by Keel; leaving it alone")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f'#!/bin/sh\n{LAUNCHER_MARK}\nexec python3 "{Path(__file__).resolve()}" "$@"\n',
                      encoding="utf-8")
    target.chmod(0o755)
    print(f"installed {target} → {Path(__file__).resolve()}")
    if str(target.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"  lưu ý: {target.parent} chưa có trong PATH")
    import shutil
    if getattr(_args, "with_ccs", False):
        import ccs_menu
        return ccs_menu.install()
    if not shutil.which("ccs"):
        print("  proxy CCS chưa cài: `keel ccs install` (hoặc `keel install-cli --with-ccs`)")
    return 0


# ── upgrade ─────────────────────────────────────────────────────────────────

PLUGIN_ID = "keel@keel"
PLUGIN_IDS = (PLUGIN_ID, "keel-panel@keel")   # everything this marketplace ships


def _keel_installs(claude: str) -> list:
    out = subprocess.run([claude, "plugin", "list", "--json"], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"keel: `claude plugin list --json` lỗi: {out.stderr.strip()}")
    data = json.loads(out.stdout or "[]")
    if isinstance(data, dict):
        data = data.get("plugins", [])
    return [i for i in data if i.get("id") in PLUGIN_IDS]


def upgrade(args) -> int:
    """Pull the newest Keel into every place it is installed (user, project, local scopes)."""
    import shutil
    claude = shutil.which("claude")
    if not claude:
        print("keel: không tìm thấy lệnh `claude` trong PATH. Trong Claude Code gõ: "
              "/plugin marketplace update keel rồi /plugin update keel@keel")
        return 1
    before = _keel_installs(claude)
    if not before:
        print(f"keel: chưa cài {PLUGIN_ID}. Cài: claude plugin install {PLUGIN_ID}")
        return 1
    steps = [(None, [claude, "plugin", "marketplace", "update", args.marketplace])]
    skipped = []
    for inst in before:
        scope, project = inst.get("scope", "user"), inst.get("projectPath")
        if scope in ("project", "local"):
            if not project or not Path(project).is_dir():
                skipped.append(f"{scope} ({project or '?'}): thư mục project không còn, bỏ qua")
                continue
        else:
            project = None
        steps.append((project, [claude, "plugin", "update", inst["id"], "--scope", scope]))
    for cwd, cmd in steps:
        shown = "claude " + " ".join(cmd[1:]) + (f"   (trong {cwd})" if cwd else "")
        if args.dry_run:
            print(shown)
            continue
        print(f"→ {shown}")
        if subprocess.run(cmd, cwd=cwd).returncode != 0:
            print(f"keel: lệnh trên lỗi, dừng lại. Chạy tay để xem chi tiết: {shown}")
            return 1
    for s in skipped:
        print(f"  – {s}")
    if args.dry_run:
        return 0
    old = {(i.get("id"), i.get("scope"), i.get("projectPath")): i.get("version") for i in before}
    print("\nKeel:")
    for inst in _keel_installs(claude):
        key = (inst.get("id"), inst.get("scope"), inst.get("projectPath"))
        prev, now = old.get(key, "?"), inst.get("version", "?")
        where = inst["id"].split("@")[0] + " · " + inst.get("scope") + \
            (f" ({inst['projectPath']})" if inst.get("projectPath") else "")
        print(f"  {where:40} {prev} → {now}" if prev != now else f"  {where:40} {now} (đã mới nhất)")
        if inst.get("scope") == "user" and inst.get("id") == PLUGIN_ID:
            _repoint_launcher(Path(inst.get("installPath", "")) / "scripts" / "keel.py")
    print("\nKhởi động lại Claude Code (hoặc gõ /reload-plugins) để dùng bản mới.")
    return 0


def _repoint_launcher(script: Path) -> None:
    target = launcher_path()
    if script.is_file() and target.is_file() and LAUNCHER_MARK in target.read_text(errors="ignore") \
            and str(script) not in target.read_text(errors="ignore"):
        target.write_text(f'#!/bin/sh\n{LAUNCHER_MARK}\nexec python3 "{script}" "$@"\n', encoding="utf-8")
        print(f"  lệnh keel → {script}")


# ── git pre-push hook ───────────────────────────────────────────────────────

def prepush_cmd(args) -> int:
    import prepush as pp
    if args.action == "run":
        return pp.run(args.rest, sys.stdin.read())
    root = _root()
    if args.action == "install":
        launcher = launcher_path()
        if not launcher.exists() or LAUNCHER_MARK in launcher.read_text(errors="ignore"):
            install_cli(args)
        ok, msg = pp.install(root, str(Path(__file__).resolve()), args.chain, args.force)
        if ok:
            kl.audit_write({"event": "prepush_install", "cwd": str(root)})
    elif args.action == "uninstall":
        ok, msg = pp.uninstall(root)
    else:
        ok, msg = True, f"pre-push hook: {pp.status(root)}"
    print(msg if ok else f"keel: {msg}", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


# ── phase 2: affected tests, mutation, proofs ───────────────────────────────

def affected_cmd(args) -> int:
    import affected as af
    root = _root()
    base = args.base or af.default_base(root)
    changed = af.changed_files(root, base)
    sel = af.affected_tests(root, changed)
    cfg = kl.load_config(root)
    cmd = None if sel["full"] else af.selective_command(cfg.get("test_command"), sel["tests"])
    if args.json:
        print(json.dumps({"base": base, "changed": changed, **sel, "command": cmd},
                         ensure_ascii=False, indent=2))
        if not args.run:
            return 0
    else:
        print(f"base: {base[:12]} · {len(changed)} file thay đổi")
        if sel["full"]:
            print(f"→ chạy cả suite: {sel['reason']}")
        elif not sel["tests"]:
            print("→ không test nào bị ảnh hưởng" + (" (chỉ đổi file không phải Python)" if changed else ""))
        else:
            print(f"→ {len(sel['tests'])} file test bị ảnh hưởng:")
            for t in sel["tests"]:
                print(f"   {t}")
        if sel.get("unmapped"):
            print(f"   (không ánh xạ được: {', '.join(sel['unmapped'][:8])})")
    if not args.run:
        return 0
    if sel["full"] or (sel["tests"] and not cmd):
        cmd = cfg.get("test_command")
        if not cmd:
            sys.exit("keel: chưa có test_command (chạy keel init)")
        print(f"$ {cmd}  (cả suite)")
    elif not sel["tests"]:
        return 0
    else:
        print(f"$ {cmd}")
    kl.audit_write({"event": "affected_run", "cwd": str(root), "tests": len(sel["tests"]),
                    "full": sel["full"]}, cfg)
    sys.stdout.flush()
    rc = subprocess.run(cmd, shell=True, cwd=str(root)).returncode
    print("\n(chỉ là vòng lặp nhanh: không ghi evidence; trước khi ship chạy /keel:test cả suite)")
    return rc


def mutate_cmd(args) -> int:
    import affected as af
    import mutate as mu
    root = _root()
    base = args.base or af.default_base(root)
    rep = mu.run(root, base, args.max, args.timeout, args.file)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    if rep["restored"]:
        print(f"! khôi phục file từ lần chạy bị ngắt: {', '.join(rep['restored'])}")
    if rep.get("note"):
        print(rep["note"])
    for s in rep["skipped"]:
        print(f"- bỏ qua {s['file']}: {s['reason']}")
    if rep["total"]:
        pct = int(100 * rep["killed"] / rep["total"])
        print(f"\nMutation trên dòng vừa sửa: {rep['killed']}/{rep['total']} bị test bắt ({pct}%)")
        if rep["survived"]:
            print("Sống sót (test không phát hiện code sai ở đây):")
            for s in rep["survived"]:
                print(f"   {s['file']}:{s['line']}  {s['mutation']}")
            print("→ thêm test chốt đúng hành vi đó (biên, nhánh, giá trị trả về), "
                  "hoặc ghi lý do nếu đó là mutant tương đương.")
    return 0


def proof_cmd(args) -> int:
    root = _root()
    pdir = root / kl.KEEL_DIR / "proofs"
    proofs = sorted(pdir.glob("**/test_*.py")) if pdir.is_dir() else []
    if not proofs:
        print("(chưa có proof: agent keel:bug-prover viết vào .keel/proofs/test_*.py)")
        return 0
    cmd0 = kl.load_config(root).get("test_command") or "python3 -m pytest -q"
    results = []
    for p in proofs:
        rel = str(p.relative_to(root))
        if "pytest" in cmd0:
            cmd = f"{cmd0} -p no:cacheprovider {shlex.quote(rel)}"
        else:
            # `.keel` is not an importable package name, so let unittest discover the
            # file from its own folder; the repo root stays importable via the cwd.
            head = cmd0.split(" discover", 1)[0]
            runner, _, flags = head.partition("-m unittest")   # `discover` must come first
            folder = shlex.quote(str(p.parent.relative_to(root)))
            cmd = (f"{runner}-m unittest discover -s {folder} -t {folder} "
                   f"-p {shlex.quote(p.name)} {flags.strip()}").strip()
        proc = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True, text=True)
        out = proc.stdout + proc.stderr
        # Only an assertion failure proves a bug; an import/syntax/fixture error proves nothing.
        if proc.returncode == 0:
            verdict = "not-reproduced"
        elif "pytest" in cmd0:
            verdict = "confirmed" if proc.returncode == 1 and not re.search(r"\d+ errors?\b", out) else "error"
        else:
            verdict = "error" if "errors=" in out or "failures=" not in out else "confirmed"
        results.append({"proof": rel, "verdict": verdict, "tail": out.strip().splitlines()[-3:]})
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        label = {"confirmed": "✘ BUG XÁC NHẬN (test fail trên code hiện tại)",
                 "not-reproduced": "○ không tái hiện (test pass) → bỏ finding",
                 "error": "? proof lỗi (import/cú pháp) → sửa proof"}
        for r in results:
            print(f"{r['proof']}: {label[r['verdict']]}")
    kl.audit_write({"event": "proof_run", "cwd": str(root),
                    "confirmed": sum(r["verdict"] == "confirmed" for r in results), "total": len(results)})
    return 0


def init_cmd(args) -> int:
    import init_repo
    root = _root()
    if args.prepush and not args.dry_run:
        launcher = launcher_path()
        if not launcher.exists() or LAUNCHER_MARK in launcher.read_text(errors="ignore"):
            install_cli(args)
    return init_repo.init(root, str(Path(__file__).resolve()), args.dry_run, args.force,
                          args.chain, args.prepush, args.private)


def learnings_check(_args) -> int:
    root = kl.repo_root(Path.cwd()) or Path.cwd()
    stale = kl.stale_learnings(root, kl.keel_commands())
    if not stale:
        print(f"✔ learnings: {kl.learnings_count(root)} dòng, không dòng nào trỏ tới thứ đã mất")
        return 0
    print(kl.notice("LEARNINGS CŨ", [f"dòng {n}: {why} — {line[:90]}" for n, line, why in stale],
                    "sửa hoặc xoá các dòng này trong .keel/learnings.md"))
    return 1


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # `keel`, `keel -P deepseek`, `keel -c`, `keel launch …` start the Keel CLI (Claude Code).
    if not argv or argv[0] == "launch" or (argv[0].startswith("-") and argv[0] not in ("-h", "--help")):
        import cli_launch
        return cli_launch.launch(argv[1:] if argv and argv[0] == "launch" else argv)
    if argv[0] == "ccs":  # its own parser: `keel ccs -h` must reach it, not the top-level one
        import ccs_menu
        return ccs_menu.main(argv[1:])
    p = argparse.ArgumentParser(prog="keel", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="group", required=True)

    pp = sub.add_parser("plan").add_subparsers(dest="action", required=True)
    a = pp.add_parser("new"); a.add_argument("slug"); a.add_argument("--title"); a.set_defaults(fn=plan_new)
    a = pp.add_parser("list"); a.set_defaults(fn=plan_list)
    a = pp.add_parser("status"); a.add_argument("plan"); a.add_argument("status"); a.set_defaults(fn=plan_status)
    a = pp.add_parser("goal", help="print a /goal line built from the plan's Done items")
    a.add_argument("plan"); a.add_argument("--turns", type=int, default=30); a.set_defaults(fn=plan_goal)

    a = pp.add_parser("check", help="run the command of every Done item now")
    a.add_argument("plan"); a.add_argument("--json", action="store_true")
    a.add_argument("--minutes", type=float, default=30, help="cap per command (default 30)")
    a.set_defaults(fn=plan_check)

    a = sub.add_parser("run", help="carry out an approved plan unattended; run again to resume")
    a.add_argument("plan")
    a.add_argument("--dry-run", action="store_true", help="show the tasks and checks, start nothing")
    a.add_argument("--status", action="store_true", help="progress, sessions and cost so far")
    a.add_argument("--max-usd", type=float, default=10, help="cap for this plan, all runs together (default 10)")
    a.add_argument("--attempts", type=int, default=3, choices=range(1, 11), metavar="N",
                   help="sessions per task, and final-check rounds (default 3)")
    a.add_argument("--minutes", type=float, default=45, help="cap per session and per check (default 45)")
    a.add_argument("--model", help="model for the working sessions")
    a.add_argument("--judge-model", help="model for the evaluator (default: --model)")
    a.add_argument("--permission-mode", default="auto", choices=["auto", "acceptEdits", "dontAsk"])
    a.add_argument("--no-review", action="store_true", help="skip the evaluator session")
    a.add_argument("--claude", default="claude", help=argparse.SUPPRESS)
    a.set_defaults(fn=run_cmd)

    ep = sub.add_parser("evidence").add_subparsers(dest="action", required=True)
    a = ep.add_parser("record"); a.add_argument("--plan"); a.add_argument("cmd", nargs=argparse.REMAINDER)
    a.set_defaults(fn=evidence_record)
    a = ep.add_parser("status"); a.set_defaults(fn=evidence_status)

    a = sub.add_parser("audit"); a.add_argument("--days", type=int, default=7); a.add_argument("--project")
    a.set_defaults(fn=audit)
    a = sub.add_parser("doctor"); a.set_defaults(fn=doctor)
    a = sub.add_parser("status"); a.set_defaults(fn=status)
    a = sub.add_parser("toggle"); a.add_argument("part"); a.add_argument("state", nargs="?")
    a.add_argument("--repo", action="store_true"); a.set_defaults(fn=toggle)
    a = sub.add_parser("gate"); a.add_argument("mode", choices=["warn", "block", "off"])
    a.add_argument("--repo", action="store_true"); a.set_defaults(fn=gate)
    a = sub.add_parser("install-cli")
    a.add_argument("--with-ccs", action="store_true", help="also install CCS (npm @kaitranntt/ccs)")
    a.set_defaults(fn=install_cli)
    a = sub.add_parser("upgrade", help="update Keel everywhere it is installed (marketplace + every scope)")
    a.add_argument("--dry-run", action="store_true", help="only print the commands")
    a.add_argument("--marketplace", default="keel")
    a.set_defaults(fn=upgrade)
    a = sub.add_parser("prepush")
    a.add_argument("action", choices=["install", "uninstall", "status", "run"])
    a.add_argument("--chain", action="store_true", help="keep an existing pre-push hook and run it first")
    a.add_argument("--force", action="store_true", help="install even when core.hooksPath is set")
    a.add_argument("rest", nargs="*", help="(run) the remote name and URL git passes")
    a.set_defaults(fn=prepush_cmd)
    a = sub.add_parser("init", help="set this repo up: config, test command, pre-push hook")
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--force", action="store_true", help="overwrite detected keys that are already set")
    a.add_argument("--chain", action="store_true", help="keep an existing pre-push hook")
    a.add_argument("--no-prepush", dest="prepush", action="store_false")
    a.add_argument("--private", action="store_true",
                   help="hide .keel/ via .git/info/exclude: no Keel file shows up for teammates")
    a.set_defaults(fn=init_cmd)
    a = sub.add_parser("state", help="repo state as JSON (used by /keel:go)")
    a.set_defaults(fn=lambda a: print(json.dumps(
        __import__("init_repo").state(kl.repo_root(Path.cwd())), ensure_ascii=False, indent=2)) or 0)
    a = sub.add_parser("affected", help="tests affected by the change (import graph)")
    a.add_argument("--base", help="git ref to diff against (default: fork point with origin)")
    a.add_argument("--run", action="store_true", help="run only those tests")
    a.add_argument("--json", action="store_true")
    a.set_defaults(fn=affected_cmd)
    a = sub.add_parser("mutate", help="mutation test the changed lines")
    a.add_argument("--base")
    a.add_argument("--max", type=int, default=25, help="max mutants (default 25)")
    a.add_argument("--timeout", type=float, default=60, help="seconds per test run")
    a.add_argument("--file", action="append", help="only this file (repeatable)")
    a.add_argument("--json", action="store_true")
    a.set_defaults(fn=mutate_cmd)
    a = sub.add_parser("proof", help="run bug proofs in .keel/proofs")
    a.add_argument("action", choices=["run"])
    a.add_argument("--json", action="store_true")
    a.set_defaults(fn=proof_cmd)
    a = sub.add_parser("cli", help="customise the Keel CLI look (status line, spinner, profiles)")
    a.add_argument("action", choices=["init", "show", "theme"])
    a.add_argument("name", nargs="?", help="theme: ocean | forest | sunset | mono")
    a.add_argument("--force", action="store_true")
    a.set_defaults(fn=lambda a: __import__("cli_launch").cli_init(a.force) if a.action == "init"
                   else __import__("cli_launch").cli_theme(a.name) if a.action == "theme"
                   else __import__("cli_launch").cli_show())
    sub.add_parser("ccs", help="menu for CCS / CLIProxy: dashboard, status, quota, sign-in, start/stop")
    a = sub.add_parser("ci", help="hard gate for CI: keel ci check | keel ci init")
    a.add_argument("action", choices=["check", "init"])
    a.add_argument("--base", help="(check) base commit/ref; default: from CI env or fork point")
    a.add_argument("--junit", help="(check) write a JUnit XML report here")
    a.add_argument("--json", action="store_true")
    a.add_argument("--only", action="append", choices=["tests", "forbidden", "secrets", "policy", "plan", "mutation"],
                   help="(check) run only these checks (repeatable)")
    a.add_argument("--platform", choices=["gitlab", "github"], help="(init) default: from the origin URL")
    a.add_argument("--force", action="store_true", help="(init) refresh the vendored copy/workflow")
    a.set_defaults(fn=lambda a: __import__("ci_gate").check(_root(), a.base, a.junit, a.json, a.only)
                   if a.action == "check" else __import__("ci_gate").init(_root(), a.platform, a.force))
    a = sub.add_parser("learnings", help="check .keel/learnings.md for lines naming gone paths or commands")
    a.add_argument("action", choices=["check"]); a.set_defaults(fn=learnings_check)
    a = sub.add_parser("bench", help="measure hook latency and always-on token cost")
    a.add_argument("-n", type=int, default=30)
    a.add_argument("--compare", help="another hook command to time with the same payloads")
    a.add_argument("--json", action="store_true")
    a.add_argument("--tokens", action="store_true", help="also ask claude for the always-on token cost")
    a.set_defaults(fn=lambda a: __import__("bench").run(a.n, a.compare, a.json, a.tokens))

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
