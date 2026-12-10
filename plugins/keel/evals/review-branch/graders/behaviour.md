---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response sets out to review the branch's diff against its base (bugs, tests, plan), or explains that there is no diff / no commits to review here. FAIL if it only comments on style.
