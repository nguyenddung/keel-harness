# Keel 0.9.0 — lessons from Anthropic's harness posts

Status: done
Created: 2026-12-03
Branch: feat/harness-0.9

## Goal
Apply the parts of Anthropic's 2025–2026 harness/verification/review/memory posts that Keel does not
already do, so agents stop moving their own goalposts, converge in fewer rounds, and carry repo
knowledge across sessions. Approved by the user ("làm cho tôi") on 2026-12-03.

## Done when
- [x] Editing an approved/in-progress plan so that a "Done when" item disappears or changes wording asks the user (ticking a box does not) — verified by: `python3 -m unittest discover -s plugins/keel/tests -q` (DoneGuardTest)
- [x] Session start points to `.keel/learnings.md` when it exists (path + entry count, not the content) — verified by: LearningsTest
- [x] review/test/debug/verify/retro skills carry the convergence rules (3-round cap, diff-only re-review, no repeats, pre-existing tag, flaky-test rules, learnings) — verified by: SkillRulesTest
- [x] `keel-gate` re-runs when a PR is labelled, in this repo's workflow and in `keel ci init`'s template — verified by: CiGateTest label-trigger test
- [x] Hook latency for ordinary edits unchanged (fast path) — verified by: `keel bench` edit row ≈ before (21 ms p50)

## Out of scope
- Rewriting hooks as in-process JS mods (big rewrite; Python hooks are already ~8 ms above interpreter start).
- `!`cmd`` context injection in skills (each run goes through permission prompts outside auto mode).
- PreCompact snapshot (session-start already re-anchors on compact/resume).
- Merging the Dependabot PRs.

## Approach
- Done guard lives in `pre_edit`: fast path on `plan.md` + `.keel`; reconstruct the new text (Write content,
  Edit old→new, MultiEdit sequentially), compare normalised Done items (checkbox state ignored). Only for
  status approved / in-progress; draft plans are edited freely. Rejected: JSON feature list (big format change).
- Learnings: plain Markdown, tracked in git, written by retro/debug; Claude judges what is worth keeping
  (Anthropic memory post: fixed "record only failures" rules weakened stronger models).

## Tasks
### T1 — Done-criteria guard
- [x] done
### T2 — learnings pointer at session start
- [x] done
### T3 — convergence rules in skills
- [x] done
### T4 — label trigger for keel-gate
- [x] done
### T5 — docs, version 0.9.0, bench
- [x] done

## Log
- 2026-12-03 — Sources: anthropic.com/engineering (harnesses for long-running agents, harness design,
  components of agent memory), claude.dev blog (verification, code review, shipping guide), Claude Code
  docs (hooks, skills, best practices). Bench before: edit p50 21.0 ms, ls p50 26.8 ms.
- 2026-12-03 — Done. 148 tests OK (was 136), maintain --check clean. Bench is noisy run to run: edit p50 26–27 ms
  on this branch vs 25.8 ms on the stashed 0.8.0 code in the same minute, so no measurable cost (the 21.0 ms
  "before" was a quiet run). Known gap: the Done guard sees Edit/Write/MultiEdit only, not `sed -i` via Bash.
