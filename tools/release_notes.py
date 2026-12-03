"""Release notes for one Keel version, taken from the README's "**Mới ở x.y.z…**" section.

Used by .github/workflows/release.yml when a `v*` tag is pushed:
    python3 tools/release_notes.py 1.0.0 > notes.md
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FOOTER = """## Cài / cập nhật

Đã cài Keel:

```bash
keel upgrade
```

Chưa cài:

```bash
claude plugin marketplace add git@github.com:nguyenddung/keel-harness.git
claude plugin install keel@keel
claude plugin install keel-panel@keel   # tuỳ chọn: bảng plan phía trên ô nhập
```

Rồi mở phiên Claude Code mới hoặc gõ `/reload-plugins`. Hướng dẫn đầy đủ: `docs/HUONG-DAN.md`.
"""


def section(readme: str, version: str) -> list[str]:
    lines = readme.splitlines()
    head = f"**Mới ở {version}"
    for i, line in enumerate(lines):
        if not line.startswith(head) or line[len(head):len(head) + 1] not in (":", " ", "*"):
            continue
        out = [line]
        for nxt in lines[i + 1:]:
            if nxt.startswith("**Mới ở") or nxt.startswith("## "):
                break
            if nxt.strip() and not nxt.startswith(("- ", "  ")) and out[-1].strip() == "":
                break  # a new paragraph after the list: not part of this version's notes
            out.append(nxt)
        while out and not out[-1].strip():
            out.pop()
        return out
    return []


def notes(readme: str, version: str) -> str:
    body = section(readme, version)
    if body:
        first = body[0].split(":**", 1)
        body[0] = first[1].strip() if len(first) == 2 else ""
        text = "\n".join(line for line in body).strip()
    else:
        text = f"Keel {version}. Xem README để biết thay đổi."
    return f"{text}\n\n{FOOTER}"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: release_notes.py <version>", file=sys.stderr)
        return 2
    sys.stdout.write(notes((ROOT / "README.md").read_text(encoding="utf-8"), argv[1].lstrip("v")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
