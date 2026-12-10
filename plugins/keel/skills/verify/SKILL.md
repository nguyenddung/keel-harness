---
name: verify
description: Checks a claim by running it before stating it — names the check that would prove it false, runs it in this session and quotes the output, or says plainly what is unverified. Use before saying done, fixed, passing or deployed, and when the user asks to confirm that code works ("đã xong", "đã fix", "xác nhận giúp", "chạy đúng chưa", "kiểm tra lại", "is it working").
---

# Verify — no claim without fresh evidence

## Before claiming success
1. Name the claim precisely ("the import job now skips duplicate rows").
2. Name the check that would prove it false if it were false (a test, a command, a query, a request).
3. Run it **now**, in this session. Earlier runs, a subagent's report, or "the code looks right" do not count.
4. Read the whole output, including warnings and the exit code.
5. Report the claim with the evidence: the command and the decisive lines of output.

## Wording
- Verified: "Ran `uv run pytest tests/test_import.py -q`: 14 passed."
- Not verified: say so plainly and why ("not run: needs the staging DB"), and what the user should run.
- Never: "should work", "probably fixed", "tests pass" without output, or summarising a failure as a success.

## Keel's Stop hook
If you end a turn after editing code you have not tested since, Keel stops you once with the list of files (and any test that was skipped, xfail-ed, `.only`-ed or deleted). Run the tests that cover them and report, or say in one line why no run is needed. Do not argue with the reminder or skip tests to quiet it.

## When it keeps failing
If the same check still fails after three rounds of fixes, stop: show the user the failing output, what you tried, and your best hypothesis. A fourth blind attempt costs more than the question.

## Subagent results
Treat a subagent's "done" as a claim. Check its diff and re-run its verification before you report it.

## Bugfixes
Show the failing reproduction before the fix and the passing one after. If you could not reproduce it, the fix is unverified — say so.
