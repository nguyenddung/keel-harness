---
name: research
context: fork
description: Answer a technical question from primary sources (docs, source, changelogs) and save a cited note. Use when choosing a library or API, checking dependency behaviour or versions, or for "research", "tìm hiểu", "tra cứu".
---

# Research — answer with sources, save the note

You run in a forked context: the conversation is not visible, so work from this question and return only the answer, the note path and caveats.

Question: $ARGUMENTS

## Steps
1. Write the question in one sentence, and what decision it feeds.
2. Look locally first: the repo, installed package source (`uv pip show -f <pkg>`, site-packages), lock files for the exact version in use.
3. Then primary sources: official docs for that version, the project's source/changelog/issues. Blogs and forums only to find leads, then confirm at the source.
4. Run a tiny experiment when cheap (a 10-line script in a scratch dir) — observed behaviour beats documentation.
5. Note conflicts between sources and which one wins (newer, closer to the code).

## Output
Save `.keel/research/<YYMMDD>-<slug>.md`:
```
# <question>
Answer: <2–5 lines, version-specific>
Evidence: - <claim> — <source link or path:line> (accessed <date>)
Experiment: <command + result>, if any
Caveats / unknowns: ...
Implication for us: ...
```
Keep it short. Long dumps of pasted docs are not research. Fetch independent sources in parallel (several calls in one message) and keep only the conclusions here.
