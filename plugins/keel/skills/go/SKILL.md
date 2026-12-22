---
name: go
description: One entry point for any coding request — reads Keel state, picks the lightest path (answer, fix, debug, explore, or plan → cook → test → review → ship) and drives it. Use for /keel:go, "làm đi", "xử lý giúp", "tiếp theo là gì", "what next".
argument-hint: "<yêu cầu>  ·  để trống = bước tiếp theo là gì"
---

# Go — pick the path, then drive it

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (fallback: `../../scripts/keel.py` from this skill's base directory; or `keel` if installed), written `keel` below.

Request: $ARGUMENTS

## 1. Read the state (one call)
`keel state` → JSON: branch, protected, gate_mode (+ source), exploration, evidence_ok, dirty, open plans, test_command, initialised, prepush.

## 2. No request → say what's next
From the state, give one line and offer to do it:
- open plan `in-progress` → continue `/keel:cook <plan>` at the first unticked task
- plan `approved` → start cooking
- plan `draft` → ask for approval
- dirty tree with work done → commit, then `/keel:test`
- evidence missing/stale on a feature branch with commits → `/keel:test`
- evidence OK, reviewed → `/keel:ship`
- not initialised → `keel init` (show `--dry-run` first)
- nothing open → ask what to build

## 3. With a request → choose the lightest path that fits
Decide in your head; state the choice in one line ("→ fix nhanh: 1 file, đã rõ nguyên nhân").

| Signal | Path |
|---|---|
| question, explanation, no change | answer directly; no Keel ceremony |
| exploration branch (`exploration: true`) or user says thử / prototype / spike | **explore**: build the quickest thing that answers the question; no plan, tests optional; note findings in a short `.keel/plans/<dir>/log` only if worth keeping |
| bug with unknown cause, traceback, flaky | `debug` → then `fix` |
| small known change (~1 file, <30 lines, no schema/API change) | `fix` |
| feature/refactor, clear | `plan` → (approval) → `cook` → `test` → `review` → `ship` |
| big or vague | `grill` → (`brainstorm` if the approach is open) → `plan` → … |

On a protected branch, before any change: create a branch (`feat/<slug>`, `fix/<slug>`, or `spike/<slug>` for exploration) — if the checkout is busy, `git worktree add ../<repo>-wt-<slug> -b <branch>` (the user can run `/keel:worktree` for the full setup).

## 4. Drive it end to end
- Run each step's skill; do not stop between steps unless a checkpoint below is reached.
- **Checkpoints (always stop and ask):** plan approval; anything outside the plan's scope; destructive or shared actions (push, MR, migration, deleting data); a decision with real trade-offs.
- Parallelise independent work: independent plan tasks → several `keel:implementer` subagents at once; review → both reviewers at once.
- Plan approved and the user will step away, or it has many tasks: offer `keel run <dir>` (unattended, fresh session per task, checks run outside the model, money cap) before cooking; details in the cook skill.
- After each step, one status line: `✔ T2 xong (3 test pass) → T3`.

## 5. Freedom over ceremony
Keel's skills are guidance, not law. Skip a step that adds nothing for this change (e.g. no brainstorm when there is one obvious approach, no plan for a 5-line fix) and say why in one line. Never skip: verification before claiming done, and the user's checkpoints. Prefer the creative, simple solution; the process exists to catch mistakes, not to slow ideas down.
