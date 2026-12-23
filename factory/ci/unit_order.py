#!/usr/bin/env hart-python
"""`python -m unittest` with the tests in a seeded shuffled order: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import os
import random
import shlex
import sys
import unittest
from collections.abc import Iterator, Sequence

USAGE = "usage: unit_order.py --seed N [python -m unittest arguments]"
ME = "factory/ci/unit_order.py"


def each_test(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from each_test(item)
        else:
            yield item


def shuffled(suite: unittest.TestSuite, seed: int) -> unittest.TestSuite:
    # why: a class's tests stay together, and a module's classes, so setUpClass and setUpModule run once each
    modules: dict[str, dict[type, list[unittest.TestCase]]] = {}
    for test in each_test(suite):
        cls = type(test)
        modules.setdefault(cls.__module__, {}).setdefault(cls, []).append(test)
    rng = random.Random(seed)
    order: list[unittest.TestCase] = []
    names = sorted(modules)
    rng.shuffle(names)
    for name in names:
        classes = sorted(modules[name], key=lambda c: c.__qualname__)
        rng.shuffle(classes)
        for cls in classes:
            tests = sorted(modules[name][cls], key=lambda t: t.id())
            rng.shuffle(tests)
            order.extend(tests)
    return unittest.TestSuite(order)


class Shuffled(unittest.TestProgram):
    def __init__(self, seed: int, argv: list[str]) -> None:
        self.seed = seed
        super().__init__(module=None, argv=argv)

    def runTests(self) -> None:
        self.test = shuffled(self.test, self.seed)
        super().runTests()


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] != "--seed" or not args[1].isdigit():
        print(USAGE, file=sys.stderr)
        return 2
    seed, rest = int(args[1]), args[2:]
    # why: `python -m unittest` puts the working folder first on sys.path; a script puts its own folder there
    sys.path[0] = os.getcwd()
    # why: a job that names modules, not a folder (check.sh's layout-editor job), finds them through PYTHONPATH
    path = os.environ.get("PYTHONPATH", "")
    env = f"PYTHONPATH={shlex.quote(path)} " if path else ""
    print(f"unit order: seed {seed}; replay: {env}python3 {ME} --seed {seed} {shlex.join(rest)}", flush=True)
    Shuffled(seed, ["python -m unittest", *rest])
    return 0  # why: unittest.TestProgram exits with the result; this line runs only if it did not


if __name__ == "__main__":
    sys.exit(main())
