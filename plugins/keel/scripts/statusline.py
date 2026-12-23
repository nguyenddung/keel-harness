#!/usr/bin/env python3
"""Keel status line for Claude Code.

Claude Code runs this after each update and passes session JSON on stdin
(model.display_name, workspace.current_dir, context_window.used_percentage,
cost.total_cost_usd, …). It prints one line:

  ⚓ keel │ my-service ⎇ feat/x │ ✓ test 1a2b3c4d │ gate warn │ plan 2/5 │ Opus 5.5 · ctx 34% │ $0.12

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
    """The whole ~/.config/keel/cli.json (theme, background, statusline…), or {}."""
    try:
        with open(kl.user_config_path().parent / "cli.json", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def render(payload: dict, cli: dict | None = None) -> str:
    cli = cli if cli is not None else _cli_config()
    conf = cli.get("statusline") or {}
    use_color = conf.get("color", True) and not os.environ.get("NO_COLOR")
    if use_color and conf.get("style", "blocks") == "blocks":
        return render_blocks(payload, cli, conf)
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


# Glyphs per mode. "plain" keeps the original look; "nerd" (statusline.powerline) needs a
# Nerd Font in the terminal and avoids ⎇ (missing from most mono fonts) and ⚓ (emoji width).
GLYPHS = {
    "plain": {"brand": "⚓ KEEL", "branch": "⎇", "ok": "✓", "bad": "✗", "gate": "◆", "explore": "◇",
              "plan": "plan", "model": "", "ctx": "ctx", "cost": "$", "effort": "effort"},
    "nerd": {"brand": "\uf13d KEEL", "branch": "\ue0a0", "ok": "\uf00c", "bad": "\uf00d", "gate": "\uf132",
             "explore": "\uf0eb", "plan": "\uf0ae", "model": "\uf2db", "ctx": "\uf1c0", "cost": "$",
             "effort": "\uf0e7"},
}
PL_ARROW, PL_THIN = "\ue0b0", "\ue0b1"


def _label(icon: str, text: str) -> str:
    return f"{icon} {text}" if icon and text else icon or text


def render_blocks(payload: dict, cli: dict, conf: dict) -> str:
    """Coloured blocks, one per item; the block's colour carries its state."""
    import themes
    theme, depth = cli.get("theme") or themes.DEFAULT, themes.color_depth(cli)
    powerline = bool(conf.get("powerline"))
    g = GLYPHS["nerd" if powerline else "plain"]
    cwd = (payload.get("workspace") or {}).get("current_dir") or payload.get("cwd") or os.getcwd()
    root = kl.repo_root(cwd)
    cfg = kl.load_config(root)
    blocks: list[tuple] = []          # (theme key, text, bold)
    for item in conf.get("items") or DEFAULT_ITEMS:
        if item == "brand":
            on = cfg.get("enabled", True)
            blocks.append(("brand" if on else "bad", conf.get("brand", g["brand"]) + ("" if on else " tắt"), True))
        elif item == "repo" and root:
            blocks.append(("repo", f"{root.name} {g['branch']} {kl.current_branch(root) or 'detached'}", False))
        elif item == "evidence" and root:
            ev = kl.latest_evidence(root)
            head = kl.head_sha_fast(root)
            if ev and head and ev.get("head") == head and ev.get("exit_code") == 0 and not ev.get("dirty"):
                blocks.append(("ok", f"{g['ok']} test {head[:7]}", False))
            elif ev and ev.get("exit_code") not in (0, None) and ev.get("head") == head:
                blocks.append(("bad", f"{g['bad']} test fail", False))
            else:
                blocks.append(("bad", f"{g['bad']} chưa test", False))
        elif item == "gate" and root:
            mode, src = kl.gate_mode_for(cfg, kl.current_branch(root))
            if mode == "off" and src.startswith("branch_modes"):
                blocks.append(("ctx", f"{g['explore']} khám phá", False))
            else:
                blocks.append(({"warn": "gate", "block": "brand"}.get(mode, "ctx"), f"{g['gate']} {mode}", False))
        elif item == "plan" and root:
            prog = kl.plan_progress(root)
            if prog and prog[2]:
                blocks.append(("plan", f"{g['plan']} {themes.bar(prog[1], prog[2])} {prog[1]}/{prog[2]}", False))
        elif item == "model":
            name = (payload.get("model") or {}).get("display_name")
            if name:
                blocks.append(("model", _label(g["model"], name), False))
        elif item == "context":
            pct = (payload.get("context_window") or {}).get("used_percentage")
            if isinstance(pct, (int, float)):
                key = "ctx" if pct < 80 else "gate" if pct < 90 else "bad"
                blocks.append((key, f"{g['ctx']} {themes.bar(round(pct), 100, 6)} {pct:.0f}%", False))
        elif item == "cost":
            usd = (payload.get("cost") or {}).get("total_cost_usd")
            if isinstance(usd, (int, float)) and usd > 0:
                blocks.append(("ctx", f"{g['cost']}{usd:.2f}", False))
        elif item == "effort":
            lvl = (payload.get("effort") or {}).get("level")
            if lvl:
                blocks.append(("ctx", f"{g['effort']} {lvl}", False))
    if not powerline:
        return "".join(themes.seg(theme, k, t, depth, b) for k, t, b in blocks)
    return _powerline(themes, theme, depth, blocks)


def _powerline(themes, theme: str, depth: str, blocks: list) -> str:
    """Blocks joined by  arrows; two blocks on the same background get a thin  instead."""
    pal, out = themes.get(theme), []
    for i, (key, text, bold) in enumerate(blocks):
        back, front = pal[key]
        if i:
            prev = pal[blocks[i - 1][0]][0]
            if prev == back:
                out.append(f"\033[{themes._sgr(back, depth, True)};{themes._sgr(front, depth, False)}m{PL_THIN}")
            else:
                out.append(f"\033[{themes._sgr(prev, depth, False)};{themes._sgr(back, depth, True)}m{PL_ARROW}")
        out.append(themes.seg(theme, key, text, depth, bold))
    if blocks:
        out.append(themes.fg(pal[blocks[-1][0]][0], PL_ARROW, depth))
    return "".join(out)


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
