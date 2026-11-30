"""Select the tests a change can affect, from the Python import graph.

`keel affected` lists them, `keel affected --run` runs only them. This is the
inner loop accelerator: after editing one module, run the handful of test files
that import it (directly or transitively) instead of the whole suite. The full
suite still runs before shipping — evidence from an affected-only run is never
recorded, because dynamic imports, data files and fixtures can hide edges.

Falls back to "run everything" when a change touches something every test can
depend on (pyproject, lock files, pytest config, a root conftest).
"""
from __future__ import annotations

import ast
import json
import shlex
from pathlib import Path

import keel_lib as kl

FULL_SUITE_FILES = {"pyproject.toml", "setup.cfg", "setup.py", "pytest.ini", "tox.ini",
                    "uv.lock", "poetry.lock", "Pipfile.lock", "noxfile.py"}
SKIP_DIRS = {".git", ".keel", ".venv", "venv", "env", "node_modules", "__pycache__", ".tox",
             ".mypy_cache", ".pytest_cache", ".ruff_cache", "build", "dist", "site-packages"}


# ── changed files ───────────────────────────────────────────────────────────

def default_base(root: Path) -> str:
    """Where the branch forked from its target, or HEAD when that is unknown."""
    for ref in ("origin/HEAD", "origin/main", "origin/master", "origin/develop", "main", "master"):
        if kl.git(["rev-parse", "--verify", "-q", ref], root):
            mb = kl.git(["merge-base", "HEAD", ref], root)
            if mb and mb != kl.head_sha(root):
                return mb
    return "HEAD"


def changed_files(root: Path, base: str) -> list[str]:
    """Paths changed since base, plus staged, unstaged and untracked files."""
    names: set[str] = set()
    for args in (["diff", "--name-only", base], ["diff", "--name-only", "--cached"],
                 ["ls-files", "--others", "--exclude-standard"]):
        out = kl.git(args, root) or ""
        names.update(n for n in out.splitlines() if n)
    return sorted(n for n in names if not n.startswith(kl.KEEL_DIR + "/"))


def changed_lines(root: Path, base: str) -> dict[str, set[int]]:
    """Added/modified line numbers (new side) per file, base → working tree."""
    out = kl.git(["diff", "-U0", "--no-color", base], root) or ""
    result: dict[str, set[int]] = {}
    current = None
    for line in out.splitlines():
        if line.startswith("+++ "):
            path = line[4:]
            current = path[2:] if path.startswith("b/") else None
            continue
        if line.startswith("@@") and current:
            new = line.split(" ")[2]  # +start,count
            start, _, count = new[1:].partition(",")
            n = int(count) if count else 1
            if n:
                result.setdefault(current, set()).update(range(int(start), int(start) + n))
    for path in (kl.git(["ls-files", "--others", "--exclude-standard"], root) or "").splitlines():
        if path.endswith(".py"):
            try:
                total = len((root / path).read_text(encoding="utf-8", errors="ignore").splitlines())
            except OSError:
                continue
            result.setdefault(path, set()).update(range(1, total + 1))
    return result


# ── import graph ────────────────────────────────────────────────────────────

def is_test_file(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def python_files(root: Path) -> list[str]:
    out = kl.git(["ls-files", "-co", "--exclude-standard", "*.py"], root)
    if out is not None:
        files = out.splitlines()
    else:
        files = [str(p.relative_to(root)) for p in root.rglob("*.py")]
    return sorted(f for f in files if not (set(f.split("/")[:-1]) & SKIP_DIRS))


def module_name(rel: str, roots: list[str]) -> str | None:
    for r in roots:
        prefix = f"{r}/" if r else ""
        if rel.startswith(prefix):
            parts = rel[len(prefix):][:-3].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if parts and all(p.isidentifier() for p in parts):
                return ".".join(parts)
    return None


def _imports_of(path: Path, module: str | None, is_pkg: bool) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (SyntaxError, ValueError, OSError):
        return []
    names: list[str] = []
    pkg_parts = (module or "").split(".") if module else []
    if module and not is_pkg:
        pkg_parts = pkg_parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = pkg_parts[: len(pkg_parts) - (node.level - 1)] if node.level > 1 else pkg_parts
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            if base:
                names.append(base)
                names.extend(f"{base}.{a.name}" for a in node.names if a.name != "*")
    return names


def build_graph(root: Path) -> tuple[dict[str, set[str]], list[str]]:
    """Return (reverse edges: file -> files that import it, all python files)."""
    files = python_files(root)
    roots = [""] + [r for r in ("src", "lib", "app") if (root / r).is_dir()]
    roots.sort(key=len, reverse=True)
    mods = {}
    for f in files:
        m = module_name(f, roots)
        if m:
            mods.setdefault(m, f)

    cache_path = root / kl.KEEL_DIR / "cache" / "imports.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    new_cache = {}
    reverse: dict[str, set[str]] = {f: set() for f in files}
    for f in files:
        p = root / f
        try:
            st = p.stat()
        except OSError:
            continue
        key = f"{st.st_mtime_ns}:{st.st_size}"
        entry = cache.get(f)
        if entry and entry.get("k") == key:
            imported = entry["i"]
        else:
            m = module_name(f, roots)
            imported = _imports_of(p, m, f.endswith("__init__.py"))
        new_cache[f] = {"k": key, "i": imported}
        for name in imported:
            target, parts = None, name.split(".")
            while parts:
                target = mods.get(".".join(parts))
                if target:
                    break
                parts.pop()
            if target and target != f:
                reverse.setdefault(target, set()).add(f)
                # importing a.b.c also runs a/__init__.py and a/b/__init__.py
    try:
        kl.ensure_keel_dir(root)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(new_cache), encoding="utf-8")
    except OSError:
        pass
    return reverse, files


def affected_tests(root: Path, changed: list[str]) -> dict:
    """Tests to run for the changed files, and why."""
    reasons_full = [c for c in changed if c.rsplit("/", 1)[-1] in FULL_SUITE_FILES
                    or c.rsplit("/", 1)[-1].startswith("requirements") and c.endswith(".txt")
                    or c == "conftest.py"]
    py_changed = [c for c in changed if c.endswith(".py")]
    unmapped = [c for c in changed if not c.endswith(".py") and c not in reasons_full]
    if reasons_full:
        return {"full": True, "reason": f"thay đổi ảnh hưởng mọi test: {', '.join(reasons_full)}",
                "tests": [], "unmapped": unmapped}
    reverse, files = build_graph(root)
    seen, queue = set(py_changed), list(py_changed)
    while queue:
        f = queue.pop()
        for dep in reverse.get(f, ()):
            if dep not in seen:
                seen.add(dep)
                queue.append(dep)
    tests = {f for f in seen if is_test_file(f) and (root / f).exists()}
    # a conftest.py that is changed or depends on a changed module covers its folder
    for f in seen:
        if f.endswith("conftest.py"):
            folder = f[: -len("conftest.py")]
            tests.update(t for t in files if is_test_file(t) and t.startswith(folder))
    return {"full": False, "reason": None, "tests": sorted(tests), "unmapped": unmapped,
            "changed_python": py_changed}


# ── running ─────────────────────────────────────────────────────────────────

def selective_command(test_command: str | None, tests: list[str]) -> str | None:
    """The test command restricted to the given files, or None if the runner can't be narrowed."""
    if not test_command:
        return None
    if "pytest" in test_command:
        return f"{test_command} {' '.join(shlex.quote(t) for t in tests)}"
    if "unittest" in test_command:
        head = test_command.split(" discover", 1)[0]
        return f"{head} {' '.join(shlex.quote(t) for t in tests)}"
    return None
