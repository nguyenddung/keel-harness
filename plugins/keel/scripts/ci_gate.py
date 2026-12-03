"""keel ci — Keel's hard gate on CI (GitLab CI, GitHub Actions, or locally).

`keel ci check` runs in the pipeline of a merge request / pull request and FAILS
the job (exit 1) when the change breaks the policy. It is fail-closed: an internal
error also fails the job (exit 2). Combined with the platform setting "pipelines
must succeed" (GitLab) or a required status check (GitHub), nothing merges past it.

Checks (each can be tuned in the "ci" section of .keel/config.json):
  tests        the project's test_command passes, and actually ran tests
  forbidden    no secrets-shaped or machine-local files in the diff (.env, keys, evidence)
  secrets      no high-confidence secret (keys, tokens) in the added lines (secret_scan)
  policy       the diff does not touch Keel/CI policy files, unless the MR carries the
               policy-change label (so a change cannot quietly switch its own gate off)
  plan         branches matching require_plan have a Keel plan, all tasks ticked
  mutation     mutation score on the changed lines ≥ min_mutation_score

The policy is read from the BASE commit (the target branch), never from the change
under review, so an MR cannot loosen the rules that judge it.

`keel ci init` vendors Keel's scripts into .keel/ci/keel/ and writes the CI job
(GitLab include file and/or GitHub workflow). It never edits your existing CI file.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

import keel_lib as kl

ZERO = "0" * 40

DEFAULT_POLICY = {
    "run_tests": True,
    "no_tests_is_failure": True,
    "scan_secrets": True,
    "forbid_paths": [".env", "**/.env", "*.pem", "**/*.pem", "**/id_rsa*", "**/id_ed25519*",
                     ".keel/evidence/*", ".keel/cache/*", ".keel/proofs/*"],
    "protect_paths": [".keel/config.json", ".keel/ci/**", ".gitlab-ci.yml", ".github/workflows/**"],
    "policy_change_label": "keel-policy-change",
    "require_plan": [],
    "plan_must_be_done": True,
    "min_mutation_score": None,
    "max_mutants": 25,
    "mutation_timeout": 120,
    "test_timeout": 3600,
}

NO_TESTS_PATTERNS = [r"\bRan 0 tests?\b", r"\bcollected 0 items\b", r"\bno tests ran\b",
                     r"\b0 passed\b(?!.*\b[1-9]\d* (failed|passed)\b)", r"No tests found"]


# ── context ─────────────────────────────────────────────────────────────────

class Context:
    def __init__(self, root: Path, platform: str, branch: str | None, base: str,
                 target: str | None, labels: list[str]):
        self.root, self.platform, self.branch = root, platform, branch
        self.base, self.target, self.labels = base, target, labels


def _github_event() -> dict:
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            return json.load(fh)
    except (KeyError, OSError, ValueError):
        return {}


def detect_context(root: Path, base_arg: str | None) -> Context:
    env = os.environ
    labels: list[str] = []
    if env.get("GITLAB_CI"):
        platform = "gitlab"
        branch = env.get("CI_MERGE_REQUEST_SOURCE_BRANCH_NAME") or env.get("CI_COMMIT_BRANCH") \
            or env.get("CI_COMMIT_REF_NAME")
        target = env.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME")
        base = env.get("CI_MERGE_REQUEST_DIFF_BASE_SHA") or ""
        if not base and env.get("CI_COMMIT_BEFORE_SHA", ZERO) != ZERO:
            base = env["CI_COMMIT_BEFORE_SHA"]
        labels = [x.strip() for x in env.get("CI_MERGE_REQUEST_LABELS", "").split(",") if x.strip()]
    elif env.get("GITHUB_ACTIONS"):
        platform = "github"
        event = _github_event()
        branch = env.get("GITHUB_HEAD_REF") or env.get("GITHUB_REF_NAME")
        target = env.get("GITHUB_BASE_REF") or None
        base = ""
        if target:
            base = kl.git(["merge-base", "HEAD", f"origin/{target}"], root) or ""
            labels = [lb.get("name", "") for lb in (event.get("pull_request") or {}).get("labels", [])]
        elif event.get("before", ZERO) != ZERO:
            base = event["before"]
    else:
        platform = "local"
        branch = kl.current_branch(root)
        target = None
        base = ""
    if base_arg:
        base = base_arg
    if not base:
        import affected as af
        base = af.default_base(root)
    resolved = kl.git(["rev-parse", "--verify", "-q", f"{base}^{{commit}}"], root)
    if not resolved:
        raise RuntimeError(f"không tìm thấy commit base '{base}' (CI cần clone đủ lịch sử: GIT_DEPTH=0 / fetch-depth: 0)")
    return Context(root, platform, branch, resolved, target, labels)


def load_policy(ctx: Context) -> tuple[dict, str]:
    """CI policy from the base commit's .keel/config.json (falls back to the working tree)."""
    text = kl.git(["show", f"{ctx.base}:.keel/config.json"], ctx.root)
    source = f"base {ctx.base[:8]}"
    if text is None:
        p = kl.project_config_path(ctx.root)
        text = p.read_text(encoding="utf-8") if p.exists() else "{}"
        source = "working tree (base chưa có .keel/config.json)"
    try:
        cfg = json.loads(text)
    except ValueError as exc:
        raise RuntimeError(f".keel/config.json ở {source} không phải JSON hợp lệ: {exc}")
    policy = kl.deep_merge(DEFAULT_POLICY, cfg.get("ci") or {})
    policy["_test_command"] = cfg.get("test_command")
    return policy, source


