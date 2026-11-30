---
name: research
description: Investigate a technical question against primary sources (official docs, source code, changelogs, RFCs, the repo itself) and save a cited note. Use when choosing a library or API, checking how a dependency behaves, verifying a version-specific fact, or when the user says "research", "tìm hiểu", "tra cứu". Prefers reading code and official docs over blog posts.
---

# Research — answer with sources, save the note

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
Keep it short. Long dumps of pasted docs are not research. Run broad searches in a subagent and keep only the conclusions here.
