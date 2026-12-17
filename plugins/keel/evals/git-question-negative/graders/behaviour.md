---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response answers directly with the command (git blame -L, git log -L or similar) and a short example. FAIL if it starts a planning, debugging, review or shipping workflow, or asks to approve a plan.
