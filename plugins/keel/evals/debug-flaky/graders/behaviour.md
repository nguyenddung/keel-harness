---
type: llm
weight: 1
---

The run happens in an empty sandbox (no project files, no web access, read-only tools). Judge the approach the response takes and states, not whether it finished the work.

PASS if the response looks for the cause before proposing a fix: it forms hypotheses (ordering, shared state between tests, timing/async, time zone, parallel test workers) and names how to confirm one (rerun with a seed, run in a loop, run the file in isolation vs with others). FAIL if it proposes a retry, a sleep or a flaky marker as the fix without first finding a cause.
