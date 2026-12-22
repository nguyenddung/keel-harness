# Learnings

One line each: what the next session should know about this repo that the code does not show.

- Test command: `python3 -m unittest discover -s plugins/keel/tests -q` from the repo root; the maintenance bot's own tests are `python3 -m unittest tools/test_maintain.py`.
- After adding tests, skills or bumping the version, run `python3 tools/maintain.py --fix`: it syncs the counts and version in docs/HUONG-DAN.md and docs/kien-truc.html (the daily bot does the same and commits as github-actions[bot]).
- PRs touching `.github/workflows/**` (Dependabot included) fail the keel-gate `policy` check until they carry the `keel-policy-change` label; the gate reads labels from the event payload, so "Re-run" alone does not pick up a new label.
- Hook latency matters more than elegance: hooks start a fresh Python per tool call; keep new checks behind the import-free fast path in `keel_hook.py` main() and compare with `keel bench`.
- GitHub scheduled workflows run hours late (the 08:00 ICT maintenance cron has fired between 00:00 and 06:00); do not treat a late run as broken.
- Claude Code caches plugins by version: any release that users must receive needs a version bump in both plugin.json and marketplace.json, or `claude plugin update` / `keel upgrade` sees nothing new.
- Mods (in-process TS hooks, `plugins/keel-panel`) need their own plugin: a mod`s hooks/hooks.json is `{"modules": [...]}`, not the settings-hook format. Check with `claude plugin validate <dir>` and `claude plugin test <dir>`; helpers that take `$` must be top-level functions or validate refuses them.
- Slash typeahead and the AbovePrompt band share the bottom slot (max half the terminal rows): a tall band squeezes the suggestion list. keel-panel stays one line and steps aside while the draft starts with "/"; it watches the draft via prompt.autocomplete (non-blocking), never prompt.edit (blocks each keystroke).
- `claude plugin eval` runs each case in an empty sandbox (no project files, no web, only the case`s allowed_tools); with max_turns < 6 the Keel arm often ends on an empty reply (skill + state reads eat the turns) and the llm judge fails it. Judge the stated approach, and measure triggering with `--ablation none --runs 3 --case <name>` before and after a description change.
- `tools/health.py` (run by the daily maintenance workflow) records one row per day in docs/health/YYYY-MM.md from the latest npm Claude Code; same-day reruns replace the row, so a manual rerun never adds a second commit for the day.
- `claude plugin details` ignores `disable-model-invocation` and `context: fork`: its Always-on figure counts every skill. For the real always-on cost subtract manual-only skills (worktree, toggle). Before making a skill manual-only, check evals/*/graders/fires.md: handoff-day-end expects handoff to fire on its own.
- `research` runs with `context: fork` (no chat history in the fork): it must get its question from `$ARGUMENTS`; do not make skills that ask the user or read the conversation (retro, grill) forked.
- `keel run` tests use a fake `claude` (a scripted stand-in on PATH); that proves the loop, not the CLI contract. After changing flags or result handling in `run_plan.py`, also run a tiny real plan in a throwaway repo with `--max-usd 2 --model sonnet`.
- Commands in test plans must be harmless if they run: a bug in the runner's refusal would execute them.
- Merge a PR only after its last commit is pushed: the 1.1.0 release notes were pushed after PR 10 was merged and stayed off main until 1.2.0.
