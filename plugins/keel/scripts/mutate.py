"""keel mutate — do the tests notice when the code you just changed is wrong?

For each Python source line changed since the base, Keel makes one small wrong
version of the code (a mutant: `>=` → `>`, `and` → `or`, `True` → `False`,
`n` → `n + 1`, `+` → `-`, `return x` → `return None`, `not x` → `x`), runs only the
tests affected by that file, and records whether they failed (killed: good) or
still passed (survived: the tests do not pin that behaviour down).

The original file is backed up before each mutant and always restored; a backup
left by a crash is restored on the next run. Bytecode goes to a throwaway cache so
a mutant can never be served from a stale .pyc.
"""
from __future__ import annotations

import ast
import copy
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import affected as af
import keel_lib as kl

COMPARE_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt,
                ast.Gt: ast.LtE, ast.LtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
                ast.In: ast.NotIn, ast.NotIn: ast.In}
BINOP_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult,
              ast.FloorDiv: ast.Mult, ast.Mod: ast.Mult}
SYMBOL = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.GtE: ">=", ast.Gt: ">", ast.LtE: "<=",
          ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in", ast.Add: "+",
          ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.Mod: "%"}


def _points(tree: ast.AST, lines: set[int]) -> list[tuple[int, int, str]]:
    """(walk index, line, description) of every mutable node on a changed line."""
    out = []
    for i, node in enumerate(ast.walk(tree)):
        line = getattr(node, "lineno", None)
        if line not in lines:
            continue
        if isinstance(node, ast.Compare) and type(node.ops[0]) in COMPARE_SWAP:
            a, b = type(node.ops[0]), COMPARE_SWAP[type(node.ops[0])]
            out.append((i, line, f"{SYMBOL[a]} → {SYMBOL[b]}"))
        elif isinstance(node, ast.BoolOp):
            out.append((i, line, "and → or" if isinstance(node.op, ast.And) else "or → and"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append((i, line, "not x → x"))
        elif isinstance(node, ast.BinOp) and type(node.op) in BINOP_SWAP:
            a, b = type(node.op), BINOP_SWAP[type(node.op)]
            out.append((i, line, f"{SYMBOL[a]} → {SYMBOL[b]}"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            out.append((i, line, f"{node.value} → {not node.value}"))
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
            out.append((i, line, f"{node.value!r} → {node.value + 1!r}"))
        elif isinstance(node, ast.Return) and node.value is not None and \
                not (isinstance(node.value, ast.Constant) and node.value.value is None):
            out.append((i, line, "return x → return None"))
    return out


def _mutant_source(tree: ast.AST, index: int) -> str:
    tree = copy.deepcopy(tree)
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    for i, node in enumerate(ast.walk(tree)):
        if i != index:
            continue
        if isinstance(node, ast.Compare):
            node.ops[0] = COMPARE_SWAP[type(node.ops[0])]()
        elif isinstance(node, ast.BoolOp):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        elif isinstance(node, ast.UnaryOp):
            # replace `not x` by `x` in its parent
            parent = parents[id(node)]
            for field, value in ast.iter_fields(parent):
                if value is node:
                    setattr(parent, field, node.operand)
                elif isinstance(value, list):
                    setattr(parent, field, [node.operand if v is node else v for v in value])
        elif isinstance(node, ast.BinOp):
            node.op = BINOP_SWAP[type(node.op)]()
        elif isinstance(node, ast.Constant):
            node.value = (not node.value) if isinstance(node.value, bool) else node.value + 1
        elif isinstance(node, ast.Return):
            node.value = ast.Constant(None)
        break
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n"


def _backup_dir(root: Path) -> Path:
    return root / kl.KEEL_DIR / "cache" / "mutate-backup"


def restore_leftovers(root: Path) -> list[str]:
    """Put back any original saved by a run that crashed mid-mutation."""
    restored = []
    bdir = _backup_dir(root)
    if bdir.is_dir():
        for orig in bdir.rglob("*.orig"):
            rel = str(orig.relative_to(bdir))[: -len(".orig")]
            shutil.copy2(orig, root / rel)
            orig.unlink()
            restored.append(rel)
    return restored


def _run(cmd: str, root: Path, timeout: float, pycache: str) -> tuple[bool, float]:
    env = {**os.environ, "PYTHONPYCACHEPREFIX": pycache, "PYTHONDONTWRITEBYTECODE": "1"}
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True, text=True,
                              timeout=timeout, env=env)
        passed = proc.returncode == 0
    except subprocess.TimeoutExpired:
        passed = False  # a mutant that hangs the tests counts as caught
    return passed, time.time() - t0


def run(root: Path, base: str, max_mutants: int, timeout: float, files_filter: list[str] | None) -> dict:
    report = {"base": base, "restored": restore_leftovers(root), "files": [], "survived": [],
              "killed": 0, "total": 0, "score": None, "skipped": []}
    cfg = kl.load_config(root)
    test_command = cfg.get("test_command")
    lines_by_file = af.changed_lines(root, base)
    sources = {f: ls for f, ls in lines_by_file.items()
               if f.endswith(".py") and not af.is_test_file(f) and not f.endswith("conftest.py")
               and (root / f).exists() and (not files_filter or f in files_filter)}
    if not sources:
        report["note"] = "không có dòng Python (ngoài test) nào thay đổi so với base"
        return report

    plan = []  # (file, tree, index, line, desc, cmd)
    for f, lines in sorted(sources.items()):
        try:
            tree = ast.parse((root / f).read_text(encoding="utf-8"))
        except (SyntaxError, OSError) as exc:
            report["skipped"].append({"file": f, "reason": f"không parse được: {exc}"})
            continue
        sel = af.affected_tests(root, [f])
        tests = sel["tests"]
        cmd = af.selective_command(test_command, tests) if tests else None
        if not tests:
            report["skipped"].append({"file": f, "reason": "không test nào import file này"})
            continue
        if not cmd:
            report["skipped"].append({"file": f, "reason": "test_command không thu hẹp được (cần pytest/unittest)"})
            continue
        for index, line, desc in _points(tree, lines):
            plan.append((f, tree, index, line, desc, cmd))

    if len(plan) > max_mutants:  # spread the budget evenly across the change
        step = len(plan) / max_mutants
        plan = [plan[int(i * step)] for i in range(max_mutants)]

    bdir = _backup_dir(root)
    with tempfile.TemporaryDirectory(prefix="keel-pyc-") as pyc:
        baseline_ok = {}
        for f, tree, index, line, desc, cmd in plan:
            if cmd not in baseline_ok:
                baseline_ok[cmd] = _run(cmd, root, timeout * 3, pyc)[0]
            if not baseline_ok[cmd]:
                report["skipped"].append({"file": f, "reason": f"test đang fail sẵn: {cmd}"})
                continue
            target = root / f
            backup = bdir / (f + ".orig")
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
            try:
                target.write_text(_mutant_source(tree, index), encoding="utf-8")
                passed, secs = _run(cmd, root, timeout, pyc)
            finally:
                shutil.copy2(backup, target)
                backup.unlink()
            report["total"] += 1
            if passed:
                report["survived"].append({"file": f, "line": line, "mutation": desc})
            else:
                report["killed"] += 1
        report["files"] = sorted({p[0] for p in plan})
    report["score"] = round(report["killed"] / report["total"], 2) if report["total"] else None
    kl.audit_write({"event": "mutate", "cwd": str(root), "total": report["total"],
                    "killed": report["killed"]}, cfg)
    return report
