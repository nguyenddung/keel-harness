---
name: retro
description: Short retrospective after a task or session — what slowed the work down, and concrete improvements to the environment (CLAUDE.md, Keel config, skills, scripts, tests, permissions). Use when the user says "retro", "rút kinh nghiệm", "nhìn lại", at the end of a plan, or after a painful debugging session. Reads the Keel audit log for facts.
---

# Retro — improve the environment, not just the code

## Gather facts
- The plan Log and what changed vs the plan.
- `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py" audit --days 1 --project <repo>`: tool failures, gate warnings, skills used, subagents run.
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
