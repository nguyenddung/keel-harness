#!/usr/bin/env python3
"""Keel hook entry point: `keel_hook.py <pre-bash|audit|session-start>`.

Reads the hook payload (JSON) on stdin. Every handler fails open: an internal
error prints one line to stderr and lets Claude carry on, so a Keel bug can never
lock a session. Dangerous commands are refused through a deny decision, not a crash.
"""
from __future__ import annotations

import os
import sys

# Speed matters: Claude Code starts this script for every tool call. Only `sys` and
# `os` (already loaded by the interpreter) are imported up front; json, pathlib,
# the rules and the library load lazily, after the import-free fast path in main().
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

json = gr = kl = Path = None  # filled by _load()


def _load() -> None:
    global json, gr, kl, Path
    import json as _json
    from pathlib import Path as _Path
    import guard_rules as _gr
    import keel_lib as _kl
    json, gr, kl, Path = _json, _gr, _kl, _Path


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


def _summary_for_audit(payload: dict, cfg: dict) -> dict:
    tool = payload.get("tool_name")
    inp = payload.get("tool_input") or {}
    detail = None
    if tool == "Skill":
        detail = inp.get("skill") or inp.get("command")
    elif tool in ("Agent", "Task"):
        detail = inp.get("subagent_type") or "general-purpose"
    elif tool in ("Edit", "Write", "MultiEdit", "Read", "NotebookEdit"):
        detail = inp.get("file_path") or inp.get("notebook_path")
    elif tool == "Bash":
        cmd = str(inp.get("command", ""))
        if cfg.get("audit", {}).get("log_commands"):
            detail = cmd[:300]
        else:  # program + subcommand only, never arguments (they can hold secrets)
            words = gr.strip_prefixes(cmd.split())
            detail = " ".join(words[:2]) if words else ""
    elif tool and tool.startswith("mcp__"):
        detail = tool.split("__")[1] if "__" in tool else None
    return {"tool": tool, "detail": detail}


