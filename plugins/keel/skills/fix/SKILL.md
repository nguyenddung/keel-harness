---
name: fix
description: Fast lane for a small, well-understood change or bugfix (about one file, under ~30 lines, cause already known) — skips the full plan but keeps test-first and evidence. Use when the user says "fix nhanh", "sửa nhỏ", "quick fix", or asks for a small tweak. Escalates to /keel:debug if the cause is unknown or to /keel:plan if it grows.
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

No test possible (pure config, docs, copy)? Say so and show the check you ran instead.
