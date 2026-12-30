#!/usr/bin/env hart-python
"""The unit tests CI runs: docs/pipeline-map/checks-and-remote.md, "What CI leaves out"."""

from __future__ import annotations

import argparse
import functools
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import unit_decls

CHECK_SH = ROOT / "factory/check.sh"
ALWAYS_TESTS = (
    "factory/audit/tests/test_private_hosts.py",
    "ops/hart-ops/tests/test_requirements_pins.py",
    "tools/hosts/tests/test_deploy_gates_ship.py::LiveCheckoutRuns",
    "tools/hosts/tests/test_deploy_gates_ship.py::StepsRunAlone",
)
RULINGS = "wiki/rulings.toml"
TEST_PREFIX = "test:"
STEP_PREFIX = "check:"


class SelectError(Exception):
    pass


@dataclass(frozen=True)
class Unit:
    job: str
    test: str


@functools.cache
def _words(var: str) -> frozenset[str]:
    text = CHECK_SH.read_text(encoding="utf-8")
    found = re.findall(rf'^\s*(?:.*\|\| )?{var}\+?="([^"]*)"', text, re.M)
    if not found:
        raise SelectError(f"factory/check.sh: no {var}")
    return frozenset(w for chunk in found for w in chunk.split())


def _classes(test: str) -> list[str]:
    script = ROOT / "factory/audit/test_classes.py"
    run = subprocess.run([sys.executable, str(script), test], cwd=ROOT, capture_output=True, text=True, check=False)
    if run.returncode or not run.stdout.split():
        raise SelectError(f"factory/audit/test_classes.py {test}: {run.stderr.strip() or 'no class'}")
    return run.stdout.split()


@functools.cache
def kept() -> tuple[str, ...]:
    """The unit test files CI runs: the ruling enforcers and ALWAYS_TESTS."""
    tests = dict.fromkeys((*enforcer_tests(), *(t.split("::", 1)[0] for t in ALWAYS_TESTS)))
    return tuple(t for t in tests if unit_decls.TEST_FOLDERS.get(t.rpartition("/")[0]))


def _kept_classes(test: str) -> list[str]:
    parts = (entry.split("::") for entry in (*enforcers(TEST_PREFIX), *ALWAYS_TESTS))
    named = {"".join(names[:1]) for path, *names in parts if path == test}
    found = {name.rpartition(".")[2]: name for name in _classes(test)}
    if "" in named:
        return list(found.values())
    if gone := sorted(named - found.keys()):
        raise SelectError(f"{test}: no test class {', '.join(gone)}")
    return [name for cls, name in found.items() if cls in named]


@functools.cache
def units() -> tuple[Unit, ...]:
    """Every unit job check.sh queues in CI, one per kept file or one per kept class of a BY_CLASS file."""
    out: list[Unit] = []
    for test in kept():
        folder, _, f = test.rpartition("/")
        names = _kept_classes(test) if f in _words("BY_CLASS") else [f.removesuffix(".py")]
        out += [Unit(f"{unit_decls.TEST_FOLDERS[folder]} {name}", test) for name in names]
    return tuple(out)


def kept_lines() -> list[str]:
    split = [u for u in units() if u.test.rpartition("/")[2] in _words("BY_CLASS")]
    return [*kept(), *(f"{u.test}::{u.job.rpartition('.')[2]}" for u in split)]


def enforcers(prefix: str) -> list[str]:
    data = tomllib.loads((ROOT / RULINGS).read_text(encoding="utf-8"))
    rows = (e for ruling in data.get("ruling", []) for e in ruling.get("enforcer", []) if isinstance(e, str))
    return list(dict.fromkeys(e.removeprefix(prefix) for e in rows if e.startswith(prefix)))


def enforcer_tests() -> list[str]:
    return list(dict.fromkeys(e.split("::", 1)[0] for e in enforcers(TEST_PREFIX)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="the unit tests CI runs")
    ap.add_argument("--kept", action="store_true", required=True, help="print the test files, then <file>::<class>")
    ap.parse_args(argv)
    print("\n".join(kept_lines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
