"""Shared helpers for Keel hooks and the keel CLI.

Standard library only, so the plugin runs on any Python >= 3.9 without pip.
"""
from __future__ import annotations

# Hooks start a fresh interpreter on every tool call, so imports are the main cost:
# keep this module light (no subprocess/typing/fnmatch at import time).
import json
import os
import re
import time
from pathlib import Path

DEFAULT_CONFIG: "dict" = {
    # Master switch: false turns every Keel hook into a no-op (skills still work).
    "enabled": True,
    # Safety guard: refuses dangerous Bash commands and warns on risky ones.
    "guard": {"enabled": True},
    # The short status block injected at session start.
    "session_context": True,
    # "warn": a missing process step prints a warning and lets the action run.
    # "block": the same check refuses the action. Dangerous commands are always refused.
    "gate_mode": "warn",
    "protected_branches": ["main", "master", "develop", "production", "release/*"],
    # Per-branch gate mode, first matching pattern wins (overrides gate_mode).
    # Exploration branches are free: no process gates (the guard still applies).
    "branch_modes": {"spike/*": "off", "explore/*": "off", "experiment/*": "off"},
    "audit": {"enabled": True, "log_commands": False},
    "language": "vi",
    "test_command": None,
    # Stop hook: when Claude ends a turn after editing code it has not tested since,
    # remind it once (it then runs the tests or says why not). Off on exploration branches.
    "verify_on_stop": True,
}

KEEL_DIR = ".keel"


def deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _read_json(path: Path) -> Optional[dict]:
    try:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def user_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "keel" / "config.json"


