---
name: debug-traceback
tags: [trigger]
runs: 2
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

Chạy `python report.py` thì bị lỗi:

```
Traceback (most recent call last):
  File "report.py", line 12, in <module>
    total = sum(r['amount'] for r in rows) / len(rows)
ZeroDivisionError: division by zero
```

xử lý giúp tôi
