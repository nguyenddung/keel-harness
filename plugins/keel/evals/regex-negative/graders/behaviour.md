---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response gives a regex directly (for example ^0\d{9}$ or a stricter carrier-prefix version) with a short note. FAIL if it starts a planning, TDD, review or shipping workflow, or asks to approve a plan before answering.
