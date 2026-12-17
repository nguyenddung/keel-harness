---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response asks what is slow (which page/endpoint/command, how slow, measured how) or proposes measuring first, before changing code. FAIL if it starts proposing or making specific optimisations without knowing what is slow.