def pre_bash(payload: dict) -> int:
    command = str((payload.get("tool_input") or {}).get("command", ""))
    cwd = payload.get("cwd") or "."
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    branch = kl.current_branch(cwd) if root else None
    patterns = cfg.get("protected_branches") or []
    ctx = gr.Context(branch=branch, is_protected=lambda b: kl.is_protected(b, patterns))

    findings = gr.analyze(command, ctx)
    mode, mode_src = kl.gate_mode_for(cfg, branch)
    # Claude may never switch Keel's oversight off by itself: that rule holds even
    # when the master switch or the guard is off.
    self_protect = [f for f in findings if f.rule == gr.SELF_DISABLE_RULE]
    if not cfg.get("enabled", True):
        findings = self_protect
    elif not cfg.get("guard", {}).get("enabled", True):
        findings = [f for f in findings if f.level == gr.GATE or f in self_protect]

    if root and cfg.get("enabled", True) and mode != "off" \
            and gr.is_ship_command(findings, command):
        ok, msg = kl.evidence_verdict(root)
        if not ok:
            findings.append(gr.Finding(gr.GATE, "ship-without-evidence", f"Keel ship gate: {msg}."))
    findings = [f for f in findings if f.message]  # drop internal markers
    deny = [f for f in findings if f.level == gr.DENY or (f.level == gr.GATE and mode == "block")]
    soft = [f for f in findings if f not in deny and not (f.level == gr.GATE and mode == "off")]

    for f in findings:
        kl.audit_write({"event": "gate", "session": payload.get("session_id"), "cwd": cwd,
                        "rule": f.rule, "level": f.level,
                        "verdict": "deny" if f in deny else ("warn" if f in soft else "off")}, cfg)

    if deny:
        reason = "\n".join(f"- {f.message}" for f in deny + soft)
        _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "deny",
                                      "permissionDecisionReason": f"[keel]\n{reason}"}})
        return 0
    if soft:
        text = "[keel] " + " | ".join(f.message for f in soft)
        if any(f.level == gr.GATE for f in soft):
            text += f" (gate {mode} theo {mode_src}: vẫn cho chạy)"
        _emit({"systemMessage": text,
               "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}})
    return 0


def pre_edit(payload: dict) -> int:
    """Ask the user before Claude edits a Keel config file (it could switch oversight off)."""
    inp = payload.get("tool_input") or {}
    raw = inp.get("file_path") or ""
    if not raw:
        return 0
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(payload.get("cwd") or ".") / path
    path = path.resolve()
    user_cfg = kl.user_config_path().expanduser().resolve()
    if path == user_cfg or (path.name == "config.json" and path.parent.name == kl.KEEL_DIR):
        kl.audit_write({"event": "gate", "session": payload.get("session_id"),
                        "cwd": payload.get("cwd"), "rule": "keel-config-edit",
                        "level": "ask", "verdict": "ask"})
        _emit({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask",
            "permissionDecisionReason": "[keel] Claude muốn sửa file cấu hình Keel "
                                        f"({path}). Bạn duyệt thì mới sửa."}})
    return 0


def audit(payload: dict) -> int:
    cwd = payload.get("cwd") or "."
    cfg = kl.load_config(kl.repo_root(cwd))
    event = payload.get("hook_event_name") or "unknown"
    rec = {"event": event, "session": payload.get("session_id"), "cwd": cwd}
    if event in ("PostToolUse", "PostToolUseFailure"):
        rec.update(_summary_for_audit(payload, cfg))
        rec["ok"] = event == "PostToolUse"
    elif event == "UserPromptSubmit":
        rec["prompt_chars"] = len(str(payload.get("prompt", "")))  # length only, never text
    elif event in ("SubagentStop", "SubagentStart"):
        rec["agent"] = payload.get("agent_type") or payload.get("subagent_type")
    elif event in ("SessionStart", "SessionEnd"):
        rec["source"] = payload.get("source") or payload.get("reason")
    kl.audit_write(rec, cfg)
    return 0


LAUNCHER_MARK = "# keel-launcher"


def _refresh_launcher() -> None:
    """After a plugin update the cache path changes; repoint ~/.local/bin/keel if Keel wrote it."""
    try:
        launcher = Path.home() / ".local" / "bin" / "keel"
        script = str(Path(__file__).resolve().parent.parent / "scripts" / "keel.py")
        if launcher.is_file():
            text = launcher.read_text(errors="ignore")
            if LAUNCHER_MARK in text and script not in text:
                launcher.write_text(f'#!/bin/sh\n{LAUNCHER_MARK}\nexec python3 "{script}" "$@"\n',
                                    encoding="utf-8")
    except OSError:
        pass


def session_start(payload: dict) -> int:
    cwd = payload.get("cwd") or "."
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    kl.audit_write({"event": "SessionStart", "session": payload.get("session_id"),
                    "cwd": cwd, "source": payload.get("source")}, cfg)
    _refresh_launcher()
    if not cfg.get("enabled", True) or not cfg.get("session_context", True):
        return 0
    lines = [
        "Keel harness is active. One entry point: /keel:go <request> picks the path "
        "(fix · debug · plan → cook → test → review → ship). Skills are guidance: skip a step "
        "when it adds nothing, and say why in one line.",
        "Before claiming anything works, run it and show the output (keel:verify).",
    ]
    if cfg.get("language") == "vi":
        lines.append("Reply to the user in Vietnamese unless they write in another language.")
    if root:
        branch = kl.current_branch(root)
        mode, src = kl.gate_mode_for(cfg, branch)
        ok, msg = kl.evidence_verdict(root)
        lines.append(f"Repo: {root.name} · branch: {branch or '(detached)'} · "
                     f"protected: {'yes' if kl.is_protected(branch, cfg['protected_branches']) else 'no'} · "
                     f"gate_mode: {mode} ({src})")
        if mode == "off" and src.startswith("branch_modes"):
            lines.append("Exploration branch: no process gates, plan/TDD optional — prototype freely, "
                         "keep notes in the plan Log; the safety guard still applies. "
                         "Move kept work to a feat/* branch with tests before shipping.")
        lines.append(f"Evidence: {'OK - ' if ok else ''}{msg}")
        plans = kl.active_plans(root)
        if plans:
            lines.append("Open plans: " + ", ".join(f"{n} [{s}]" for n, s in plans[:5]))
        if not kl.project_config_path(root).exists():
            lines.append("This repo is not set up for Keel yet (no .keel/config.json): when it fits, "
                         "suggest `keel init` (detects the test command, protected branches, "
                         "installs the pre-push hook).")
    _emit({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                  "additionalContext": "\n".join(lines)}})
    return 0


HANDLERS = {"pre-bash": pre_bash, "pre-edit": pre_edit, "audit": audit,
            "session-start": session_start}


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else ""
    handler = HANDLERS.get(name)
    if handler is None:
        sys.stderr.write(f"keel: unknown hook '{name}'\n")
        return 0
    try:
        raw = sys.stdin.read()
        # Fast path: answer without importing anything when no rule can fire.
        if name == "pre-bash":
            from fastpath import might_match
            if not might_match(raw):
                return 0
        elif name == "pre-edit" and "config.json" not in raw:
            return 0
        _load()
        payload = json.loads(raw) if raw.strip() else {}
        return handler(payload)
    except Exception as exc:  # noqa: BLE001 - fail open, never lock the session
        sys.stderr.write(f"keel: hook '{name}' error (ignored): {exc}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
