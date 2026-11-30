---
name: toggle
description: Bật/tắt Keel và từng phần của nó (công tắc tổng, guard chặn lệnh nguy hiểm, gate quy trình, audit log, trạng thái đầu phiên), toàn cục hoặc chỉ cho repo hiện tại. Gọi bằng /keel:toggle [part] [on|off] [--repo].
argument-hint: "[all|guard|gate|audit|context|verify] [on|off] [--repo]  ·  hoặc: gate block|warn|off"
disable-model-invocation: true
---

# Toggle — Keel's on/off switches

The user typed: `/keel:toggle $ARGUMENTS`

The keel CLI is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (fallback: `../../scripts/keel.py` from this skill's base directory), written `keel` below.

## Steps
1. Make sure the short `keel` command exists for the user: if `command -v keel` finds nothing, run `keel install-cli` (writes `~/.local/bin/keel`).
2. No arguments → run `keel status` and show the table. Explain the switches in one line each and stop.
3. Map the arguments:
   - `<part> on` / `<part> off` / `<part>` (flip) → `keel toggle <part> [on|off] [--repo]`
   - `gate block|warn|off` → `keel gate <mode> [--repo]`
   - parts: `all` (master switch), `guard`, `gate`, `audit`, `context`, `verify`
   - `--repo` writes `<repo>/.keel/config.json` (this repo only); without it, `~/.config/keel/config.json` (every repo).
4. **Loosening oversight is the user's action, not yours.** Turning `all`, `guard`, `gate`, `audit` or `verify` **off**, or setting `gate warn|off`, is refused by Keel's hook when Claude runs it. Do not try another way (editing the config file, env vars). Instead tell the user to type it themselves in the prompt box, with the `!` prefix so it runs directly in their shell:
   `! keel toggle guard off`
   Then, after they run it, show `keel status`.
5. Turning things **on**, `gate block`, and `context on|off` you may run yourself. Show `keel status` afterwards.

## What each switch does
| part | on | off |
|---|---|---|
| `all` | every Keel hook runs | every hook is a no-op (skills still work) |
| `guard` | dangerous Bash refused, risky Bash warned | no refusals or warnings for dangerous commands |
| `gate` | `warn` (default) or `block` on push/MR without evidence and on protected-branch commits | no process gate |
| `audit` | JSONL log in ~/.local/state/keel/audit | nothing logged |
| `context` | status block at session start | no status block |
| `verify` | Stop hook reminds once to test code edited since the last test run | no reminder |

Changes apply to the next tool call (hooks re-read config every time); `context` applies from the next session.
The whole plugin can also be switched in Claude Code itself: `/plugin` → keel → Disable/Enable, or `claude plugin disable keel@keel`.
