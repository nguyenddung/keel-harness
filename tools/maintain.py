#!/usr/bin/env python3
"""Daily maintenance for the Keel repository (run by .github/workflows/maintenance.yml).

  python3 tools/maintain.py --check            report drift, exit 1 if anything needs fixing
  python3 tools/maintain.py --fix              fix it in the working tree (the workflow commits)
  python3 tools/maintain.py --prune-branches   delete remote branches merged into main (CI)

What it keeps true:
  numbers   skill / agent / test counts and the version quoted in README, the guide,
            the architecture page and the plugin README match the code
  version   .claude-plugin/marketplace.json carries the plugin.json version
  json      every tracked .json file parses
  junk      no __pycache__/, *.pyc, .DS_Store tracked by git
  learnings .keel/learnings.md lines naming a path or keel command that is gone (reported only)
  branches  (--prune-branches) remote branches already merged into main and idle for
            --min-age-days are deleted; main/master/develop/release* are never touched

Standard library only. It never edits plugin code, only metadata and docs.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import os

ROOT = Path(os.environ.get("KEEL_REPO_ROOT") or Path(__file__).resolve().parent.parent)
PLUGIN = ROOT / "plugins" / "keel"
KEEP_BRANCHES = re.compile(r"^(main|master|develop|production|gh-pages|release.*)$")
JUNK = re.compile(r"(^|/)(__pycache__/|\.DS_Store$)|\.py[co]$")


def git(*args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


# ── facts from the code ─────────────────────────────────────────────────────

def facts() -> dict:
    skills = sorted(p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md"))
    agents = sorted(p.stem for p in (PLUGIN / "agents").glob("*.md"))
    tests = sum(len(re.findall(r"^\s+def test_\w+\(", p.read_text(encoding="utf-8"), re.M))
                for p in (PLUGIN / "tests").glob("test_*.py"))
    version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    return {"skills": len(skills), "agents": len(agents), "tests": tests, "version": version}


# Each rule: (file, regex with exactly one group = the value to keep in sync, fact key)
NUMBER_RULES = [
    ("README.md", r"skills/<tên>/SKILL\.md\s+(\d+) skill", "skills"),
    ("docs/HUONG-DAN.md", r"skills/<tên>/SKILL\.md\s+(\d+) skill", "skills"),
    ("docs/HUONG-DAN.md", r"agents/\*\.md\s+(\d+) subagent", "agents"),
    ("docs/HUONG-DAN.md", r"tests/test_keel\.py\s+(\d+) test", "tests"),
    ("docs/HUONG-DAN.md", r"danh sách (\d+) skill hiện ra", "skills"),
    ("docs/HUONG-DAN.md", r"> Phiên bản: Keel (\d+\.\d+\.\d+)", "version"),
    ("docs/HUONG-DAN.md", r"⚓ KEEL (\d+\.\d+\.\d+)", "version"),
    ("docs/kien-truc.html", r"<b>(\d+)</b><span>skill</span>", "skills"),
    ("docs/kien-truc.html", r"<b>(\d+)</b><span>subagent</span>", "agents"),
    ("docs/kien-truc.html", r"<b>(\d+)</b><span>test", "tests"),
    ("docs/kien-truc.html", r"SKILL\.md\s+(\d+) skill", "skills"),
    ("docs/kien-truc.html", r"agents/\*\.md\s+(\d+) subagent", "agents"),
    ("docs/kien-truc.html", r"Cả (\d+) skill và \d+ agent", "skills"),
    ("docs/kien-truc.html", r"Cả \d+ skill và (\d+) agent", "agents"),
    ("docs/kien-truc.html", r"Keel (\d+\.\d+\.\d+) · ", "version"),
    ("docs/kien-truc.html", r"⚓ KEEL (\d+\.\d+\.\d+)", "version"),
    ("docs/kien-truc.html", r"<footer>Keel (\d+\.\d+\.\d+)", "version"),
    ("plugins/keel/README.md", r"It provides (\d+) skills", "skills"),
]


def sync_numbers(f: dict, fix: bool) -> list[str]:
    changes = []
    for rel, pattern, key in NUMBER_RULES:
        path = ROOT / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        want = str(f[key])

        def repl(m: re.Match) -> str:
            if m.group(1) != want:
                changes.append(f"{rel}: {key} {m.group(1)} → {want}")
            s, e = m.span(1)
            return m.group(0)[: s - m.start()] + want + m.group(0)[e - m.start():]

        new = re.sub(pattern, repl, text)
        if fix and new != text:
            path.write_text(new, encoding="utf-8")
    return changes


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def sync_marketplace_version(f: dict, fix: bool) -> tuple[list[str], list[str]]:
    """plugin.json is the source of truth; never lower a version (that is reported instead)."""
    path = ROOT / ".claude-plugin" / "marketplace.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    changes, problems = [], []
    slots = [("metadata.version", data.get("metadata", {}))] + \
            [("plugins[keel].version", p) for p in data.get("plugins", []) if p.get("name") == "keel"]
    for label, node in slots:
        cur = node.get("version")
        if cur is None or cur == f["version"]:
            continue
        if _ver(cur) > _ver(f["version"]):
            problems.append(f"marketplace.json {label} = {cur} cao hơn plugin.json {f['version']}: không tự hạ, sửa tay")
            continue
        changes.append(f"marketplace.json {label} {cur} → {f['version']}")
        node["version"] = f["version"]
    if fix and changes:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return changes, problems


def check_json() -> list[str]:
    problems = []
    for rel in git("ls-files", "*.json").splitlines():
        try:
            json.loads((ROOT / rel).read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            problems.append(f"{rel}: JSON không hợp lệ ({exc})")
    return problems


def untrack_junk(fix: bool) -> list[str]:
    junk = [p for p in git("ls-files").splitlines() if JUNK.search(p)]
    if fix and junk:
        git("rm", "-q", "--cached", "--", *junk)
    return [f"gỡ file rác khỏi git: {p}" for p in junk]


def prune_branches(min_age_days: int, dry_run: bool) -> list[str]:
    git("fetch", "-q", "--prune", "origin")
    merged = [b.strip() for b in git("branch", "-r", "--merged", "origin/main").splitlines()]
    now = time.time()
    actions = []
    for ref in merged:
        if " -> " in ref or not ref.startswith("origin/"):
            continue
        name = ref[len("origin/"):]
        if KEEP_BRANCHES.match(name):
            continue
        last = int(git("log", "-1", "--format=%ct", ref).strip() or "0")
        age = (now - last) / 86400
        if age < min_age_days:
            continue
        actions.append(f"xoá nhánh đã merge: {name} (commit cuối {age:.0f} ngày trước)")
        if not dry_run:
            git("push", "-q", "origin", "--delete", name)
    return actions


def stale_learnings() -> list[str]:
    """Learnings lines that point at things gone from the repo; a report, never a failure."""
    if not (PLUGIN / "scripts" / "keel_lib.py").exists():
        return []
    sys.path.insert(0, str(PLUGIN / "scripts"))
    try:
        import keel_lib as kl
        return [f"learnings dòng {n}: {why}" for n, _line, why in kl.stale_learnings(ROOT, kl.keel_commands())]
    except Exception as e:  # the bot must not fail on this check
        return [f"learnings: không kiểm được ({e})"]
    finally:
        sys.path.remove(str(PLUGIN / "scripts"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--fix", action="store_true")
    mode.add_argument("--prune-branches", action="store_true")
    ap.add_argument("--min-age-days", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true", help="(prune) only list")
    ap.add_argument("--report", help="append a Markdown summary here (e.g. $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--message", help="write a commit message here when something changed")
    args = ap.parse_args(argv)

    if args.prune_branches:
        actions = prune_branches(args.min_age_days, args.dry_run)
        lines = actions or ["không có nhánh đã merge nào cần xoá"]
        print("\n".join(lines))
        if args.report:
            with open(args.report, "a", encoding="utf-8") as fh:
                fh.write("### Nhánh\n" + "".join(f"- {x}\n" for x in lines))
        return 0

    f = facts()
    mk_changes, mk_problems = sync_marketplace_version(f, args.fix)
    changes = sync_numbers(f, args.fix) + mk_changes + untrack_junk(args.fix)
    problems = check_json() + mk_problems
    stale = stale_learnings()
    print(f"Keel {f['version']}: {f['skills']} skill · {f['agents']} agent · {f['tests']} test")
    for c in changes:
        print(("✔ " if args.fix else "! ") + c)
    for p in problems:
        print("✘ " + p)
    for st in stale:
        print("! " + st)
    if not changes and not problems:
        print("✔ không có gì lệch")
    if args.report:
        with open(args.report, "a", encoding="utf-8") as fh:
            fh.write(f"## Bảo trì Keel {f['version']}\n\n{f['skills']} skill · {f['agents']} agent · "
                     f"{f['tests']} test\n\n")
            fh.write("".join(f"- {c}\n" for c in changes) or "- không có gì lệch\n")
            fh.write("".join(f"- ✘ {p}\n" for p in problems))
            fh.write("".join(f"- ! {st}\n" for st in stale))
    if args.message and changes:
        Path(args.message).write_text(
            "chore(maintenance): đồng bộ số liệu, version và dọn repo\n\n" +
            "".join(f"- {c}\n" for c in changes) + "\nTự động bởi .github/workflows/maintenance.yml\n",
            encoding="utf-8")
    if problems:
        return 2
    return 1 if (args.check and changes) else 0


if __name__ == "__main__":
    sys.exit(main())
