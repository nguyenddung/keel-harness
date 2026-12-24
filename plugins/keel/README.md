<img src="../../assets/keel-logo.svg" alt="Keel logo" width="96">

# keel (plugin)

Keel is a personal SDLC harness for Claude Code. It provides 18 skills (go, grill, brainstorm, plan, cook, tdd, test, verify, review, debug, fix, ship, worktree, handoff, retro, research, artifact, toggle), four subagents (implementer, spec-reviewer, standards-reviewer, bug-prover), a Bash safety hook that refuses a short list of dangerous commands and warns on a push or MR without passing test evidence, a session-start status line, a local JSONL audit log, on/off switches for each part (`/keel:toggle`, `keel toggle`), and an optional git pre-push hook (`keel prepush install`) that checks every push, including ones typed by hand. Inner-loop tools: `keel affected` (run only tests reachable through the Python import graph), `keel mutate` (mutation-test the changed lines) and proof-carrying review (`keel proof run`). The `keel` command opens Claude Code dressed as the Keel CLI (banner, status line, Vietnamese spinner, `keel` output style, model profiles incl. Anthropic-compatible providers), customisable in ~/.config/keel/cli.json. Standard-library Python only.

Full documentation (Vietnamese): see the repository README one level up, `../../README.md`.

## Install

```
/plugin marketplace add nguyenddung/keel-harness
/plugin install keel@keel
```
