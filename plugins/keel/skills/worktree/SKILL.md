---
name: worktree
description: Start isolated work in a git worktree on a new branch, so the main checkout stays clean and several tasks can run in parallel. Use before cooking a plan when the current checkout is busy or on a protected branch, or when the user says "worktree", "làm song song", "nhánh riêng".
---

# Worktree — isolate the work

## Steps
1. Choose a branch name from the plan slug: `feat/<slug>`, `fix/<slug>` (follow the repo's convention if it has one — check `git branch -r`).
2. Choose the base: the branch the MR will target (`origin/main`, `origin/develop`, `origin/release/...`). `git fetch origin` first.
3. Create it beside the repo, not inside it:
   `git worktree add ../<repo>-wt-<slug> -b <branch> origin/<base>`
4. Set it up as CI does (e.g. `uv sync`), copy local-only config the project needs (`.env` is never committed — ask before copying secrets).
5. Run the test suite once and record the baseline (pass/fail counts) before changing anything.
6. Tell the user the path; continue the work there.

## Finish
After the MR is merged or the work abandoned: `git worktree remove ../<repo>-wt-<slug>` (asks first if it has uncommitted changes) and `git branch -d <branch>` when merged.

`git worktree list` shows what exists.