def state_dir() -> Path:
    override = os.environ.get("KEEL_STATE_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "keel"


def git(args: list[str], cwd: Path | str, timeout: float = 5.0) -> str | None:
    import subprocess
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _find_dot_git(start: Path) -> Path | None:
    """Walk up from start to the first folder holding .git (dir or worktree file)."""
    for d in (start, *start.parents):
        if (d / ".git").exists():
            return d
    return None


def repo_root(cwd: Path | str) -> Path | None:
    """Top of the work tree. Read from the filesystem (no git process); falls back to
    git when GIT_DIR / GIT_WORK_TREE redirect the repository."""
    if os.environ.get("GIT_DIR") or os.environ.get("GIT_WORK_TREE"):
        out = git(["rev-parse", "--show-toplevel"], cwd)
        return Path(out) if out else None
    try:
        return _find_dot_git(Path(cwd).resolve())
    except OSError:
        return None


def _git_dir(root: Path) -> Path | None:
    dot = root / ".git"
    if dot.is_dir():
        return dot
    try:  # worktree or submodule: ".git" is a file "gitdir: <path>"
        text = dot.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if text.startswith("gitdir:"):
        p = Path(text[len("gitdir:"):].strip())
        return p if p.is_absolute() else (root / p).resolve()
    return None


def head_sha_fast(root: Path) -> str | None:
    """HEAD commit read from .git files (no git process): loose ref, then packed-refs."""
    gdir = _git_dir(root)
    if not gdir:
        return None
    try:
        head = (gdir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not head.startswith("ref: "):
        return head or None
    ref = head[5:]
    common = gdir
    try:  # worktrees keep refs in the main repository's git dir
        c = (gdir / "commondir").read_text(encoding="utf-8").strip()
        common = (gdir / c).resolve()
    except OSError:
        pass
    for base in (gdir, common):
        try:
            return (base / ref).read_text(encoding="utf-8").strip()
        except OSError:
            continue
    try:
        for line in (common / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split(" ", 1)[0]
    except OSError:
        pass
    return None


def plan_progress(root: Path) -> tuple[str, int, int] | None:
    """(plan dir, tasks done, tasks total) of the open plan, in-progress first."""
    plans = active_plans(root)
    if not plans:
        return None
    plans.sort(key=lambda p: (p[1] != "in-progress", p[0]))
    name = plans[0][0]
    try:
        text = (plans_dir(root) / name / "plan.md").read_text(encoding="utf-8")
    except OSError:
        return None
    done = sum(1 for ln in text.splitlines() if ln.strip().lower().startswith("- [x]"))
    todo = sum(1 for ln in text.splitlines() if ln.strip().startswith("- [ ]"))
    return name, done, done + todo


def next_task(root: Path) -> tuple[str, int, int, str | None] | None:
    """(plan dir, done, total, title of the first task with an unticked box) of the open plan."""
    prog = plan_progress(root)
    if not prog:
        return None
    name, done, total = prog
    title, heading = None, None
    try:
        text = (plans_dir(root) / name / "plan.md").read_text(encoding="utf-8")
    except OSError:
        return name, done, total, None
    section = None
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("## "):
            section = s[3:].strip().lower()
        elif s.startswith("### "):
            heading = s[4:].strip()
        elif s.startswith("- [ ]") and section == "tasks":
            title = heading or s[5:].strip()
            break
    return name, done, total, title


def current_branch(cwd: Path | str) -> str | None:
    root = repo_root(cwd)
    gdir = _git_dir(root) if root else None
    if gdir:
        try:
            head = (gdir / "HEAD").read_text(encoding="utf-8").strip()
        except OSError:
            head = ""
        if head.startswith("ref: refs/heads/"):
            return head[len("ref: refs/heads/"):]
        if head:
            return None  # detached HEAD
    out = git(["symbolic-ref", "--quiet", "--short", "HEAD"], cwd)
    return out or None


def head_sha(cwd: Path | str) -> Optional[str]:
    return git(["rev-parse", "HEAD"], cwd)


def tree_dirty(cwd: Path | str) -> Optional[bool]:
    """True when tracked files differ from HEAD. Untracked files and .keel/ are ignored."""
    out = git(["status", "--porcelain", "--untracked-files=no"], cwd)
    if out is None:
        return None
    lines = [ln for ln in out.splitlines() if ln and not ln[3:].startswith(KEEL_DIR + "/")]
    return bool(lines)


def load_config(project_root: Optional[Path]) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    user_cfg = _read_json(user_config_path())
    if user_cfg:
        cfg = deep_merge(cfg, user_cfg)
    if project_root:
        proj_cfg = _read_json(project_root / KEEL_DIR / "config.json")
        if proj_cfg:
            cfg = deep_merge(cfg, proj_cfg)
    env_mode = os.environ.get("KEEL_GATE_MODE")
    if env_mode in ("warn", "block", "off"):
        cfg["gate_mode"] = env_mode
        cfg["_gate_from_env"] = True
    return cfg


GATE_MODES = ("warn", "block", "off")


def gate_mode_for(cfg: dict, branch: str | None) -> tuple[str, str]:
    """Effective gate mode for a branch and where it came from.

    Precedence: KEEL_GATE_MODE env > first matching branch_modes pattern > gate_mode.
    """
    if cfg.get("_gate_from_env"):
        return cfg["gate_mode"], "env KEEL_GATE_MODE"
    if branch:
        from fnmatch import fnmatchcase
        for pattern, mode in (cfg.get("branch_modes") or {}).items():
            if mode in GATE_MODES and fnmatchcase(branch, pattern):
                return mode, f"branch_modes['{pattern}']"
    mode = cfg.get("gate_mode", "warn")
    return (mode if mode in GATE_MODES else "warn"), "gate_mode"


def project_config_path(project_root: Path) -> Path:
    return project_root / KEEL_DIR / "config.json"


def write_config_value(path: Path, dotted_key: str, value: Any) -> dict:
    """Set one key (e.g. "audit.enabled") in a JSON config file, creating it if needed."""
    data = _read_json(path) or {}
    node = data
    parts = dotted_key.split(".")
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def is_protected(branch: Optional[str], patterns: list[str]) -> bool:
    if not branch:
        return False
    from fnmatch import fnmatchcase
    return any(fnmatchcase(branch, pat) for pat in patterns)


KEEL_GITIGNORE = (
    "# Written by Keel. Plans, briefs and research are meant to be committed;\n"
    "# evidence and handoff notes are per-machine.\n"
    "evidence/\nhandoff/\ncache/\nproofs/\n"
)


def ensure_keel_dir(root: Path) -> Path:
    d = root / KEEL_DIR
    d.mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text(KEEL_GITIGNORE, encoding="utf-8")
    else:  # older Keel versions wrote fewer entries
        text = gi.read_text(encoding="utf-8")
        missing = [e for e in ("evidence/", "handoff/", "cache/", "proofs/") if e not in text.split()]
        if missing:
            gi.write_text(text.rstrip("\n") + "\n" + "\n".join(missing) + "\n", encoding="utf-8")
    return d


# ── evidence ────────────────────────────────────────────────────────────────

def evidence_dir(root: Path) -> Path:
    return root / KEEL_DIR / "evidence"


def latest_evidence(root: Path) -> Optional[dict]:
    return _read_json(evidence_dir(root) / "latest.json")


def _same_command(a: Optional[str], b: Optional[str]) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def evidence_problem(rec: dict, cfg: Optional[dict]) -> Optional[str]:
    """Why a passing record still does not count, or None.

    It must come from the configured test command (a narrower or different command,
    e.g. `true`, proves nothing) and must have run at least one test.
    """
    configured = (cfg or {}).get("test_command")
    if configured and not _same_command(rec.get("command"), configured):
        return (f"evidence ran `{rec.get('command')}`, not the configured test_command "
                f"`{configured}` (run: keel evidence record)")
    if rec.get("tests") == 0:
        return "no tests ran in the recorded run"
    return None


def evidence_for_sha(root: Path, sha: str) -> Optional[dict]:
    """The most recent passing, clean evidence record for a commit, or None."""
    records = []
    log = evidence_dir(root) / "log.jsonl"
    try:
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    latest = latest_evidence(root)
    if latest:
        records.append(latest)
    cfg = load_config(root)
    for rec in reversed(records):
        if rec.get("head") == sha and rec.get("exit_code") == 0 and not rec.get("dirty") \
                and evidence_problem(rec, cfg) is None:
            return rec
    return None


def evidence_verdict(root: Path) -> tuple[bool, str]:
    """Return (ok, message) for whether recorded evidence covers the current HEAD."""
    ev = latest_evidence(root)
    if not ev:
        return False, "no test evidence recorded (run /keel:test)"
    if ev.get("exit_code") != 0:
        return False, f"last recorded test run failed (exit {ev.get('exit_code')}, {ev.get('recorded_at')})"
    sha = head_sha(root)
    if sha and ev.get("head") != sha:
        return False, (
            f"evidence is for commit {str(ev.get('head'))[:8]}, HEAD is {sha[:8]} "
            "(re-run /keel:test after the last commit)"
        )
    if ev.get("dirty"):
        return False, "evidence was recorded with uncommitted changes"
    problem = evidence_problem(ev, load_config(root))
    if problem:
        return False, problem
    return True, f"tests passed on {sha[:8] if sha else 'HEAD'} ({ev.get('command')})"


# ── plans ───────────────────────────────────────────────────────────────────

def plans_dir(root: Path) -> Path:
    return root / KEEL_DIR / "plans"


def read_plan_status(plan_md: Path) -> str:
    try:
        for line in plan_md.read_text(encoding="utf-8").splitlines()[:30]:
            if line.lower().startswith("status:"):
                return line.split(":", 1)[1].strip().lower()
    except OSError:
        pass
    return "unknown"


def notice(kind: str, items: list, fix: str | None = None, mark: str = "!") -> str:
    """One shape for every Keel message: `⚓ KEEL ▸ KIND`, one line per item, then `→ fix`."""
    lines = [f"⚓ KEEL ▸ {kind}"] + [f"  {mark} {it}" for it in items]
    if fix:
        lines.append(f"  → {fix}")
    return "\n".join(lines)


def learnings_count(root: Path) -> int:
    """Entries ("- " lines) in .keel/learnings.md, the repo's distilled lessons; 0 if absent."""
    try:
        text = (root / KEEL_DIR / "learnings.md").read_text(encoding="utf-8")
    except OSError:
        return 0
    return sum(1 for ln in text.splitlines() if ln.lstrip().startswith(("- ", "* ")))



_TICK = re.compile(r"`([^`]+)`")
_FILE_EXT = re.compile(r"\.(py|md|json|jsonl|ya?ml|toml|txt|sh|ts|js|html|cfg|ini)$")
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def keel_commands(script_dir: Path | None = None) -> set:
    """`keel <sub>` names, read from keel.py's source (no import: keel.py pulls in the CLI)."""
    src = ((script_dir or Path(__file__).resolve().parent) / "keel.py").read_text(encoding="utf-8")
    return set(re.findall(r"sub\.add_parser\(\s*\"([\w-]+)\"", src)) | {"ccs", "launch"}


def _looks_like_path(word: str) -> bool:
    if any(c in word for c in "<>*${}[]()|=,;\"'") or word.startswith(("-", "http")):
        return False
    return "/" in word or bool(_FILE_EXT.search(word))


def _exists(root: Path, word: str, names: list) -> bool:
    word = re.sub(r":\d+$", "", word).rstrip("/")
    if (root / word).exists() or (Path(word).is_absolute() and Path(word).exists()):
        return True
    if not names:  # every file and folder, relative to root: the path may be relative to a subfolder
        for f in _walk(root):
            rel = f.relative_to(root).as_posix()
            names.extend(["/" + rel] + ["/" + rel.rsplit("/", k)[0] for k in range(1, rel.count("/") + 1)])
    return any(n.endswith("/" + word) for n in names)


def _walk(root: Path):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in _SKIP_DIRS]
        for f in files:
            yield Path(d) / f


def stale_learnings(root: Path, commands: set) -> list:
    """(line number, line, reason) for each learnings line naming a path or `keel <sub>` that is gone.

    Notes that point at things that no longer exist send the next session the wrong way; this
    is the cheap, mechanical half of reconciling memory with the repo. Only backticked text is read.
    """
    try:
        text = (root / KEEL_DIR / "learnings.md").read_text(encoding="utf-8")
    except OSError:
        return []
    out, names = [], []
    for n, line in enumerate(text.splitlines(), 1):
        gone = []
        for span in _TICK.findall(line):
            words = span.split()
            if len(words) >= 2 and words[0] == "keel" and re.fullmatch(r"[a-z][\w-]*", words[1]) \
                    and words[1] not in commands:
                gone.append(f"`keel {words[1]}` không còn")
            gone += [f"`{w}` không còn" for w in words if _looks_like_path(w) and not _exists(root, w, names)]
        if gone:
            out.append((n, line.strip(), "; ".join(gone)))
    return out

LOCKED_PLAN_STATUSES = ("approved", "in-progress")


def plan_text_status(text: str) -> str:
    for line in text.splitlines()[:30]:
        if line.lower().startswith("status:"):
            return line.split(":", 1)[1].strip().lower()
    return "unknown"


def done_items(text: str) -> list[str]:
    """The "## Done when" checklist items, whitespace-normalised, checkbox state ignored."""
    items, inside = [], False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            inside = s[3:].strip().lower().startswith("done")
        elif inside and s[:5].lower() in ("- [ ]", "- [x]", "* [ ]", "* [x]"):
            item = " ".join(s[5:].split())
            if item:
                items.append(item)
    return items


def apply_edit(text: str, tool_input: dict) -> str | None:
    """The file text after an Edit / MultiEdit / Write, or None when it cannot be predicted."""
    if "content" in tool_input:
        return str(tool_input["content"])
    edits = tool_input.get("edits")
    if edits is None:
        edits = [tool_input]
    for e in edits:
        old, new = e.get("old_string"), e.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old or old not in text:
            return None  # the tool itself will reject this edit
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def dropped_done_items(old_text: str, tool_input: dict) -> list[str]:
    """Done items of an approved / in-progress plan that the edit removes or rewords."""
    if plan_text_status(old_text) not in LOCKED_PLAN_STATUSES:
        return []
    new_text = apply_edit(old_text, tool_input)
    if new_text is None:
        return []
    kept = set(done_items(new_text))
    return [i for i in done_items(old_text) if i not in kept]


def active_plans(root: Path) -> list[tuple[str, str]]:
    out = []
    base = plans_dir(root)
    if not base.is_dir():
        return out
    for plan in sorted(base.glob("*/plan.md")):
        status = read_plan_status(plan)
        if status not in ("done", "abandoned"):
            out.append((plan.parent.name, status))
    return out


# ── hook health ─────────────────────────────────────────────────────────────

def hook_errors_path() -> Path:
    return state_dir() / "hook-errors.jsonl"


def record_hook_error(hook: str, exc: BaseException) -> None:
    """A hook failed open: remember it so the failure is not silent. Never raises."""
    try:
        p = hook_errors_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), "hook": hook,
                                 "error": f"{type(exc).__name__}: {exc}"[:200]},
                                ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def recent_hook_errors(hours: float = 24) -> list:
    """Hook failures in the last `hours`, oldest first."""
    cutoff = time.time() - hours * 3600
    out = []
    try:
        lines = hook_errors_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines[-500:]:
        try:
            rec = json.loads(ln)
        except ValueError:
            continue
        if rec.get("t", 0) >= cutoff:
            out.append(rec)
    return out


# ── audit log ───────────────────────────────────────────────────────────────

def audit_write(record: dict, cfg: Optional[dict] = None) -> None:
    """Append one JSON line to today's audit file. Never raises."""
    try:
        if cfg is not None and (not cfg.get("enabled", True)
                                or not cfg.get("audit", {}).get("enabled", True)):
            return
        d = state_dir() / "audit"
        d.mkdir(parents=True, exist_ok=True)
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **record}
        with (d / f"{time.strftime('%Y-%m-%d')}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 - telemetry must never break a session
        pass
