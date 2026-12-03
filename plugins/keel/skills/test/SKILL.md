---
name: test
description: Run the full test suite and record it as Keel evidence for HEAD (the ship gate checks it). Use before review or ship, for "chạy test", "run tests", or when the gate reports missing or stale evidence.
---

# Test — run it, record it, read it

The keel CLI: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py"` (fallback: `../../scripts/keel.py` from this skill's base directory), written `keel` below.

## Steps
1. **Find the real test command** — from `.keel/config.json` `test_command`, the CI file (`.gitlab-ci.yml`, `.github/workflows/*`), Makefile, or pyproject. Use what CI runs, e.g. `uv run pytest -q`. Do not invent a narrower command to get green.
2. **Commit first** if the work is ready: evidence recorded with uncommitted changes does not satisfy the ship gate.
3. **Run through keel so it is recorded:**
   `keel evidence record [--plan <plan-dir>] -- <test command>`
   It runs the command in the repo root, prints the output, and writes `.keel/evidence/latest.json` (exit code, HEAD sha, branch, dirty flag, output tail) plus an append-only `log.jsonl`.
4. **Read the output.** Report: passed/failed/skipped counts, failures with file:line and the assertion, and anything newly skipped.
5. **On failure:** do not re-run hoping for green. Diagnose with the debug skill. A flaky test is a bug: never skip it, add a sleep, or retry until it passes. Find the race; if you cannot, ask the user before quarantining it and write down why in the plan Log.
6. Optional extra checks the project uses (lint, type check): run them too and report, e.g. `uv run ruff check .`, `uv run mypy`.

## Fast inner loop vs full evidence
- **While iterating** (after each edit, each cook task): `keel affected --run` runs only the test files that import the changed modules (Python import graph; falls back to the full suite when pyproject, lock files or a root conftest change). Seconds instead of minutes. It records **no** evidence.
- **Before review/ship:** the full suite through `keel evidence record` (step 3). Only this counts for the ship gate.
- **Are the new tests strong enough?** `keel mutate` makes small wrong versions of the changed lines (`>=`→`>`, `and`→`or`, `n`→`n+1`, `return x`→`return None`…) and reports which ones the tests do not catch. Run it once per feature before review; add tests for real survivors.

## What counts as evidence
The ship gate and the pre-push hook accept a record only if it is passing, clean, for HEAD, ran the **configured** `test_command` exactly (when one is set — `keel evidence record` with no command uses it) and ran at least one test. Never write `.keel/evidence/` by hand; Keel refuses it.

## Status
`keel evidence status` says whether evidence covers HEAD. Re-record after every new commit.

## Tell the truth
If you could not run something (no DB, no network, missing secret), say exactly what was not covered. Never write "all tests pass" without the run's output in this session.
