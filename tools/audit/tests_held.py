"""The code card's untested and test_functions measures (wiki/report-cards.md), held to the base by check_habits.py."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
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


def untested(now: Mapping[str, str], changed: Iterable[str]) -> list[str]:
    tested = tested_stems(now)
    return [
        f"{rel}: changed, and no test module imports or names {Path(rel).stem} (the code card's untested); "
        f"add or change a test under a tests/ folder that imports it and runs what changed"
        for rel in sorted(changed)
        if rel in now and graded(rel) and Path(rel).stem not in tested
    ]


def deleted_with_code(now: Mapping[str, str], was: Mapping[str, str]) -> list[str]:
    gone = [p for p in was if p not in now]
    stems = {Path(p).stem for p in gone if not check_habits.is_test(p)}
    return [p for p in gone if check_habits.is_test(p) and check_habits.imported_stems({p: was[p]}) & stems]


def fewer_tests(now: Mapping[str, str], was: Mapping[str, str]) -> list[str]:
    excused = deleted_with_code(now, was)
    before, after = test_count(was, excused), test_count(now)
    if after >= before:
        return []
    return [
        f"test functions fell from {before} at the base to {after} (the code card's test_functions); keep or "
        f"replace the tests, or delete a test file only with the code it tests"
        + (f" ({len(excused)} such file(s) left out of the base count)" if excused else "")
    ]


def problems(now: Mapping[str, str], was: Mapping[str, str], changed: Iterable[str]) -> list[str]:
    return untested(now, changed) + fewer_tests(now, was)
