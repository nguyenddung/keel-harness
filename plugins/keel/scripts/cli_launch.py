"""`keel` with no subcommand: start Claude Code dressed as the Keel CLI.

Builds a per-session settings file (status line, spinner verbs and tips, output
style) and starts `claude --settings <file>`. Your own ~/.claude/settings.json is
never modified. A profile picks the model or an Anthropic-compatible provider;
API keys are read from environment variables named in the profile, never stored.

Everything is customisable in ~/.config/keel/cli.json (`keel cli init` writes a
commented starting point). Arguments Keel does not know are passed to claude, so
`keel -c`, `keel --resume`, `keel --permission-mode plan` all work.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import keel_lib as kl

SCRIPTS = Path(__file__).resolve().parent
PLUGIN = SCRIPTS.parent

DEFAULT_CLI: dict = {
    "banner": True,
    "accent": "cyan",
    "theme": "ocean",            # ocean | forest | sunset | mono  (keel cli theme)
    "background": "auto",        # auto | dark | light: terminal background, picks the accent shade
    "color_depth": "auto",       # auto | truecolor | 256
    "profile": "default",
    "profiles": {
        "default": {"label": "Claude (theo cài đặt của bạn)"},
        "opus": {"label": "Claude Opus", "model": "opus"},
        "sonnet": {"label": "Claude Sonnet", "model": "sonnet"},
        "haiku": {"label": "Claude Haiku", "model": "haiku"},
        "fable": {"label": "Claude Fable", "model": "fable"},
        "deepseek": {
            "label": "DeepSeek (API tương thích Anthropic)",
            "base_url": "https://api.deepseek.com/anthropic",
            "key_env": "DEEPSEEK_API_KEY",
            "model": None,
            "note": "Đặt tên model theo docs DeepSeek: \"model\" trong cli.json hoặc biến DEEPSEEK_MODEL.",
            "model_env": "DEEPSEEK_MODEL",
        },
        "ccs": {
            "label": "Claude qua CCS (ccs claude)",
            "via": "ccs",
            "ccs_profile": "claude",
            "note": "Chạy `ccs <ccs_profile>` với giao diện Keel; ccs giữ việc định tuyến (proxy, key).",
        },
    },
    "statusline": {
        "enabled": True,
        "style": "blocks",       # blocks | classic
        "items": ["brand", "repo", "evidence", "gate", "plan", "model", "context", "cost"],
        "color": True,
        "refresh_seconds": None,
    },
    "spinner_verbs": ["Đang thả neo", "Đang dò luồng", "Đang đọc hải đồ", "Đang căng buồm",
                      "Đang chỉnh lái", "Đang soi đáy", "Đang kiểm thân tàu", "Đang buộc dây",
                      "Đang đo độ sâu", "Đang giữ hướng"],
    "spinner_tips": [
        "/keel:go không kèm gì = bước tiếp theo là gì",
        "keel affected --run chỉ chạy test bị ảnh hưởng",
        "Nhánh spike/* là chế độ khám phá: không gate",
        "keel mutate cho biết test có bắt được code sai không",
        "/keel:review: mọi bug phải có một test đỏ chứng minh",
        "/keel:handoff trước khi /clear để phiên sau làm tiếp",
        "keel cli init để tuỳ biến giao diện này",
    ],
    "output_style": "keel",
    "append_system_prompt": None,
    "claude_args": [],
    # Bare `keel` on a terminal asks which of these to open (fewer than two: no question).
    # An entry is a profile name, {"profile": name, "label": …} or {"run": command, "label": …}.
    "picker": ["default", "ccs"],
}

ANSI = {"cyan": "36", "blue": "34", "green": "32", "magenta": "35", "yellow": "33", "red": "31"}


def cli_config_path() -> Path:
    return kl.user_config_path().parent / "cli.json"


def load_cli_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CLI))
    try:
        user = json.loads(cli_config_path().read_text(encoding="utf-8"))
        if isinstance(user, dict):
            cfg = kl.deep_merge(cfg, {k: v for k, v in user.items() if not k.startswith("_")})
    except (OSError, ValueError):
        pass
    return cfg


def plugin_version() -> str:
    try:
        return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "?"


def session_settings(cli: dict) -> dict:
    s: dict = {}
    sl = cli.get("statusline") or {}
    if sl.get("enabled", True):
        s["statusLine"] = {"type": "command", "padding": 0,
                           "command": f'{sys.executable} "{SCRIPTS / "statusline.py"}"'}
        if sl.get("refresh_seconds"):
            s["statusLine"]["refreshInterval"] = sl["refresh_seconds"]
    if cli.get("spinner_verbs"):
        s["spinnerVerbs"] = {"mode": "replace", "verbs": cli["spinner_verbs"]}
    if cli.get("spinner_tips"):
        s["spinnerTipsOverride"] = {"excludeDefault": True, "label": "Keel", "tips": cli["spinner_tips"]}
    if cli.get("output_style"):
        s["outputStyle"] = cli["output_style"]
    return s


def resolve_profile(cli: dict, name: str | None) -> tuple[str, dict, dict, list[str]]:
    """Return (profile name, profile, env changes, claude args) or exit with a clear message."""
    name = name or cli.get("profile") or "default"
    prof = (cli.get("profiles") or {}).get(name)
    if prof is None:
        sys.exit(f"keel: không có profile '{name}'. Có: {', '.join(cli.get('profiles') or {})}")
    env: dict = {}
    args: list[str] = []
    model = prof.get("model") or (os.environ.get(prof["model_env"]) if prof.get("model_env") else None)
    if prof.get("via") == "ccs" and prof.get("base_url"):
        sys.exit(f"keel: profile '{name}' có cả via=ccs và base_url: ccs tự định tuyến, bỏ base_url đi")
    if prof.get("via") not in (None, "ccs"):
        sys.exit(f"keel: profile '{name}' có via='{prof.get('via')}' không hỗ trợ (chỉ có: ccs)")
    if prof.get("base_url"):
        key_env = prof.get("key_env")
        key = os.environ.get(key_env or "")
        if not key:
            sys.exit(f"keel: profile '{name}' cần API key trong biến môi trường {key_env}.\n"
                     f"  export {key_env}=...   (Keel không lưu key)")
        if not model:
            sys.exit(f"keel: profile '{name}' chưa có tên model. {prof.get('note', '')}")
        env.update({"ANTHROPIC_BASE_URL": prof["base_url"], "ANTHROPIC_AUTH_TOKEN": key,
                    "ANTHROPIC_MODEL": model,
                    "ANTHROPIC_SMALL_FAST_MODEL": prof.get("small_model") or model})
        env.update(prof.get("env") or {})
    elif model:
        args += ["--model", model]
    return name, prof, env, args


def picker_entries(cli: dict) -> list[dict]:
    """The menu of bare `keel`: each entry {"key", "label", "profile"|"run"}; unknown profiles dropped."""
    profiles = cli.get("profiles") or {}
    out: list[dict] = []
    for raw in cli.get("picker") or []:
        e = {"profile": raw} if isinstance(raw, str) else dict(raw) if isinstance(raw, dict) else {}
        if e.get("run"):
            e.setdefault("label", e["run"])
            e["key"] = e["run"]
        elif e.get("profile") in profiles:
            e.setdefault("label", profiles[e["profile"]].get("label", e["profile"]))
            e["key"] = "keel" if e["profile"] == "default" else f"keel -P {e['profile']}"
        else:
            continue
        out.append(e)
    return out


def wants_picker(cli: dict, profile_name: str | None, passthrough: list[str], dry_run: bool) -> bool:
    """Bare `keel` on a terminal. KEEL_PICKER=0 never asks; =1 asks even without a terminal (tests)."""
    if profile_name or os.environ.get("KEEL_PICKER") == "0" or len(picker_entries(cli)) < 2:
        return False
    if os.environ.get("KEEL_PICKER") == "1":
        return True
    if dry_run or any(p in passthrough for p in ("-p", "--print", "-h", "--help", "-v", "--version")):
        return False
    return sys.stdin.isatty() and sys.stdout.isatty()


def pick(cli: dict, entries: list[dict]) -> dict | None:
    """Ask on the terminal; Enter takes the first entry, q (or end of input) quits."""
    import themes
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    acc = themes.accent(cli.get("theme") or themes.DEFAULT, themes.background(cli))

    def a(s):
        return themes.fg(acc, s, themes.color_depth(cli), True) if color else s

    def dim(s):
        return f"\033[2m{s}\033[0m" if color else s
    width = max(len(e["key"]) for e in entries)
    lines = [a("⚓ K E E L") + dim("  ·  mở phiên nào?"), ""]
    for i, e in enumerate(entries, 1):
        lines.append(f"  {a(str(i))}  {e['key']:<{width}}  {dim(e['label'])}")
    lines += ["", dim(f"  Enter = 1 · q = thoát · bỏ qua menu: keel -P <profile> hoặc KEEL_PICKER=0")]
    sys.stdout.write("\n".join(lines) + "\n")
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
        if not ans:
            return entries[0]
        if ans.isdigit() and 1 <= int(ans) <= len(entries):
            return entries[int(ans) - 1]
        sys.stdout.write(dim(f"  chọn 1–{len(entries)} hoặc q\n"))


def ccs_env(keel_settings: Path) -> dict:
    """Env that makes ccs start Keel's shim instead of claude, and tells the shim what to merge.

    The launcher is a tiny sh script written next to the session settings, so it does not depend on the
    plugin cache keeping an exec bit. A CCS_CLAUDE_PATH the user already set stays the real claude."""
    launcher = keel_settings.parent / "ccs-claude"
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{SCRIPTS / "ccs_shim.py"}" "$@"\n',
                        encoding="utf-8")
    launcher.chmod(0o755)
    real = os.environ.get("CCS_CLAUDE_PATH") or shutil.which("claude")
    if real and os.path.realpath(real) == os.path.realpath(launcher):
        real = shutil.which("claude")
    return {"CCS_CLAUDE_PATH": str(launcher), "KEEL_CCS_LAUNCHER": str(launcher),
            "KEEL_CCS_SETTINGS": str(keel_settings), "KEEL_CCS_STATE_DIR": str(keel_settings.parent),
            "KEEL_REAL_CLAUDE": real or ""}


def banner(cli: dict, profile: str, prof: dict, model_arg: str | None, color: bool | None = None) -> str:
    tty = (sys.stdout.isatty() and not os.environ.get("NO_COLOR")) if color is None else color
    if tty:
        return banner_box(cli, profile, prof, model_arg)
    return banner_plain(cli, profile, prof, model_arg, tty)


def banner_box(cli: dict, profile: str, prof: dict, model_arg: str | None) -> str:
    """The framed banner: repo state, plan progress, next task, command hints."""
    import themes
    theme, depth = cli.get("theme") or themes.DEFAULT, themes.color_depth(cli)
    acc = themes.accent(theme, themes.background(cli))
    th = themes.get(theme)

    def a(s, bold=False):
        return themes.fg(acc, s, depth, bold)

    def dim(s):
        return f"\033[2m{s}\033[0m"

    def col(key, s):
        return themes.fg(th[key][0], s, depth)
    rows: list[tuple[str, str]] = []   # (plain text for width, coloured text)

    def row(label, plain, coloured=None):
        rows.append((f"{label:5}  {plain}" if label else plain,
                     (dim(f"{label:5}") + "  " + (coloured or plain)) if label else (coloured or plain)))
    root = kl.repo_root(Path.cwd())
    title = f"⚓ K E E L   {plugin_version()}"
    rows.append((title, a("⚓ K E E L", True) + "   " + dim(plugin_version())))
    rows.append(("", ""))
    if root:
        cfg = kl.load_config(root)
        branch = kl.current_branch(root) or "detached"
        mode, src = kl.gate_mode_for(cfg, branch)
        gate = "◇ khám phá" if mode == "off" and src.startswith("branch_modes") else f"◆ {mode}"
        repo = f"{root.name} ⎇ {branch}"
        row("repo", f"{repo}    gate {gate}", f"{repo}    {dim('gate')} {col('gate', gate)}")
        ok, _ = kl.evidence_verdict(root) if (root / kl.KEEL_DIR).exists() else (False, "")
        head = (kl.head_sha_fast(root) or "")[:7]
        test = f"✓ {head}" if ok else "✗ chưa test"
        row("test", test, col("ok" if ok else "bad", test))
        if not cfg.get("enabled", True):
            row("", "Keel đang TẮT", col("bad", "Keel đang TẮT"))
        nxt = kl.next_task(root)
        if nxt:
            name, done, total, task = nxt
            plan = f"{name}  {themes.bar(done, total, 10)} {done}/{total}"
            row("plan", plan, f"{name}  {a(themes.bar(done, total, 10))} {done}/{total}")
            if task:
                row("tiếp", task)
        if not kl.project_config_path(root).exists():
            row("", "repo chưa thiết lập: chạy keel init", col("gate", "repo chưa thiết lập: chạy keel init"))
    label = prof.get("label", profile) + (f" · {model_arg}" if model_arg else "")
    row("model", label)
    rows.append(("", ""))
    hint = "/keel:go <việc>  ·  keel upgrade  ·  keel cli theme"
    rows.append((hint, dim(hint)))

    cols = shutil.get_terminal_size((80, 24)).columns
    inner = max(50, min(max(themes.display_width(p) for p, _ in rows) + 2, cols - 6))
    out = [a("╭" + "─" * (inner + 2) + "╮")]
    for plain, coloured in rows:
        fitted = themes.fit(plain, inner)
        body = coloured + fitted[len(plain):] if fitted.startswith(plain) else fitted
        out.append(a("│") + " " + body + " " + a("│"))
    out.append(a("╰" + "─" * (inner + 2) + "╯"))
    return "\n".join(out) + "\n"


def banner_plain(cli: dict, profile: str, prof: dict, model_arg: str | None, tty: bool) -> str:
    color = ANSI.get(cli.get("accent", "cyan"), "36")
    b = (lambda s: f"\033[1;{color}m{s}\033[0m") if tty else (lambda s: s)
    d = (lambda s: f"\033[2m{s}\033[0m") if tty else (lambda s: s)
    root = kl.repo_root(Path.cwd())
    bits = [b(f"⚓ KEEL {plugin_version()}")]
    if root:
        cfg = kl.load_config(root)
        branch = kl.current_branch(root) or "detached"
        mode, src = kl.gate_mode_for(cfg, branch)
        ok, _ = kl.evidence_verdict(root) if (root / kl.KEEL_DIR).exists() else (False, "")
        bits += [root.name, f"⎇ {branch}",
                 "gate " + ("khám phá" if mode == "off" and src.startswith("branch_modes") else mode),
                 "evidence ✓" if ok else "evidence ✗"]
        if not cfg.get("enabled", True):
            bits.append("Keel đang TẮT")
    label = prof.get("label", profile) + (f" · {model_arg}" if model_arg else "")
    line1 = "  ·  ".join(bits)
    line2 = d(f"   {label}  ·  /keel:go <việc>  ·  /keel:toggle  ·  keel cli init để tuỳ biến")
    if root and not kl.project_config_path(root).exists():
        line2 += "\n" + d("   repo chưa thiết lập: chạy keel init")
    return f"{line1}\n{line2}\n"


def launch(argv: list[str]) -> int:
    profile_name, no_banner, dry_run, passthrough = None, False, False, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-P", "--profile") and i + 1 < len(argv):
            profile_name = argv[i + 1]
            i += 2
            continue
        if a.startswith("--profile="):
            profile_name = a.split("=", 1)[1]
        elif a == "--no-banner":
            no_banner = True
        elif a == "--dry-run":
            dry_run = True
        elif a == "--":
            passthrough += argv[i + 1:]
            break
        else:
            passthrough.append(a)
        i += 1

    cli = load_cli_config()
    if wants_picker(cli, profile_name, passthrough, dry_run):
        choice = pick(cli, picker_entries(cli))
        if choice is None:
            return 130
        if choice.get("run"):
            run = os.path.expanduser(choice["run"])
            exe = shutil.which(run)
            if not exe:
                sys.exit(f"keel: không tìm thấy lệnh `{run}`")
            os.execv(exe, [exe, *passthrough])
        profile_name = choice["profile"]
    name, prof, env, args = resolve_profile(cli, profile_name)
    settings = session_settings(cli)
    out = kl.state_dir() / "cli-settings.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

    via_ccs = prof.get("via") == "ccs"
    if via_ccs:
        # ccs drops a user's --settings and injects its own, so the look travels through
        # CCS_CLAUDE_PATH: ccs starts ccs_shim, which merges `out` under ccs's file (ccs_shim.py).
        cmd = ["ccs", prof.get("ccs_profile") or "claude", *args]
        env.update(ccs_env(out))
    else:
        cmd = ["claude", "--settings", str(out), *args]
    if cli.get("append_system_prompt"):
        cmd += ["--append-system-prompt", cli["append_system_prompt"]]
    cmd += list(cli.get("claude_args") or []) + passthrough

    model_arg = args[args.index("--model") + 1] if "--model" in args else env.get("ANTHROPIC_MODEL")
    if dry_run:
        shown_env = {k: ("***" if k == "ANTHROPIC_AUTH_TOKEN" else v) for k, v in env.items()}
        print(json.dumps({"profile": name, "command": cmd, "env": shown_env, "settings": settings},
                         ensure_ascii=False, indent=2))
        return 0
    exe = shutil.which(cmd[0])
    if not exe:
        sys.exit(f"keel: không tìm thấy lệnh `{cmd[0]}` trong PATH")
    if via_ccs and not env.get("KEEL_REAL_CLAUDE"):
        sys.exit("keel: không tìm thấy lệnh `claude` trong PATH (ccs cần nó)")
    if cli.get("banner", True) and not no_banner and not any(p in passthrough for p in ("-p", "--print")):
        sys.stdout.write(banner(cli, name, prof, model_arg))
        sys.stdout.flush()
    kl.audit_write({"event": "cli_launch", "profile": name, "cwd": os.getcwd()})
    os.execve(exe, cmd, {**os.environ, **env})
    return 0  # not reached


CLI_TEMPLATE_NOTE = (
    "Cấu hình giao diện Keel CLI. Sửa rồi chạy lại `keel`. Khoá bắt đầu bằng _ là ghi chú. "
    "statusline.items: brand, repo, evidence, gate, plan, model, context, cost, effort. "
    "theme: ocean|forest|sunset|mono (keel cli theme). accent (banner kiểu cũ): cyan|blue|green|magenta|yellow|red. Profile có base_url dùng API tương thích Anthropic; "
    "key đọc từ biến môi trường key_env."
)


def cli_init(force: bool) -> int:
    path = cli_config_path()
    if path.exists() and not force:
        print(f"{path} đã có (dùng --force để ghi lại bản mặc định)")
        return 1
    data = {"_note": CLI_TEMPLATE_NOTE, **DEFAULT_CLI}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"đã ghi {path}")
    return 0


def cli_theme(name: str | None) -> int:
    """List the themes with a preview, or set the default one in cli.json."""
    import themes
    path = cli_config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    if name:
        if name not in themes.THEMES:
            print(f"keel: không có theme '{name}'. Có: {', '.join(themes.names())}")
            return 1
        data["theme"] = name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"theme: {name} ({themes.THEMES[name]['label']}). Mở phiên mới hoặc chạy lại `keel` để thấy.")
        return 0
    cli = load_cli_config()
    current = cli.get("theme") or themes.DEFAULT
    depth = themes.color_depth(cli)
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    for key, th in themes.THEMES.items():
        mark = "●" if key == current else "○"
        print(f"{mark} {key:7} {th['label']} · {th['desc']}")
        if color:
            print("  " + themes.preview(key, depth))
    print(f"\nĐổi: keel cli theme <tên>   (màu: {depth}, nền: {themes.background(cli)})")
    return 0


def cli_show() -> int:
    cli = load_cli_config()
    print(f"config: {cli_config_path()} {'(có)' if cli_config_path().exists() else '(chưa có: dùng mặc định)'}")
    print(f"profiles: {', '.join(cli['profiles'])} (mặc định: {cli.get('profile')})")
    print(json.dumps(session_settings(cli), ensure_ascii=False, indent=2))
    return 0
