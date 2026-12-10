---
name: fix
description: Fast lane for a small change whose cause is known (about 1 file, under 30 lines): finds the spot, adds or finds a test, makes the change, runs it — no plan. Use for small edits such as changing a value, default, timeout, limit, message or flag ("đổi", "chỉnh", "tăng", "giảm", "sửa nhanh", "sửa nhỏ", "quick fix", "tweak").
---

# Fix — small change, same discipline

## Qualifies when
- the cause or the exact change is known,
- it touches ~1 file / <30 lines,
- no schema, API contract or migration change.
Otherwise: unknown cause → debug skill; bigger → plan skill. Say which and why.

## Steps
1. Make sure you are on a feature branch, not a protected one.
2. Write (or find) the test that shows the problem. Run it: it must fail.
3. Make the smallest change that fixes it. Run the test: it must pass.
4. `keel affected --run` (tests that reach the changed code), then the full suite with evidence via the test skill (`keel evidence record`). For a logic fix, `keel mutate --file <file>` shows whether the new test pins the boundary you fixed.
5. Report in three lines: what was wrong, what changed (file:line), what proves it.

Cannot run anything here? Hand over the test first with the failure it should show, then the change, then the command to run (tdd skill).

No test possible (pure config, docs, copy)? Say so and show the check you ran instead.
