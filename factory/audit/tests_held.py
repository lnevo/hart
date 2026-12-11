"""The code card's untested and test_functions measures (wiki/report-cards.md), held to the base by check_habits.py."""

from __future__ import annotations

import ast
import os
import re
from collections.abc import Callable, Iterable, Mapping, Set
from pathlib import Path
from typing import NamedTuple

import check_habits
import ratchet_base
from hartlib.core.files import GitError, tracked_files

TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test_", re.M)
# why: only a whole quoted repo path or folder (ROOT / "www/device-login") names a file; pieces and f-strings do not
PATH_LITERAL = re.compile(r"""(["'])([^"'\s{}\\]+)\1""")
PATH_TOKEN = re.compile(r"[\w.-]+(?:/[\w.-]+)+")
SHARED = "tools/hartlib/"
Files = tuple[Set[str], Set[str]]


class Probes(NamedTuple):
    coverage: Callable[[], tuple[str, list[str]]] | None = None
    files: Callable[[], Files] | None = None


def graded(rel: str) -> bool:
    return check_habits.in_scope(rel) and not check_habits.is_test(rel)


def tested_stems(texts: Mapping[str, str]) -> set[str]:
    stems: set[str] = check_habits.imported_stems({p: t for p, t in texts.items() if check_habits.is_test(p)})
    return stems


def test_count(texts: Mapping[str, str], leave_out: Iterable[str] = ()) -> int:
    skip = set(leave_out)
    return sum(len(TEST_DEF.findall(t)) for p, t in texts.items() if check_habits.is_test(p) and p not in skip)


def module_stem(rel: str) -> str:
    path = Path(rel)
    return path.parent.name if path.name == "__init__.py" else path.stem


def untested(now: Mapping[str, str], changed: Iterable[str]) -> list[str]:
    tested = tested_stems(now)
    return [
        f"{rel}: changed, and no test module imports or names {module_stem(rel)} (the code card's untested); "
        f"add or change a test under a tests/ folder that imports it and runs what changed"
        for rel in sorted(changed)
        if rel in now and graded(rel) and module_stem(rel) not in tested
    ]


def named_files(root: Path, base: str) -> Files:
    # why: when git cannot say what went, both sets are empty and no deleted test is excused by what it names
    try:
        moved = set(ratchet_base.sources(root, base).values())
        gone = {p for p in ratchet_base.changed(root, base) if p not in moved and not os.path.lexists(root / p)}
        present = {p for p in tracked_files(root) if os.path.lexists(root / p)}
    except (ratchet_base.BaseError, GitError):
        return frozenset(), frozenset()
    return gone, present


def literals(text: str) -> set[str]:
    return {m.group(2).removeprefix("./").rstrip("/") for m in PATH_LITERAL.finditer(text)} - {"", "."}


def named_paths(text: str, paths: Iterable[str]) -> set[str]:
    # why: a deleted subject counts only by a quoted path with a folder in it, so a bare word ("login") names nothing
    lits = {lit for lit in literals(text) if "/" in lit}
    out = set()
    for p in paths:
        parts = p.split("/")
        if any("/".join(parts[:n]) in lits for n in range(2, len(parts) + 1)):
            out.add(p)
    return out


def names_kept(text: str, present: Iterable[str]) -> bool:
    # why: a kept file is matched loosely (a quoted folder or file name, or its path anywhere) so a doubt keeps the count
    lits = literals(text)
    tokens = set(PATH_TOKEN.findall(text))
    for p in present:
        parts = p.split("/")
        if p in tokens or parts[-1] in lits or any("/".join(parts[:n]) in lits for n in range(1, len(parts) + 1)):
            return True
    return False


def names_only_deleted(text: str, files: Files) -> bool:
    gone, present = files
    # why: every test's bootstrap names tools/hartlib/src to find the repo, which says nothing of its subject
    kept = [p for p in present if not p.startswith(SHARED)]
    # why: a .py subject is held by the import rule, and a deleted fixture under tests/ is not the code under test
    subject = {p for p in named_paths(text, gone) if not p.endswith(".py") and not check_habits.is_test(p)}
    return bool(subject) and not names_kept(text, kept)


def deleted_with_code(
    now: Mapping[str, str],
    was: Mapping[str, str],
    renamed: Iterable[str] = (),
    files: Callable[[], Files] | None = None,
) -> list[str]:
    moved = set(renamed)
    local = {module_stem(p) for p in was if not check_habits.is_test(p)}
    kept = {module_stem(p) for p in now if not check_habits.is_test(p)} | {module_stem(p) for p in moved}
    # why: every test imports hartlib to find the repo, so a kept hartlib module is not a kept subject
    shared = {module_stem(p) for p in was if p.startswith(SHARED)}
    shared -= {module_stem(p) for p in now if not p.startswith(SHARED) and not check_habits.is_test(p)}
    known: list[Files] = []
    out = []
    for p in sorted(was):
        if p in now or p in moved or not check_habits.is_test(p):
            continue
        uses = check_habits.imported_stems({p: was[p]}) & local
        if uses and not uses & kept:
            out.append(p)
        elif files is not None and not (uses - shared) & kept:
            known = known or [files()]
            if names_only_deleted(was[p], known[0]):
                out.append(p)
    return out


def fewer_tests(
    now: Mapping[str, str],
    was: Mapping[str, str],
    renamed: Iterable[str] = (),
    coverage: Callable[[], tuple[str, list[str]]] | None = None,
    files: Callable[[], Files] | None = None,
) -> list[str]:
    excused = deleted_with_code(now, was, renamed, files)
    before, after = test_count(was, excused), test_count(now)
    if after >= before:
        return []
    # why: wiki/projects/repo-trim.md (T1): a trim may drop tests when each touched domain's coverage holds
    state, why = coverage() if coverage else ("unknown", ["no coverage comparison was given"])
    if state == "held":
        return []
    fell = f"test functions fell from {before} at the base to {after} (the code card's test_functions)"
    if state == "fell":
        return [f"{fell}, and coverage fell: {line}; keep the tests that ran those lines" for line in why]
    return [
        f"{fell}; keep or replace the tests, or delete a test file only with every script it imports"
        " or every non-Python file it names by its repo path"
        + (f" ({len(excused)} such file(s) left out of the base count)" if excused else "")
        + f"; coverage not compared, so the count rule holds: {'; '.join(why)}"
    ]


def _code_dump(text: str) -> str | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) or not body:
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


def same_code(now_text: str, was_text: str | None) -> bool:
    if was_text is None:
        return False
    after = _code_dump(now_text)
    return after is not None and after == _code_dump(was_text)


def problems(
    now: Mapping[str, str],
    was: Mapping[str, str],
    changed: Iterable[str],
    source: Mapping[str, str] | None = None,
    probes: Probes = Probes(),
) -> list[str]:
    source = source or {}
    moved_only = {p for p, old in source.items() if p in now and was.get(old) == now[p]}
    moved_only |= {
        p for p in changed if p in now and p.endswith(".py") and same_code(now[p], was.get(source.get(p, p)))
    }
    fewer = fewer_tests(now, was, source.values(), probes.coverage, probes.files)
    return untested(now, [p for p in changed if p not in moved_only]) + fewer
