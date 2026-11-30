"""Find high-confidence secrets in the lines a commit or push adds.

Only patterns with a distinctive prefix or shape are matched (private key blocks,
AWS / GitHub / GitLab / Slack / Anthropic / OpenAI / Google / Stripe keys), so a hit
is almost always a real credential. A leaked secret is the one mistake a push cannot
take back, which is why Keel refuses it even in gate_mode=warn.

Escape hatches: a line holding `keel:allow-secret` is skipped, values containing
EXAMPLE / example are skipped (documentation keys), and the user can always run the
command themselves with `! git commit …` (Claude's hooks do not see it; the git
pre-push hook still does).

The matched value is never printed or logged: findings carry file, line and kind only.
"""
from __future__ import annotations

import re
from pathlib import Path

import keel_lib as kl

PRAGMA = "keel:allow-secret"
PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("gitlab-token", re.compile(r"\bgl(?:pat|dt|ptt|rt)-[A-Za-z0-9_\-]{20,}")),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_\-]{20,}|\bsk-[A-Za-z0-9]{48}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("stripe-live-key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{24,}\b")),
]


def scan_line(text: str) -> list[str]:
    if PRAGMA in text:
        return []
    kinds = []
    for kind, rx in PATTERNS:
        m = rx.search(text)
        if m and "example" not in m.group(0).lower():
            kinds.append(kind)
    return kinds


def scan_diff(diff: str) -> list[dict]:
    """Findings ({file, line, kind}) in the added lines of a unified diff."""
    hits: list[dict] = []
    current, line_no = None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            current = path[2:] if path.startswith("b/") else (None if path == "/dev/null" else path)
            continue
        if raw.startswith("@@"):
            try:
                new = raw.split(" ")[2]  # +start,count
                line_no = int(new[1:].split(",")[0])
            except (IndexError, ValueError):
                line_no = 0
            continue
        if raw.startswith("+") and current:
            for kind in scan_line(raw[1:]):
                hits.append({"file": current, "line": line_no, "kind": kind})
            line_no += 1
        elif raw.startswith(" "):
            line_no += 1
    return hits


def _diff(root: Path, args: list[str]) -> str:
    return kl.git(["diff", "-U0", "--no-color", "--no-ext-diff", *args], root, timeout=10) or ""


def scan_commit(root: Path, commit_all: bool) -> list[dict]:
    """What `git commit` is about to record: the index, or every tracked change with -a."""
    return scan_diff(_diff(root, ["HEAD"] if commit_all else ["--cached"]))


def push_base(root: Path, local: str, remote: str | None = None) -> str | None:
    """Oldest commit already on the remote side: remote sha, upstream, or fork point."""
    if remote and kl.git(["cat-file", "-e", f"{remote}^{{commit}}"], root) is not None:
        return remote
    for ref in ("@{upstream}", "origin/HEAD", "origin/main", "origin/master", "origin/develop"):
        mb = kl.git(["merge-base", local, ref], root)
        if mb:
            return mb
    return None


def scan_range(root: Path, local: str, remote: str | None = None) -> list[dict]:
    """Secrets added by the commits a push would send (local not yet on the remote)."""
    base = push_base(root, local, remote)
    if base:
        return scan_diff(_diff(root, [base, local]))
    # nothing shared with a remote: every commit is new
    out = kl.git(["log", "-p", "-U0", "--no-color", "--format=", "-n", "50", local], root,
                 timeout=10) or ""
    return scan_diff(out)


def describe(hits: list[dict], limit: int = 5) -> str:
    shown = ", ".join(f"{h['file']}:{h['line']} ({h['kind']})" for h in hits[:limit])
    more = f" và {len(hits) - limit} chỗ khác" if len(hits) > limit else ""
    return shown + more
