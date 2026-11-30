---
name: ship
description: Finish a branch — check plan and evidence, commit, push and open a GitLab MR (glab or GitLab API) or GitHub PR with a clear description. Use when the user says "ship", "push", "tạo MR", "mở PR", "merge request", or the work is reviewed and green. Never merges, never force-pushes protected branches.
---

# Ship — land the branch with proof attached

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (fallback: `../../scripts/keel.py` from this skill's base directory), written `keel` below.

## Pre-flight (all must hold, or tell the user which does not)
1. Not on a protected branch. Base branch known (ask: main / develop / release/...).
2. Plan tasks ticked (if a plan exists) — `keel plan list`.
3. Review done (review skill) and blockers fixed.
4. Working tree committed. `keel evidence status` → OK for HEAD. If not: run the test skill.
5. `git fetch` and check the branch is not behind its base in a way that conflicts; rebase or merge only with the user's OK.

The Keel ship gate re-checks evidence on `git push`, `glab mr create` and `gh pr create`. In warn mode it prints a warning; in block mode it refuses. If the clone has Keel's git pre-push hook (`keel prepush status`), git checks the pushed commit again; never bypass it with `--no-verify` unless the user asks.

## Ship
1. Push: `git push -u origin <branch>` (never `--force` on shared branches; `--force-with-lease` only on your own branch after a rebase, with the user's OK).
2. Open the MR/PR — the user confirms the title, target and reviewers first:
   - GitLab: `glab mr create --source-branch <b> --target-branch <base> --title ... --description ...` if `glab` is installed, otherwise the GitLab API with the user's token, or give the user the web link git printed.
   - GitHub: `gh pr create --base <base> --title ... --body ...`.
3. Description template:
   ```
   ## Why
   <goal, link to issue/plan>
   ## What changed
   - <bullets, user-visible first>
   ## How it was verified
   `<test command>` — <N passed> on <sha8> (from .keel/evidence/latest.json)
   ## Risks / rollout
   <migrations, flags, config, rollback>
   ```
4. Mark the plan done: `keel plan status <dir> done`.
5. Report the MR/PR URL.

## Never
Merge the MR/PR, delete remote branches, or skip hooks (`--no-verify`) unless the user explicitly asks in this conversation.
