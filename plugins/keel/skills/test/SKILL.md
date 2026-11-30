---
name: test
description: Run the project's test suite and record the result as Keel evidence for the current commit. Use after implementing, before review or shipping, when the user says "chạy test", "run tests", "verify", or when the Keel ship gate reports missing or stale evidence. The ship gate checks this evidence on git push / MR / PR.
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
5. **On failure:** do not re-run hoping for green. Diagnose with the debug skill. A flaky test is a bug: note it in the plan Log.
6. Optional extra checks the project uses (lint, type check): run them too and report, e.g. `uv run ruff check .`, `uv run mypy`.

## Status
`keel evidence status` says whether evidence covers HEAD. Re-record after every new commit.

## Tell the truth
If you could not run something (no DB, no network, missing secret), say exactly what was not covered. Never write "all tests pass" without the run's output in this session.
