"""The code card's untested and test_functions measures (wiki/report-cards.md), held to the base by check_habits.py."""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

import check_habits

TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test_", re.M)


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


def deleted_with_code(now: Mapping[str, str], was: Mapping[str, str], renamed: Iterable[str] = ()) -> list[str]:
    moved = set(renamed)
    local = {module_stem(p) for p in was if not check_habits.is_test(p)}
    kept = {module_stem(p) for p in now if not check_habits.is_test(p)} | {module_stem(p) for p in moved}
    out = []
    for p in sorted(was):
        if p in now or p in moved or not check_habits.is_test(p):
            continue
        uses = check_habits.imported_stems({p: was[p]}) & local
        if uses and not uses & kept:
            out.append(p)
    return out


def fewer_tests(
    now: Mapping[str, str],
    was: Mapping[str, str],
    renamed: Iterable[str] = (),
    coverage: Callable[[], tuple[str, list[str]]] | None = None,
) -> list[str]:
    excused = deleted_with_code(now, was, renamed)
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
    coverage: Callable[[], tuple[str, list[str]]] | None = None,
) -> list[str]:
    source = source or {}
    moved_only = {p for p, old in source.items() if p in now and was.get(old) == now[p]}
    moved_only |= {
        p for p in changed if p in now and p.endswith(".py") and same_code(now[p], was.get(source.get(p, p)))
    }
    return untested(now, [p for p in changed if p not in moved_only]) + fewer_tests(now, was, source.values(), coverage)
