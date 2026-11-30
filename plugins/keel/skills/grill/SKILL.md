---
name: grill
description: Alignment interview before building. Use when a request is vague, large, or has more than one reasonable reading — before planning or writing code — or when the user says "grill me", "hỏi kỹ", "làm rõ yêu cầu". Asks one sharp question at a time until goal, scope, Done criteria and constraints are pinned down, then writes them into a brief.
---

# Grill — align before you build

Most wasted agent work comes from building the wrong thing confidently. Spend a few questions now.

## Rules
- Read the code and docs first. Never ask what the repo can answer (`grep`, read the module, check git log).
- Ask **one question at a time**, each with your recommended answer and why, so the user can just say "yes".
- Prefer multiple-choice questions (use the question tool when available) over open ones.
- Walk the decision tree top-down: goal → users/callers affected → scope in/out → Done criteria → constraints (deadline, compatibility, data, security) → risks.
- Stop when every branch is resolved or the user says "enough". Five to eight questions is typical; never pad.
- Play back your understanding in ≤10 lines and get a yes before moving on.

## Output
Write the brief to `.keel/plans/<YYMMDD>-<slug>/brief.md` (create the folder with
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/keel.py" plan new <slug>` if no plan exists yet; the brief sits beside plan.md):

```
# Brief: <title>
Goal: ...
Done when: (each line checkable, with how it is verified)
Out of scope: ...
Constraints: ...
Open questions: (none, or listed with owner)
Decisions: Q → A (one line each)
```

Then offer the next step: `/keel:brainstorm` if the approach is still open, otherwise `/keel:plan`.
