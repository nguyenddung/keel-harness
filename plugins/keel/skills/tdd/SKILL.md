---
name: tdd
description: Red-green-refactor discipline for writing or changing code. Use whenever implementing a feature or bugfix that can be tested — during /keel:cook and /keel:fix, or when the user mentions TDD, "viết test trước", unit tests. Covers how to write a test that fails for the right reason, minimal implementation, and test anti-patterns to avoid.
---

# TDD — red, green, refactor, one vertical slice at a time

## The loop
1. **Red.** Write one test for one behaviour. Run it. Watch it fail. Read the failure: it must fail because the behaviour is missing, not because of an import error, typo or fixture bug.
2. **Green.** Write the simplest code that makes it pass. Hard-coding is fine if the next test will force generality.
3. **Refactor.** Remove duplication, improve names — only while green. Re-run.
4. Repeat with the next behaviour. Thin vertical slices (input → output through the real seam) beat building layer by layer.

If code was written before its test: write the test, then temporarily revert or break the code and confirm the test fails. A test never seen failing proves nothing.

## Good tests
- Test behaviour through the public interface, not private helpers or call order.
- One reason to fail per test; the name says the behaviour (`test_rejects_expired_token`).
- Arrange-act-assert; real objects where cheap, fakes at true boundaries (network, clock, filesystem, external APIs).
- Assert on values that matter, including the error path and edge cases (empty, None, boundary, unicode, large).
- Deterministic: no sleeps, no real time, no order dependence. Wait on conditions, not durations.

## Anti-patterns (refuse these)
- Mocking the thing under test, or asserting only that a mock was called.
- Tautologies: the expected value computed by the same code being tested.
- Snapshot of everything with no idea which field matters.
- Changing the assertion to match a wrong output. If the test is wrong, say so explicitly and why.
- Skipping/xfail-ing a failing test to get green.

## Python projects
Prefer the project's runner: `uv run pytest path::test -x -q` (or what the repo's CI uses). Run the single test while iterating, the module's tests before ticking a task, the full suite before shipping.
