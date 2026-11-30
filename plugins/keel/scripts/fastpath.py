"""Import-free pre-filter for the Bash hook.

Claude Code starts a new Python process for every Bash call. Most commands
(ls, cat, uv run pytest, …) cannot trigger any Keel rule, so the hook checks the
raw payload with this module first and exits before importing json, shlex,
pathlib or subprocess. This module must stay free of imports.
"""


# Words whose presence makes a command worth parsing. A Bash command containing none
# of them (and no device redirect or fork bomb) cannot trigger any rule, so the hook
# answers it without importing anything else. Keep in sync with the check_* functions.
TRIGGER_WORDS = frozenset({
    "rm", "glab", "gh", "dd", "mkfs", "wipefs", "shred", "chmod", "chown",
    "keel", "curl", "wget",
    # 0.7.0: `find / -delete`; KEEL_GATE_MODE splits into KEEL GATE MODE (underscore breaks words).
    "delete", "KEEL",
})
# `git` alone is not enough: git status/log/diff/show are the most frequent commands
# and no rule looks at them. Only these subcommands have rules.
GIT_SUBCOMMANDS = frozenset({"push", "commit", "reset", "clean", "branch", "checkout", "restore",
                             "add"})
TRIGGER_SUBSTRINGS = ("/dev/", ":(){", ": (){")


def might_match(text: str) -> bool:
    """Cheap superset test: False means no rule can fire on this text.

    Works on a plain command or on the raw JSON payload: a backslash escape
    (\\n, \\t, \\", \\uXXXX) counts as a word break, so "a\\nrm -rf ~" still finds "rm".
    """
    if any(s in text for s in TRIGGER_SUBSTRINGS):
        return True
    words, start, i, n = [], -1, 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isalnum():
            if start < 0:
                start = i
            i += 1
            continue
        if start >= 0:
            words.append(text[start:i])
            start = -1
        if ch == "\\" and i + 1 < n:
            i += 6 if text[i + 1] == "u" else 2
        else:
            i += 1
    if start >= 0:
        words.append(text[start:])
    if any(w in TRIGGER_WORDS or w.startswith("mkfs") for w in words):
        return True
    return "git" in words and any(w in GIT_SUBCOMMANDS for w in words)
