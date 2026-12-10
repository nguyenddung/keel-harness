"""The `claude` that ccs starts when Keel launches through a ccs profile (`via: "ccs"`).

ccs strips any `--settings` the user passes and injects its own file (provider routing in `env`), so Keel cannot
hand its look to claude as an argument. `keel -P <ccs profile>` instead points `CCS_CLAUDE_PATH` at a launcher that
runs this script; ccs then calls it with the arguments meant for claude. It merges Keel's session settings (status
line, spinner, output style) under ccs's file, ccs winning on every key it sets, so routing is never changed, and runs
the real claude with the merged file.

The merged file holds ccs's `env`, which carries the proxy token: it is written mode 600 in Keel's state dir and
removed when claude exits. A subcommand (`ccs claude doctor`) carries no `--settings` and is passed through untouched.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

STALE_SECONDS = 24 * 3600


def _load(path: str | None) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def merge(keel: dict, ccs: dict) -> dict:
    """Keel's keys first, ccs's on top: ccs decides routing (`env`) and anything else it sets."""
    out = dict(keel)
    for key, value in ccs.items():
        if key == "env" and isinstance(value, dict) and isinstance(out.get("env"), dict):
            out["env"] = {**out["env"], **value}
        else:
            out[key] = value
    return out


def settings_index(args: list[str]) -> int | None:
    """Index of the value of the first `--settings` (either spelling), else None."""
    for i, a in enumerate(args):
        if a == "--settings" and i + 1 < len(args):
            return i + 1
        if a.startswith("--settings="):
            return i
    return None


def real_claude() -> str | None:
    me = {os.path.realpath(sys.argv[0]), os.path.realpath(os.environ.get("KEEL_CCS_LAUNCHER", "") or "/")}
    for cand in (os.environ.get("KEEL_REAL_CLAUDE"), shutil.which("claude")):
        if cand and os.path.realpath(cand) not in me and os.path.exists(cand):
            return cand
    return None


def sweep(folder: Path) -> None:
    """Remove merged files a killed session left behind (they hold a token)."""
    now = time.time()
    for f in folder.glob("ccs-settings-*.json"):
        try:
            if now - f.stat().st_mtime > STALE_SECONDS:
                f.unlink()
        except OSError:
            pass


def main(argv: list[str]) -> int:
    exe = real_claude()
    if not exe:
        sys.stderr.write("keel: không tìm thấy lệnh `claude` thật (đặt KEEL_REAL_CLAUDE)\n")
        return 127
    args = list(argv)
    idx = settings_index(args)
    merged_path: Path | None = None
    if idx is not None:
        keel = _load(os.environ.get("KEEL_CCS_SETTINGS"))
        is_eq = args[idx].startswith("--settings=")
        ccs = _load(args[idx].split("=", 1)[1] if is_eq else args[idx])
        folder = Path(os.environ.get("KEEL_CCS_STATE_DIR") or tempfile.gettempdir())
        folder.mkdir(parents=True, exist_ok=True)
        sweep(folder)
        fd, name = tempfile.mkstemp(prefix="ccs-settings-", suffix=".json", dir=str(folder))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:   # mkstemp creates it 0600
            json.dump(merge(keel, ccs), fh, ensure_ascii=False, indent=2)
        merged_path = Path(name)
        args[idx] = f"--settings={name}" if is_eq else name
    if merged_path is None:
        os.execv(exe, [exe, *args])
    # Run as a child so the token-bearing file can be removed afterwards. The terminal's
    # Ctrl+C reaches claude directly (same process group); this process only waits. SIGINT is
    # ignored only AFTER the spawn: an ignored signal is inherited across exec.
    old = signal.getsignal(signal.SIGINT)
    try:
        child = subprocess.Popen([exe, *args])
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        return child.wait()
    finally:
        signal.signal(signal.SIGINT, old)
        try:
            merged_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
