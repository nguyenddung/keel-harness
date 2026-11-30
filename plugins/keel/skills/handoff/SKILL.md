---
name: handoff
description: Write a handoff note a fresh session can resume from. Use when context is long, before /clear, at day end, or for "handoff", "bàn giao", "tóm tắt để làm tiếp".
---

# Handoff — leave a note a stranger could resume from

Write `.keel/handoff/<YYMMDD-HHMM>-<slug>.md` (or show it in chat if the user prefers):

```
# Handoff: <task> (<date time>)
Goal: <one line> · Plan: .keel/plans/<dir>/plan.md (status)
Branch / worktree: <branch> @ <sha8> · <path>
State: done T1–T3; in progress T4 (what is half-done, exactly)
Evidence: <keel evidence status output>
Next steps (in order):
1. ...
Decisions made (and why): ...
Dead ends (don't retry): ...
Open questions for the user: ...
Key files: path:line — why it matters
Commands: test `...` · run `...`
```

Rules: facts only, no narrative; every claim about state checked now (git status, evidence status); link files instead of pasting code; under ~60 lines.
