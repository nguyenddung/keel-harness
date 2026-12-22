---
name: cook
description: Implement an approved Keel plan (.keel/plans/*/plan.md) task by task, test first. Use after plan approval or when the user says "cook", "implement the plan", "làm theo plan", "triển khai".
---

# Cook — execute the plan, one verified task at a time

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (fallback: `../../scripts/keel.py` from this skill's base directory), written `keel` below.

## Before starting
1. Find the plan: `keel plan list`. Pick the approved / in-progress one (ask if several). If none exists and the change is non-trivial, stop and run the plan skill.
2. Make sure you are not on a protected branch (main/master/develop/production/release/*). If you are, create a feature branch (or a `git worktree` when the checkout is busy).
3. Run the existing test suite once to know the baseline. Record pre-existing failures in the plan Log — they are not yours to hide.
4. `keel plan status <dir> in-progress`.
5. Long plan, or the user will step away: offer one of these; both spend money unattended, so start neither without a yes.
   - `keel run <dir>`: a fresh session per task, each task's `Verify:` command run outside the model, a commit per task, then a read-only evaluator over the whole diff. Capped by `--max-usd` (default 10), resumes when run again. Show `keel run <dir> --dry-run` first; it also lists what the plan lacks.
   - `keel plan goal <dir>` prints a `/goal` line for the user to paste (you cannot start `/goal` yourself): this same session keeps going until the Done items hold. Its evaluator reads only the conversation, so show each verification output.

## For each task (in order)
1. **Red:** write the test the task names. Run it. It must fail, and for the expected reason. (Follow the tdd skill.)
2. **Green:** write the minimum code to pass. Run the test again.
3. **Refactor** only with tests green.
4. Run the task's verification command, then `keel affected --run` (only the tests the change can reach — fast); read the output.
5. Tick the task `- [x]` in plan.md. If you deviated from the plan, add a line to `## Log` saying what and why.
6. Commit small and often on the feature branch with a clear message (if the user's workflow allows committing).

## Delegation (bigger plans)
For independent tasks, dispatch the `keel:implementer` subagent with: the plan path, the task id, the exact files, and the verification command. Give one task per subagent; several independent tasks go out in one message, each with `isolation: "worktree"` when they touch neighbouring files, so parallel edits never collide. Review its diff before ticking the task — a subagent's "done" is a claim, not evidence.

## Stop and ask when
- a task turns out wrong or much larger than planned (update the plan, get a yes),
- a test cannot be made to fail first,
- you would need to touch files outside the plan's scope.

## Finish
All tasks ticked → `keel mutate` on the changed lines (add tests for real survivors) → the test skill (full suite, records evidence) → the review skill.
