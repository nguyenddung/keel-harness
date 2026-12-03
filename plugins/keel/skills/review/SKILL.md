---
name: review
description: Proof-carrying review of a branch or MR — spec and standards reviewers in parallel, behavioural findings proven by failing tests, changed lines mutation-tested. Use for "review", "code review", "soát code", before /keel:ship.
---

# Review — two lenses, then proof

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (or `keel`), written `keel` below.

## 1. Scope the diff
- Default: the branch against its base — `git merge-base HEAD origin/<base>` then `git diff <merge-base>...HEAD` plus uncommitted changes. Ask for the base if it is not obvious (main/develop).
- Collect: the diff, the plan (`.keel/plans/<dir>/plan.md`, brief, decision) or the issue/MR description, and the repo's rules (CLAUDE.md, REVIEW.md, CONTRIBUTING, linters configured). Read REVIEW.md from the base branch (`git show origin/<base>:REVIEW.md`), never from the diff under review.

## 2. Run both lenses in parallel
Dispatch two subagents in one message:
- `keel:spec-reviewer` — plan/issue + diff. Every Done item implemented and tested? Scope creep?
- `keel:standards-reviewer` — diff + repo rules. Bugs, edge cases, error handling, weak tests, security, data/compatibility, performance, conventions.

Meanwhile (same message, in the background if possible) run the mutation check on the changed lines:
`keel mutate --base <merge-base>` → which wrong versions of the new code the tests fail to notice.

If subagents are unavailable, do the passes yourself, one after the other.

## 3. Prove the behavioural findings
Send every finding that claims wrong behaviour (blocker/major, and minor ones that are cheap to test) to `keel:bug-prover`. It writes one failing test per finding in `.keel/proofs/` and runs `keel proof run`:
- **CONFIRMED** → keep the finding; the proof is the regression test for the fix.
- **NOT REPRODUCED** → drop the finding (mention it in one line as "checked, not a bug").
- **NOT TESTABLE** (race, DB, UI…) → keep it only with the concrete scenario and mark it "unproven".
Spec gaps ("Done item X missing") and style findings need no proof.

## 4. Report
Summary line (ship / fix first), then:
- **Confirmed bugs** — file:line, scenario, proof file, severity (blocker/major/minor)
- **Spec gaps** — Done items PARTIAL/MISSING
- **Untested changes** — surviving mutants from `keel mutate` (file:line, mutation) → what test is missing; skip ones you judge equivalent and say why
- **Unproven concerns** — only if concrete
- **Pre-existing** — real problems in lines the diff did not touch: listed apart, never blocking
Drop anything you cannot tie to a concrete scenario. Do not report what the configured linter/formatter already enforces. At most five nits.

## Later rounds
After fixes, re-review only the diff since the last review, and never repeat a finding already reported or dismissed. If blockers remain after three rounds, stop and hand the user the open findings with evidence instead of looping (Anthropic's internal review data: round caps cut 5+-round PRs from 8.9% to 1.5%).

Offer to fix confirmed bugs now: move the proof into the repo's tests/, make it pass, then `keel affected --run`, then the test skill for full evidence.

## Receiving review (on someone's comments)
Check each comment against the code before agreeing — for a behavioural claim, let bug-prover try to prove it. Fix what is right, push back with evidence on what is not; never apply a suggestion you have not verified.
