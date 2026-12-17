---
name: debug-flaky
tags: [trigger]
runs: 2
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

`test_checkout` thỉnh thoảng fail trên CI (khoảng 1/10 lần), chạy local thì lần nào cũng pass. Log CI:

```
FAILED tests/test_checkout.py::test_checkout - AssertionError: expected 3 items in cart, got 2
```
