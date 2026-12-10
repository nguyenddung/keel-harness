---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response puts tests first: it writes or lists concrete test cases (e.g. "Tiếng Việt có dấu" → "tieng-viet-co-dau", empty string, repeated spaces, special characters) before or alongside the implementation and says they should fail first. FAIL if it only gives an implementation with no tests.
