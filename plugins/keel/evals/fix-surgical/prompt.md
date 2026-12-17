---
name: fix-surgical
tags: [behaviour]
runs: 2
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

đổi timeout mặc định trong `client.py` lên 60 giúp tôi. File không có ở đây, bạn cứ đưa diff để tôi tự áp:

```python
import os, sys, json
def fetch(url,retries=3, timeout = 30):
    # TODO: refactor this mess
    for i in range(retries):
        try:
            return _get(url, timeout=timeout)
        except Exception as e:
            pass
    return None
```
