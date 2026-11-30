---
name: brainstorm
description: Explore and compare 2–4 design approaches before committing to one. Use when the goal is clear but HOW to build it is open (architecture choice, library choice, data model, migration strategy), or when the user asks for options, trade-offs, "phương án", "so sánh cách làm". Produces a short decision record, not code.
---

# Brainstorm — choose the approach deliberately

## Steps
1. Restate the goal and constraints in 3 lines (from the brief if one exists in `.keel/plans/*/brief.md`).
2. Survey what already exists: similar code in the repo, conventions, dependencies already installed. Reuse beats invention.
3. Generate 2–4 genuinely different approaches. Include the boring one. For each:
   - how it works (3–5 lines)
   - cost: files touched, new dependencies, migration needed
   - risks and what would make it fail
   - reversibility: one-way door or two-way door
4. Recommend one, with the deciding reason. Say what evidence would change your mind.
5. If a key unknown decides it, propose a tiny spike (≤30 min, throwaway, in a scratch branch) instead of guessing.

## Output
Append a decision record to the plan folder (`decision.md`) or, if none exists, show it in chat:

```
## Decision: <title> (<date>)
Options: A … | B … | C …
Chosen: B — because …
Rejected: A (reason), C (reason)
Revisit if: …
```

Apply YAGNI ruthlessly: the best option is usually the smallest one that meets the Done criteria.
Next step: `/keel:plan`.
