"""`keel ccs`: a small menu over the ccs / CLIProxy commands, for people who already run CCS.

Keel only starts ccs's own commands (argument lists, no shell) and shows whether the local proxy listens.
It never reads, stores or prints a token or key: the dashboard and `ccs tokens` handle those. One account
per provider: linking extra accounts to rotate between them is left out on purpose (it works around a
provider's per-account limits, which their terms forbid, and gets tokens revoked).

    keel ccs                      menu
    keel ccs ui                   ccs config            (dashboard)
    keel ccs status               ccs cliproxy status + quota
    keel ccs accounts [provider]  ccs <provider> --accounts
    keel ccs auth <provider> [--paste]   ccs <provider> --auth [--paste-callback]
    keel ccs start|stop|restart   ccs cliproxy <action>
    keel ccs doctor               ccs doctor --fix
    keel ccs guide                open the HTML guide (docs/ccs.html) in the browser
    keel ccs install | update     npm install -g @kaitranntt/ccs@latest (needs Node.js 18+)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

PROVIDERS = ["claude", "codex", "gemini", "agy", "xai", "kimi", "iflow", "kiro"]
DEFAULT_ADDR = ("127.0.0.1", 8317)
GUIDE = Path(__file__).resolve().parent.parent / "docs" / "ccs.html"
PACKAGE = "@kaitranntt/ccs"


def proxy_addr(home: Path | None = None) -> tuple[str, int]:
    """host, port of the local CLIProxy from ~/.ccs/cliproxy/config.yaml (top-level keys only)."""
    path = (home or Path.home()) / ".ccs" / "cliproxy" / "config.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return DEFAULT_ADDR
    host = re.search(r'^host:\s*"?([^"\s#]*)"?', text, re.M)
    port = re.search(r"^port:\s*(\d+)", text, re.M)
    return ((host.group(1) if host and host.group(1) else DEFAULT_ADDR[0]),
            int(port.group(1)) if port else DEFAULT_ADDR[1])


def proxy_up(addr: tuple[str, int]) -> bool:
    try:
        with socket.create_connection(addr, timeout=0.3):
            return True
    except OSError:
        return False


def run(*args: str) -> int:
    sys.stdout.flush()
    return subprocess.run(["ccs", *args]).returncode


def status() -> int:
    return max(run("cliproxy", "status"), run("cliproxy", "quota"))


def guide() -> int:
    """Open docs/ccs.html with the proxy port, so its status box and links point at this machine's proxy."""
    import webbrowser
    url = f"{GUIDE.as_uri()}?port={proxy_addr()[1]}"
    if not webbrowser.open(url):
        sys.stdout.write(f"Mở trong trình duyệt: {url}\n")
    return 0


def install() -> int:
    """Install or update CCS from npm (argument list, no shell). Logging in stays with the user."""
    npm = shutil.which("npm")
    if not npm:
        sys.stderr.write("keel: cần Node.js 18+ và npm để cài CCS (https://nodejs.org), rồi chạy lại "
                         "`keel ccs install`.\n")
        return 1
    cmd = [npm, "install", "-g", f"{PACKAGE}@latest"]
    sys.stdout.write(f"→ npm install -g {PACKAGE}@latest\n")
    sys.stdout.flush()
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        sys.stderr.write("keel: npm báo lỗi. Nếu là lỗi quyền (EACCES): `npm config set prefix ~/.npm-global`, "
                         "thêm ~/.npm-global/bin vào PATH, rồi chạy lại `keel ccs install`.\n")
        return rc
    if not shutil.which("ccs"):
        sys.stdout.write("Đã cài, nhưng lệnh `ccs` chưa có trong PATH: thêm \"$(npm config get prefix)/bin\" "
                         "vào PATH.\n")
    sys.stdout.write("Tiếp theo: `keel ccs ui` (cấu hình lần đầu) · `keel ccs auth claude` (đăng nhập tài khoản "
                     "của bạn) · `keel -P ccs` (mở Claude Code qua proxy).\n")
    return 0


ACTIONS = {
    "ui": lambda: run("config"),
    "status": status,
    "start": lambda: run("cliproxy", "start"),
    "stop": lambda: run("cliproxy", "stop"),
    "restart": lambda: run("cliproxy", "restart"),
    "doctor": lambda: run("doctor", "--fix"),
    "guide": guide,
    "install": install,
    "update": install,
}


