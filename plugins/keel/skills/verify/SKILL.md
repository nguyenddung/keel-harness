---
name: verify
description: Evidence before claims. Use before saying anything is done, fixed, working, passing, or deployed — at the end of every task, fix, or subagent result — and whenever about to write "should work", "đã xong", "đã fix". Requires running the check in this session and quoting its result.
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

## Subagent results
Treat a subagent's "done" as a claim. Check its diff and re-run its verification before you report it.

## Bugfixes
Show the failing reproduction before the fix and the passing one after. If you could not reproduce it, the fix is unverified — say so.
