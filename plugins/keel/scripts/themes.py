"""Colour themes for the Keel status line, banner and `keel cli theme`.

Each theme is a set of segment colours (background, foreground) plus an accent
for text drawn on the terminal's own background (banner frame, progress bars),
with one accent for dark terminals and one for light ones. Colours are written
as truecolor when the terminal says it supports it (COLORTERM=truecolor|24bit),
otherwise as the nearest xterm-256 colour, which every modern terminal shows.
"""
from __future__ import annotations

import os
import re

THEMES: dict = {
    "ocean": {
        "label": "Biển", "desc": "xanh biển sâu, mặc định của Keel",
        "brand": ("#0b4f6c", "#ffffff"), "repo": ("#1c6e8c", "#ffffff"), "ok": ("#2e8b57", "#ffffff"),
        "bad": ("#b23a48", "#ffffff"), "gate": ("#c98a1b", "#1a1206"), "plan": ("#34558b", "#ffffff"),
        "model": ("#4b3f72", "#ffffff"), "ctx": ("#24323d", "#d7dde3"),
        "accent": {"dark": "#5ad1c9", "light": "#0b6b7a"},
    },
    "forest": {
        "label": "Rừng", "desc": "xanh lá trầm, dịu mắt khi làm lâu",
        "brand": ("#2f4f2f", "#f1f5ea"), "repo": ("#3f6b3a", "#f1f5ea"), "ok": ("#5a8f3a", "#ffffff"),
        "bad": ("#a3412c", "#ffffff"), "gate": ("#b08d2a", "#1b1505"), "plan": ("#5b6e3a", "#ffffff"),
        "model": ("#6b5a3a", "#ffffff"), "ctx": ("#263026", "#dfe6d5"),
        "accent": {"dark": "#a8d672", "light": "#3f6b3a"},
    },
    "sunset": {
        "label": "Hoàng hôn", "desc": "cam và tím, nổi bật nhất",
        "brand": ("#8a2c4a", "#fff4ec"), "repo": ("#b5446e", "#ffffff"), "ok": ("#2f8a6a", "#ffffff"),
        "bad": ("#c0392b", "#ffffff"), "gate": ("#e08a2c", "#1e1004"), "plan": ("#6d4c9f", "#ffffff"),
        "model": ("#4c3d7a", "#ffffff"), "ctx": ("#2d2436", "#efe3f1"),
        "accent": {"dark": "#ffb36b", "light": "#b5446e"},
    },
    "mono": {
        "label": "Đơn sắc", "desc": "xám, chỉ trạng thái mới có màu",
        "brand": ("#e6e8ea", "#14181c"), "repo": ("#3a4148", "#e6e8ea"), "ok": ("#2e7d4f", "#ffffff"),
        "bad": ("#b03a3a", "#ffffff"), "gate": ("#4a525a", "#e6e8ea"), "plan": ("#3a4148", "#e6e8ea"),
        "model": ("#2c3238", "#c9ced3"), "ctx": ("#22272c", "#c9ced3"),
        "accent": {"dark": "#e6e8ea", "light": "#3a4148"},
    },
}
DEFAULT = "ocean"
RESET = "\033[0m"
_ANSI = re.compile(r"\033\[[0-9;]*m")


def names() -> list:
    return list(THEMES)


def get(name: str | None) -> dict:
    return THEMES.get(name or DEFAULT) or THEMES[DEFAULT]


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def _rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def to256(hex_color: str) -> int:
    """Nearest xterm-256 colour: the 6×6×6 cube or the grey ramp, whichever is closer."""
    r, g, b = _rgb(hex_color)
    steps = [0, 95, 135, 175, 215, 255]

    def idx(v):
        return min(range(6), key=lambda i: abs(steps[i] - v))
    ci = (idx(r), idx(g), idx(b))
    cube = 16 + 36 * ci[0] + 6 * ci[1] + ci[2]
    cube_rgb = tuple(steps[i] for i in ci)
    grey_i = max(0, min(23, round((sum((r, g, b)) / 3 - 8) / 10)))
    grey = 8 + 10 * grey_i

    def dist(c):
        return sum((a - b) ** 2 for a, b in zip(c, (r, g, b)))
    return cube if dist(cube_rgb) <= dist((grey, grey, grey)) else 232 + grey_i


def _sgr(hex_color: str, depth: str, bg: bool) -> str:
    if depth == "truecolor":
        r, g, b = _rgb(hex_color)
        return f"{48 if bg else 38};2;{r};{g};{b}"
    return f"{48 if bg else 38};5;{to256(hex_color)}"


def fg(hex_color: str, text: str, depth: str, bold: bool = False) -> str:
    return f"\033[{'1;' if bold else ''}{_sgr(hex_color, depth, False)}m{text}{RESET}"


def seg(theme: str, key: str, text: str, depth: str = "256", bold: bool = False) -> str:
    """One coloured block: ` text ` on the theme's background for `key`."""
    back, front = get(theme)[key]
    return f"\033[{'1;' if bold else ''}{_sgr(back, depth, True)};{_sgr(front, depth, False)}m {text} {RESET}"


def color_depth(conf: dict, env=None) -> str:
    env = os.environ if env is None else env
    want = (conf or {}).get("color_depth", "auto")
    if want in ("truecolor", "256"):
        return want
    return "truecolor" if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") else "256"


def background(conf: dict, env=None) -> str:
    """dark | light: from cli.json "background", else COLORFGBG ("fg;bg"), else dark."""
    env = os.environ if env is None else env
    want = (conf or {}).get("background", "auto")
    if want in ("dark", "light"):
        return want
    parts = env.get("COLORFGBG", "").split(";")
    try:
        return "light" if int(parts[-1]) in (7, 15) else "dark"
    except ValueError:
        return "dark"


def accent(theme: str, bg: str) -> str:
    return get(theme)["accent"]["light" if bg == "light" else "dark"]


def display_width(text: str) -> int:
    """Terminal columns `text` takes: wide (W/F) characters count 2, combining marks 0."""
    import unicodedata
    width = 0
    for ch in strip_ansi(text):
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def fit(text: str, width: int) -> str:
    """Cut `text` to at most `width` columns (adding …), then pad it to exactly `width`."""
    if display_width(text) > width:
        out = ""
        for ch in text:
            if display_width(out + ch) > width - 1:
                break
            out += ch
        text = out + "…"
    return text + " " * (width - display_width(text))


def bar(done: int, total: int, cells: int = 5) -> str:
    """▰▰▰▱▱ — `done` of `total`, drawn in `cells` cells."""
    filled = 0 if total <= 0 else round(cells * min(done, total) / total)
    return "▰" * filled + "▱" * (cells - filled)


def preview(theme: str, depth: str) -> str:
    """A sample status line in this theme, for `keel cli theme`."""
    return "".join([seg(theme, "brand", "⚓ KEEL", depth, bold=True), seg(theme, "repo", "keel ⎇ main", depth),
                    seg(theme, "ok", "✓ test", depth), seg(theme, "gate", "◆ warn", depth),
                    seg(theme, "plan", f"plan {bar(3, 5)} 3/5", depth), seg(theme, "ctx", "ctx 34%", depth)])
