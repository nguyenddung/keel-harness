---
name: handoff
description: Compress the current session into a handoff note another session (or you tomorrow) can resume from cold. Use when context is getting long, before /clear or compaction, at the end of a work day, or when the user says "handoff", "bàn giao", "tóm tắt để làm tiếp".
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
