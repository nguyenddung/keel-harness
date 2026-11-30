#!/usr/bin/env python3
"""Keel status line for Claude Code.

Claude Code runs this after each update and passes session JSON on stdin
(model.display_name, workspace.current_dir, context_window.used_percentage,
cost.total_cost_usd, …). It prints one line:

  ⚓ keel │ acc-agent-be ⎇ feat/x │ ✓ test 1a2b3c4d │ gate warn │ plan 2/5 │ Opus 5.5 · ctx 34% │ $0.12

Reads only files (no git process) so it stays fast. Which items appear, their
order and colours come from ~/.config/keel/cli.json → "statusline".
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import keel_lib as kl  # noqa: E402

DEFAULT_ITEMS = ["brand", "repo", "evidence", "gate", "plan", "model", "context", "cost"]
COLORS = {"reset": "\033[0m", "dim": "\033[2m", "bold": "\033[1m", "red": "\033[31m",
          "green": "\033[32m", "yellow": "\033[33m", "blue": "\033[34m", "magenta": "\033[35m",
          "cyan": "\033[36m"}


def _cli_config() -> dict:
    try:
        with open(kl.user_config_path().parent / "cli.json", encoding="utf-8") as fh:
            data = json.load(fh)
        return data.get("statusline") or {} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def render(payload: dict, conf: dict | None = None) -> str:
    conf = conf if conf is not None else _cli_config()
    use_color = conf.get("color", True) and not os.environ.get("NO_COLOR")
    c = (lambda name, s: f"{COLORS[name]}{s}{COLORS['reset']}") if use_color else (lambda name, s: s)
    sep = c("dim", " │ ")
    cwd = (payload.get("workspace") or {}).get("current_dir") or payload.get("cwd") or os.getcwd()
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    parts: list[str] = []
    for item in conf.get("items") or DEFAULT_ITEMS:
        if item == "brand":
            on = cfg.get("enabled", True)
            parts.append(c("cyan", c("bold", conf.get("brand", "⚓ keel"))) + ("" if on else c("red", " (tắt)")))
        elif item == "repo" and root:
            branch = kl.current_branch(root) or "detached"
            protected = kl.is_protected(branch, cfg.get("protected_branches") or [])
            b = c("yellow", branch) if protected else c("blue", branch)
            parts.append(f"{root.name} ⎇ {b}")
        elif item == "evidence" and root:
            ev = kl.latest_evidence(root)
            head = kl.head_sha_fast(root)
            if ev and head and ev.get("head") == head and ev.get("exit_code") == 0 and not ev.get("dirty"):
                parts.append(c("green", f"✓ test {head[:8]}"))
            elif ev and ev.get("exit_code") not in (0, None) and ev.get("head") == head:
                parts.append(c("red", "✗ test fail"))
            else:
                parts.append(c("red", "✗ chưa test"))
        elif item == "gate" and root:
            mode, src = kl.gate_mode_for(cfg, kl.current_branch(root))
            color = {"warn": "yellow", "block": "magenta", "off": "dim"}.get(mode, "dim")
            label = "khám phá" if mode == "off" and src.startswith("branch_modes") else mode
            parts.append(c(color, f"gate {label}"))
        elif item == "plan" and root:
            prog = kl.plan_progress(root)
            if prog and prog[2]:
                parts.append(f"plan {prog[1]}/{prog[2]}")
        elif item == "model":
            name = (payload.get("model") or {}).get("display_name")
            if name:
                parts.append(c("bold", name))
        elif item == "context":
            pct = (payload.get("context_window") or {}).get("used_percentage")
            if isinstance(pct, (int, float)):
                color = "green" if pct < 50 else "yellow" if pct < 80 else "red"
                parts.append(c(color, f"ctx {pct:.0f}%"))
        elif item == "cost":
            usd = (payload.get("cost") or {}).get("total_cost_usd")
            if isinstance(usd, (int, float)) and usd > 0:
                parts.append(c("dim", f"${usd:.2f}"))
        elif item == "effort":
            lvl = (payload.get("effort") or {}).get("level")
            if lvl:
                parts.append(c("dim", f"effort {lvl}"))
    return sep.join(parts)


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        dump = os.environ.get("KEEL_STATUSLINE_DUMP")  # debugging aid: keep the last payload
        if dump:
            with open(dump, "w", encoding="utf-8") as fh:
                fh.write(raw)
        sys.stdout.write(render(payload) + "\n")
    except Exception:  # noqa: BLE001 - a broken status line must never disturb the session
        sys.stdout.write("⚓ keel\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
