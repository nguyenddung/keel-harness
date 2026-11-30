"""Shared helpers for Keel hooks and the keel CLI.

Standard library only, so the plugin runs on any Python >= 3.9 without pip.
"""
from __future__ import annotations

import fnmatch
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

DEFAULT_CONFIG: dict[str, Any] = {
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
    "audit": {"enabled": True, "log_commands": False},
    "language": "vi",
    "test_command": None,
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


def git(args: list[str], cwd: Path | str, timeout: float = 5.0) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def repo_root(cwd: Path | str) -> Optional[Path]:
    out = git(["rev-parse", "--show-toplevel"], cwd)
    return Path(out) if out else None


def current_branch(cwd: Path | str) -> Optional[str]:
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
    return cfg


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
    return any(fnmatch.fnmatchcase(branch, pat) for pat in patterns)


KEEL_GITIGNORE = (
    "# Written by Keel. Plans, briefs and research are meant to be committed;\n"
    "# evidence and handoff notes are per-machine.\n"
    "evidence/\nhandoff/\n"
)


def ensure_keel_dir(root: Path) -> Path:
    d = root / KEEL_DIR
    d.mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text(KEEL_GITIGNORE, encoding="utf-8")
    return d


# ── evidence ────────────────────────────────────────────────────────────────

def evidence_dir(root: Path) -> Path:
    return root / KEEL_DIR / "evidence"


def latest_evidence(root: Path) -> Optional[dict]:
    return _read_json(evidence_dir(root) / "latest.json")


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
    for rec in reversed(records):
        if rec.get("head") == sha and rec.get("exit_code") == 0 and not rec.get("dirty"):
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