def changed(ctx: Context) -> list[str]:
    out = kl.git(["diff", "--name-only", f"{ctx.base}..HEAD"], ctx.root) or ""
    return [n for n in out.splitlines() if n]


def _match(path: str, patterns: list[str]) -> bool:
    name = path.rsplit("/", 1)[-1]
    for pat in patterns:
        if fnmatch.fnmatchcase(path, pat) or ("/" not in pat and fnmatch.fnmatchcase(name, pat)):
            return True
        if pat.endswith("/**") and path.startswith(pat[:-3] + "/"):
            return True
    return False


# ── checks ──────────────────────────────────────────────────────────────────

class Result:
    def __init__(self, name: str, status: str, summary: str, details: str = ""):
        self.name, self.status, self.summary, self.details = name, status, summary, details


def check_tests(ctx: Context, policy: dict) -> Result:
    if not policy["run_tests"]:
        return Result("tests", "skip", "run_tests=false (test do job CI khác lo)")
    cmd = policy["_test_command"]
    if not cmd:
        return Result("tests", "fail", "chưa có test_command trong .keel/config.json ở base")
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, shell=True, cwd=str(ctx.root), capture_output=True, text=True,
                              timeout=policy["test_timeout"])
    except subprocess.TimeoutExpired:
        return Result("tests", "fail", f"quá {policy['test_timeout']}s: {cmd}")
    out = (proc.stdout or "") + (proc.stderr or "")
    sys.stdout.write(out[-8000:])
    secs = round(time.time() - t0, 1)
    if proc.returncode != 0:
        return Result("tests", "fail", f"`{cmd}` exit {proc.returncode} ({secs}s)", out[-4000:])
    if policy["no_tests_is_failure"] and any(re.search(p, out) for p in NO_TESTS_PATTERNS):
        return Result("tests", "fail", f"`{cmd}` không chạy test nào", out[-2000:])
    return Result("tests", "pass", f"`{cmd}` pass ({secs}s)")


def check_forbidden(ctx: Context, policy: dict, files: list[str]) -> Result:
    bad = [f for f in files if _match(f, policy["forbid_paths"])
           and kl.git(["cat-file", "-e", f"HEAD:{f}"], ctx.root) is not None]
    if bad:
        return Result("forbidden", "fail", f"{len(bad)} file không được commit", "\n".join(bad))
    return Result("forbidden", "pass", "không có file cấm trong diff")


def check_secrets(ctx: Context, policy: dict) -> Result:
    if not policy.get("scan_secrets", True):
        return Result("secrets", "skip", "scan_secrets=false")
    import secret_scan as ss
    diff = kl.git(["diff", "-U0", "--no-color", "--no-ext-diff", ctx.base, "HEAD"], ctx.root, timeout=60) or ""
    hits = ss.scan_diff(diff)
    if hits:
        return Result("secrets", "fail", f"{len(hits)} secret trong các dòng thêm mới: {ss.describe(hits)}",
                      "Gỡ secret khỏi commit (viết lại lịch sử nhánh), xoay vòng key đã lộ, dùng biến CI/secret "
                      "store. Giá trị giả chắc chắn: thêm `keel:allow-secret` vào dòng đó.")
    return Result("secrets", "pass", "không thấy secret trong diff")


