---
name: plan
description: Write .keel/plans/<date>-<slug>/plan.md (Done criteria, small test-first tasks) and get approval before a non-trivial change (>1 file or ~30 lines, feature, refactor, migration). Use for "plan", "lên plan", "lập kế hoạch".
---

# Plan — a plan a fresh engineer could execute

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (if the variable is not expanded, it lives at `../../scripts/keel.py` from this skill's base directory). Below it is written `keel`.

## Steps
1. **Align.** If goal, scope or Done criteria are unclear, run the grill skill first. Read `brief.md` / `decision.md` if present.
2. **Scout.** Read the code you will touch, its tests, and how the project builds and tests (pyproject/Makefile/package.json/CI file). Note the exact test command.
3. **Create the file:** `keel plan new <slug> --title "<title>"` → prints the plan path. Fill in every section of the template.
4. **Done when:** observable outcomes, each with the command or check that proves it. No "works well" — say what output proves it.
5. **Tasks:** ordered, 2–10 minutes each, written for an engineer with no context:
   - exact files and functions
   - the failing test to write first (name + what it asserts)
   - the command that proves the task, and the expected result
   - no task without a verification step: `- Verify:` + one backticked command that runs from the repo root and fails until the task is done (`keel run` ticks the task on this command alone)
6. **Scale it.** A small fix needs a 10-line plan; do not inflate. A large change: split into phases (`## Phase 1`), each shippable on its own.
7. **Red-team it** (2 minutes): what breaks callers, data, performance, security, deploys? Add to Risks or to tasks.
8. **Ask for approval.** Show the Goal, Done when and task titles (not the whole file). On approval: `keel plan status <dir> approved`.

## Rules
- Plans live in the repo (`.keel/plans/`) so they survive context resets and can be reviewed. If `keel state` says `"private": true`, `.keel/` is hidden from git on purpose: never commit plans or link them from an MR.
- Never start implementing in this skill. Next step after approval: `/keel:cook`.
- If the user is in a hurry and the change is small, suggest `/keel:fix` instead.
