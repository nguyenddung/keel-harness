---
name: retro
description: Retrospective from the Keel audit log — what slowed the work and concrete fixes to CLAUDE.md, config, skills, permissions. Use for "retro", "rút kinh nghiệm", "nhìn lại", or after a plan or painful debugging.
---

# Retro — improve the environment, not just the code

## Gather facts
- The plan Log and what changed vs the plan.
- `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py" audit --days 1 --project <repo>`: tool failures, gate warnings, skills used, subagents run, and `Interrupt` events (turns the user had to stop — usually the costliest moments).
- Moments in this conversation where you guessed, retried, were corrected by the user, or waited on a permission prompt.

## Findings (most costly first, max 7)
For each: what happened → cost (time, rework, risk) → root cause → one concrete change:
- a line for CLAUDE.md / AGENTS.md (a convention or a command the agent kept missing),
- a Keel config change (`.keel/config.json`: protected branches, test_command, gate_mode),
- a permission allow rule for a safe, repeated command,
- a new test, script, or skill tweak.

## Output
The list, then ask which ones to apply. Apply only the approved ones; never edit settings or CLAUDE.md without a yes.
Append a 3-line summary to the plan's Log.

## Learnings
Keep `.keel/learnings.md` as the repo's memory across sessions (session start points to it). Add what you judge worth knowing next time — successes and conventions too, not only failures — one `- ` line each. Merge duplicates and drop lines that went stale; keep it under ~60 lines. `keel learnings check` lists lines that name a path or `keel` command that no longer exists; fix or drop those first.