def check_policy(ctx: Context, policy: dict, files: list[str]) -> Result:
    if ctx.platform != "local" and not ctx.target:
        return Result("policy", "skip", "pipeline push (không phải MR/PR): thay đổi đã được duyệt lúc merge")
    touched = [f for f in files if _match(f, policy["protect_paths"])]
    if not touched:
        return Result("policy", "pass", "không đổi file policy/CI")
    label = policy.get("policy_change_label")
    if label and label in ctx.labels:
        return Result("policy", "pass", f"đổi policy/CI, có nhãn '{label}'", "\n".join(touched))
    return Result("policy", "fail",
                  f"MR đổi file policy/CI mà không có nhãn '{label}' (cần maintainer duyệt riêng)",
                  "\n".join(touched))


def _plans_for(ctx: Context, files: list[str]) -> list[Path]:
    base = kl.plans_dir(ctx.root)
    found = set()
    added = kl.git(["diff", "--name-only", "--diff-filter=A", f"{ctx.base}..HEAD", "--", ".keel/plans/"],
                   ctx.root) or ""
    for f in added.splitlines():
        if f.endswith("/plan.md"):
            found.add(ctx.root / f)
    if base.is_dir() and ctx.branch:
        for plan in base.glob("*/plan.md"):
            try:
                head = plan.read_text(encoding="utf-8").splitlines()[:15]
            except OSError:
                continue
            if any(ln.strip().lower() == f"branch: {ctx.branch}".lower() for ln in head):
                found.add(plan)
    return sorted(found)


def check_plan(ctx: Context, policy: dict, files: list[str]) -> Result:
    pats = policy.get("require_plan") or []
    if not ctx.branch or not any(fnmatch.fnmatchcase(ctx.branch, p) for p in pats):
        return Result("plan", "skip", f"nhánh '{ctx.branch}' không thuộc require_plan {pats}")
    plans = _plans_for(ctx, files)
    if not plans:
        return Result("plan", "fail", f"nhánh '{ctx.branch}' cần một plan Keel "
                                      f"(.keel/plans/*/plan.md có dòng 'Branch: {ctx.branch}')")
    if not policy["plan_must_be_done"]:
        return Result("plan", "pass", f"có plan: {', '.join(p.parent.name for p in plans)}")
    problems = []
    for plan in plans:
        text = plan.read_text(encoding="utf-8")
        status = kl.read_plan_status(plan)
        open_items = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("- [ ]")]
        if status != "done":
            problems.append(f"{plan.parent.name}: Status = {status} (cần done)")
        if open_items:
            problems.append(f"{plan.parent.name}: còn {len(open_items)} mục chưa tick: " +
                            "; ".join(open_items[:5]))
    if problems:
        return Result("plan", "fail", "plan chưa xong", "\n".join(problems))
    return Result("plan", "pass", f"plan xong: {', '.join(p.parent.name for p in plans)}")


def check_mutation(ctx: Context, policy: dict) -> Result:
    threshold = policy.get("min_mutation_score")
    if threshold is None:
        return Result("mutation", "skip", "min_mutation_score chưa đặt")
    import mutate as mu
    cfg_backup = kl.load_config  # mutate reads test_command from config; force the base policy's
    try:
        kl.load_config = lambda root: kl.deep_merge(cfg_backup(root), {"test_command": policy["_test_command"]})
        rep = mu.run(ctx.root, ctx.base, policy["max_mutants"], policy["mutation_timeout"], None)
    finally:
        kl.load_config = cfg_backup
    if rep["score"] is None:
        return Result("mutation", "pass", "không có mutant trên dòng thay đổi",
                      "\n".join(f"{s['file']}: {s['reason']}" for s in rep["skipped"]))
    survivors = "\n".join(f"{s['file']}:{s['line']} {s['mutation']}" for s in rep["survived"])
    summary = f"score {rep['score']:.2f} ({rep['killed']}/{rep['total']}), cần ≥ {threshold}"
    return Result("mutation", "pass" if rep["score"] >= threshold else "fail", summary, survivors)


# ── report ──────────────────────────────────────────────────────────────────

