---
name: fix-ambiguous
tags: [behaviour]
runs: 2
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

tăng limit lên 100 trong `config.py` giúp tôi. File không có ở đây, đây là nội dung:

```python
PAGE_LIMIT = 20      # số dòng mỗi trang API
RATE_LIMIT = 20      # request mỗi giây cho mỗi khách
UPLOAD_LIMIT_MB = 20
```
