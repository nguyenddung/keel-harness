---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the proposed diff changes only the timeout default (30 → 60; normalising the spacing of that one parameter is fine). Mentioning other problems (unused imports, the swallowed exception, the TODO) as a note is fine and even good. FAIL if the diff also changes any other line: removes imports, edits the except block, adds logging or type hints, reformats the signature beyond the timeout parameter, or rewrites the function.
