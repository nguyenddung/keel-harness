---
name: debug
description: Finds the root cause of a bug before any fix — reproduces it, narrows it down, proves the cause with a failing test. Use when the user pastes a traceback, stack trace or error message, or reports a crash, wrong output, flaky or failing test ("lỗi", "bị lỗi", "báo lỗi", "bug", "không chạy", "debug").
---

# Debug — find the cause before touching the fix

## Phase 1 — Reproduce
- Get a reliable, fast reproduction: a failing test is best, a single command next best. Record it.
- Read the full error: message, stack trace, the first frame in our code, logs around the timestamp.
- If you cannot reproduce it, say so and gather more data (inputs, env, versions, recent deploys). Do not guess-fix.

## Phase 2 — Narrow
- What changed? `git log -p --since`, `git bisect` between a good and bad commit when the history allows.
- Minimise the input and the code path until the smallest case still fails.
- Compare with a working sibling (another endpoint, environment or input that works).

## Phase 3 — Hypothesise and test
- Write down one hypothesis at a time: "X is None because Y returns early when Z".
- Design a check that would disprove it (a log line, an assertion, a debugger stop, a query). Run it.
- Trace backwards from the symptom to where the bad value was first created. The root cause is there, not where it crashed.
- After three failed hypotheses, stop and re-read the evidence; question an assumption you have treated as fact.

## Phase 4 — Fix
- Write the regression test that fails for the root cause (tdd skill). Then fix at the root.
- Add defence in depth only where it is cheap: validation at the boundary where bad data entered.
- Remove temporary instrumentation.
- Verify: the regression test passes, the original reproduction passes, the suite is green (verify skill).

## Report
Cause (one paragraph, with the evidence) → fix → how it was verified → anything similar elsewhere worth checking.
If the cause was something about this repo the code does not show (an env quirk, a hidden coupling, a misleading name), add one line to `.keel/learnings.md` so the next session does not rediscover it.
After two hypotheses fail, get a fresh view: hand a general-purpose subagent the reproduction and the evidence (not your theory), and ask for evidence back, not a fix. It has not watched your reasoning, so it is not anchored by it.
