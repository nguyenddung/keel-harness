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
    },
    "statusline": {
        "enabled": True,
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


def banner(cli: dict, profile: str, prof: dict, model_arg: str | None) -> str:
    color = ANSI.get(cli.get("accent", "cyan"), "36")
    tty = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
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
    name, prof, env, args = resolve_profile(cli, profile_name)
    settings = session_settings(cli)
    out = kl.state_dir() / "cli-settings.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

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
    if cli.get("banner", True) and not no_banner and not any(p in passthrough for p in ("-p", "--print")):
        sys.stdout.write(banner(cli, name, prof, model_arg))
        sys.stdout.flush()
    exe = shutil.which("claude")
    if not exe:
        sys.exit("keel: không tìm thấy lệnh `claude` trong PATH")
    kl.audit_write({"event": "cli_launch", "profile": name, "cwd": os.getcwd()})
    os.execve(exe, cmd, {**os.environ, **env})
    return 0  # not reached


CLI_TEMPLATE_NOTE = (
    "Cấu hình giao diện Keel CLI. Sửa rồi chạy lại `keel`. Khoá bắt đầu bằng _ là ghi chú. "
    "statusline.items: brand, repo, evidence, gate, plan, model, context, cost, effort. "
    "accent: cyan|blue|green|magenta|yellow|red. Profile có base_url dùng API tương thích Anthropic; "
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


def cli_show() -> int:
    cli = load_cli_config()
    print(f"config: {cli_config_path()} {'(có)' if cli_config_path().exists() else '(chưa có: dùng mặc định)'}")
    print(f"profiles: {', '.join(cli['profiles'])} (mặc định: {cli.get('profile')})")
    print(json.dumps(session_settings(cli), ensure_ascii=False, indent=2))
    return 0