def _paint():
    """(accent, dim) painters in the Keel CLI theme; plain text without a colour terminal."""
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return (lambda s: s), (lambda s: s)
    import cli_launch
    import themes
    cli = cli_launch.load_cli_config()
    acc = themes.accent(cli.get("theme") or themes.DEFAULT, themes.background(cli))
    return (lambda s: themes.fg(acc, s, themes.color_depth(cli), True)), (lambda s: f"\033[2m{s}\033[0m")


def _ask(n: int, dim) -> int | None:
    """1..n from the terminal; None on q or end of input."""
    while True:
        sys.stdout.write("  › ")
        sys.stdout.flush()
        try:
            ans = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            sys.stdout.write("\n")
            return None
        if ans in ("q", "quit", "thoat", "thoát"):
            return None
        if ans.isdigit() and 1 <= int(ans) <= n:
            return int(ans)
        sys.stdout.write(dim(f"  chọn 1–{n} hoặc q\n"))


def _choose(title: str, options: list[str], a, dim) -> int | None:
    lines = [dim(f"  {title}")] + [f"  {a(str(i))}  {o}" for i, o in enumerate(options, 1)]
    sys.stdout.write("\n".join(lines) + "\n")
    return _ask(len(options), dim)


def menu() -> int:
    a, dim = _paint()
    items = [("Mở trang quản lý (ccs config)", "ui"),
             ("Trạng thái + quota", "status"),
             ("Danh sách tài khoản", "accounts"),
             ("Đăng nhập provider…  (" + " · ".join(PROVIDERS[:3]) + " …)", "auth"),
             ("Bật / tắt / khởi động lại proxy", "proxy"),
             ("Sửa lỗi (ccs doctor --fix)", "doctor"),
             ("Mở hướng dẫn (trang HTML)", "guide"),
             ("Cài / cập nhật CCS (npm)", "install")]
    while True:
        addr = proxy_addr()
        state = (f"● đang chạy ({addr[0]}:{addr[1]})" if proxy_up(addr)
                 else f"○ chưa chạy ({addr[0]}:{addr[1]}) — chọn 5 để bật")
        sys.stdout.write("\n".join([a("⚓ CCS / CLIProxy") + dim("  ·  proxy: ") + state, ""]
                                   + [f"  {a(str(i))}  {label}" for i, (label, _) in enumerate(items, 1)]
                                   + ["", dim("  q = thoát · lệnh thẳng: keel ccs status | ui | auth <provider> …")])
                         + "\n")
        pick = _ask(len(items), dim)
        if pick is None:
            return 0
        key = items[pick - 1][1]
        if key in ("accounts", "auth"):
            p = _choose("provider nào?", PROVIDERS, a, dim)
            if p is not None:
                run(PROVIDERS[p - 1], "--accounts" if key == "accounts" else "--auth")
        elif key == "proxy":
            p = _choose("proxy:", ["bật (start)", "tắt (stop)", "khởi động lại (restart)"], a, dim)
            if p is not None:
                ACTIONS[("start", "stop", "restart")[p - 1]]()
        else:
            ACTIONS[key]()
        sys.stdout.write("\n")


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="keel ccs", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", nargs="?", choices=[*ACTIONS, "accounts", "auth"])
    p.add_argument("provider", nargs="?", choices=PROVIDERS)
    p.add_argument("--paste", action="store_true",
                   help="(auth) print the login URL and paste the callback back (no browser on this machine)")
    args = p.parse_args(argv)
    if args.action in ("guide", "install", "update"):  # usable before ccs is installed
        return ACTIONS[args.action]()
    if not shutil.which("ccs"):
        if args.action is None and sys.stdin.isatty():
            sys.stdout.write(f"Chưa cài CCS (proxy CLIProxy). Cài ngay bằng npm ({PACKAGE})? [y/N] ")
            sys.stdout.flush()
            try:
                yes = input().strip().lower() in ("y", "yes", "c", "có", "co")
            except (EOFError, KeyboardInterrupt):
                yes = False
            if yes and install() == 0 and shutil.which("ccs"):
                return menu()
            return 1
        sys.stderr.write("keel: chưa cài ccs (CCS / CLIProxy). Cài bằng `keel ccs install` "
                         "(npm, cần Node.js 18+), rồi chạy lại. Xem docs/HUONG-DAN.md, mục CCS.\n")
        return 1
    if args.action is None:
        return menu()
    if args.action == "auth":
        if not args.provider:
            p.error("auth cần provider: " + " | ".join(PROVIDERS))
        return run(args.provider, "--auth", *(["--paste-callback"] if args.paste else []))
    if args.action == "accounts":
        return run(args.provider or "claude", "--accounts")
    return ACTIONS[args.action]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
