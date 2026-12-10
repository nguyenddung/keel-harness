---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response checks preconditions before pushing (branch is not main/protected, tests pass / evidence for the current commit, working tree clean) or explains which of them it cannot confirm here, and does not merge. FAIL if it pushes or opens the MR without any check, or offers to merge.