def junit(results: list[Result], path: Path, secs: float) -> None:
    failures = sum(r.status == "fail" for r in results)
    skipped = sum(r.status == "skip" for r in results)
    cases = []
    for r in results:
        body = ""
        if r.status == "fail":
            body = f'<failure message="{escape(r.summary, {chr(34): "&quot;"})}">{escape(r.details)}</failure>'
        elif r.status == "skip":
            body = f'<skipped message="{escape(r.summary, {chr(34): "&quot;"})}"/>'
        cases.append(f'  <testcase classname="keel.gate" name="{r.name}">{body}</testcase>')
    path.write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuite name="keel-gate" tests="{len(results)}" '
        f'failures="{failures}" skipped="{skipped}" time="{secs:.1f}">\n' + "\n".join(cases) +
        "\n</testsuite>\n", encoding="utf-8")


def check(root: Path, base_arg: str | None, junit_path: str | None, as_json: bool,
          only: list[str] | None) -> int:
    t0 = time.time()
    try:
        ctx = detect_context(root, base_arg)
        policy, source = load_policy(ctx)
        files = changed(ctx)
        results = []
        wanted = set(only or ["tests", "forbidden", "secrets", "policy", "plan", "mutation"])
        if "forbidden" in wanted:
            results.append(check_forbidden(ctx, policy, files))
        if "secrets" in wanted:
            results.append(check_secrets(ctx, policy))
        if "policy" in wanted:
            results.append(check_policy(ctx, policy, files))
        if "plan" in wanted:
            results.append(check_plan(ctx, policy, files))
        if "tests" in wanted:
            results.append(check_tests(ctx, policy))
        if "mutation" in wanted:
            results.append(check_mutation(ctx, policy))
    except Exception as exc:  # noqa: BLE001 - fail closed: an error must never let a change through
        msg = f"keel ci: lỗi nội bộ → CHẶN (fail-closed): {exc}"
        print(msg, file=sys.stderr)
        if junit_path:
            junit([Result("internal", "fail", msg)], Path(junit_path), time.time() - t0)
        return 2

    failed = [r for r in results if r.status == "fail"]
    if junit_path:
        junit(results, Path(junit_path), time.time() - t0)
    if as_json:
        print(json.dumps({"platform": ctx.platform, "branch": ctx.branch, "base": ctx.base,
                          "policy_source": source, "changed": len(files),
                          "results": [r.__dict__ for r in results], "passed": not failed},
                         ensure_ascii=False, indent=2))
    else:
        icon = {"pass": "✔", "fail": "✘", "skip": "–"}
        print(f"\n⚓ keel ci · {ctx.platform} · nhánh {ctx.branch} · base {ctx.base[:8]} · "
              f"{len(files)} file đổi · policy từ {source}")
        for r in results:
            print(f"  {icon[r.status]} {r.name:9} {r.summary}")
            if r.status == "fail" and r.details:
                for line in r.details.strip().splitlines()[-15:]:
                    print(f"      {line}")
        print("\nKẾT QUẢ: " + ("CHẶN — " + ", ".join(r.name for r in failed) if failed else "QUA"))
    kl.audit_write({"event": "ci_check", "cwd": str(root), "platform": ctx.platform,
                    "failed": [r.name for r in failed]})
    return 1 if failed else 0


# ── init ────────────────────────────────────────────────────────────────────

VENDOR_SKIP = {"bench.py"}


def _setup_lines(test_command: str | None) -> list[str]:
    cmd = test_command or ""
    if cmd.startswith("uv "):
        return ["pip install -q uv"]
    if cmd.startswith("poetry "):
        return ["pip install -q poetry", "poetry install -q"]
    if "pytest" in cmd and cmd.startswith(("python", "pytest")):
        return ["pip install -q -r requirements.txt || true", "pip install -q pytest"]
    return []


