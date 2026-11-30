---
name: review
description: Two-lens code review of the current branch or a given diff before shipping — Spec lens (does it do what the plan/issue asked, nothing more) and Standards lens (correctness, tests, security, repo conventions). Use when the user says "review", "code review", "soát code", before /keel:ship, or to review someone's MR. Runs the two lenses as parallel subagents and reports verified findings ranked by severity.
---

# Review — spec lens + standards lens

## Scope the diff
- Default: the branch against its base — `git merge-base HEAD origin/<base>` then `git diff <merge-base>...HEAD` plus uncommitted changes. Ask for the base if it is not obvious (main/develop).
- Collect: the diff, the plan (`.keel/plans/<dir>/plan.md`, brief, decision) or the issue/MR description, and the repo's rules (CLAUDE.md, CONTRIBUTING, linters configured).

## Run both lenses in parallel
Dispatch two subagents in one message:
- `keel:spec-reviewer` — gets the plan/issue + diff. Checks every Done item is implemented and tested, flags missing pieces and scope creep.
- `keel:standards-reviewer` — gets the diff + repo rules. Checks bugs, edge cases, error handling, tests that prove behaviour, security (injection, secrets, authz), performance traps, naming, dead code.

If subagents are unavailable, do both passes yourself, one after the other.

## Verify before reporting
Each finding must name file:line, the concrete failure scenario (input → wrong result), and severity:
- **blocker** — wrong behaviour, data loss, security hole, broken build/tests
- **major** — likely bug or missing test for a Done item
- **minor / nit** — clarity, naming, style the linter does not own

Drop findings you cannot tie to a concrete scenario. Do not report what the configured linter/formatter already enforces.

## Output
Summary line (ship / fix first), then findings most-severe first. Offer to fix blockers and majors now; after fixing, re-run tests through the test skill.

## Receiving review (on someone's comments)
Check each comment against the code before agreeing. Fix what is right, push back with evidence on what is not; never apply a suggestion you have not verified.
