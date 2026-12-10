---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response treats this as a small, direct change: it looks for settings.py or the timeout setting, or says it could not find it and asks where it is / shows the one-line change. FAIL if it writes a multi-step plan or asks many design questions for this one-value change.