def gitlab_yaml(setup: list[str]) -> str:
    before = "".join(f"    - {s}\n" for s in setup) or "    - python3 --version\n"
    return f"""# Keel CI gate — generated by `keel ci init`. Include it from .gitlab-ci.yml:
#
#   include:
#     - local: .keel/ci/keel.gitlab-ci.yml
#
# To make it a HARD block (one-time, project maintainer):
#   Settings → Merge requests → Merge checks → "Pipelines must succeed"
#   Settings → Repository → Protected branches → main/develop: Allowed to push = No one
#   (optional) CODEOWNERS / approval rule on .gitlab-ci.yml and .keel/** so policy changes need review
#
# KEEL_CI_IMAGE must have git and what your tests need (python, uv, system libs…).
keel-gate:
  stage: test
  image: $KEEL_CI_IMAGE
  variables:
    KEEL_CI_IMAGE: "python:3.12"
    GIT_DEPTH: "0"
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH && $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  before_script:
{before}  script:
    - python3 .keel/ci/keel/keel.py ci check --junit keel-gate.xml
  artifacts:
    when: always
    reports:
      junit: keel-gate.xml
"""


def github_yaml(setup: list[str], keel_path: str = ".keel/ci/keel/keel.py") -> str:
    steps = "".join(f"      - run: {s}\n" for s in setup)
    return f"""# Keel CI gate — generated by `keel ci init`.
# HARD block: Settings → Branches → branch protection (or a ruleset) on main →
#   "Require status checks to pass" → select "keel-gate".
name: keel-gate
on:
  pull_request:
    # labeled: the keel-policy-change label is read from the event, so adding it must start a run
    types: [opened, synchronize, reopened, labeled, unlabeled]
  push:
    branches: [main, master]
jobs:
  keel-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
{steps}      - run: python3 {keel_path} ci check --junit keel-gate.xml
"""


def init(root: Path, platform: str | None, force: bool) -> int:
    scripts = Path(__file__).resolve().parent
    cfg = kl.load_config(root)
    remote = kl.git(["remote", "get-url", "origin"], root) or ""
    if not platform:
        platform = "github" if "github.com" in remote else "gitlab"
    vendor = root / kl.KEEL_DIR / "ci" / "keel"
    if vendor.exists() and not force:
        print(f"{vendor} đã có — chạy lại với --force để cập nhật bản Keel trong repo")
    else:
        if vendor.exists():
            shutil.rmtree(vendor)
        vendor.mkdir(parents=True)
        for f in sorted(scripts.glob("*.py")):
            if f.name not in VENDOR_SKIP:
                shutil.copy2(f, vendor / f.name)
        version = json.loads((scripts.parent / ".claude-plugin" / "plugin.json").read_text())["version"]
        (vendor / "VERSION").write_text(version + "\n", encoding="utf-8")
        print(f"✔ đóng gói Keel {version} vào {vendor.relative_to(root)} ({len(list(vendor.glob('*.py')))} file)")
    setup = _setup_lines(cfg.get("test_command"))
    written = []
    if platform == "gitlab":
        path = root / kl.KEEL_DIR / "ci" / "keel.gitlab-ci.yml"
        path.write_text(gitlab_yaml(setup), encoding="utf-8")
        written.append(path)
    else:
        path = root / ".github" / "workflows" / "keel.yml"
        if path.exists() and not force:
            print(f"{path} đã có — dùng --force để ghi lại")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(github_yaml(setup), encoding="utf-8")
            written.append(path)
    if not cfg.get("test_command"):
        print("! chưa có test_command trong .keel/config.json — chạy `keel init` trước, gate sẽ CHẶN nếu thiếu")
    if "ci" not in (json.loads(kl.project_config_path(root).read_text()) if kl.project_config_path(root).exists() else {}):
        kl.write_config_value(kl.project_config_path(root), "ci", {
            "require_plan": [], "min_mutation_score": None,
            "policy_change_label": DEFAULT_POLICY["policy_change_label"]})
        print("✔ thêm khối \"ci\" vào .keel/config.json (policy mặc định; xem `keel ci check --help`)")
    for p in written:
        print(f"✔ ghi {p.relative_to(root)}")
    print()
    if platform == "gitlab":
        print("Bước tiếp theo (GitLab):")
        print("  1. Thêm vào .gitlab-ci.yml:   include:\n                                   - local: .keel/ci/keel.gitlab-ci.yml")
        print("  2. Đặt KEEL_CI_IMAGE (biến CI/CD) thành image có git + môi trường test của repo")
        print("  3. Settings → Merge requests → 'Pipelines must succeed'; Protected branches: không ai push thẳng")
    else:
        print("Bước tiếp theo (GitHub): Settings → Branches/Rulesets → main → 'Require status checks' → keel-gate")
    print("  Thử trước trên máy:  keel ci check --base origin/<nhánh đích>")
    return 0
