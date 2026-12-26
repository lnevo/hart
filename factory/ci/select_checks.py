#!/usr/bin/env hart-python
"""The checks a change can break (rerail W2b, step 2): the manifest steps and unit jobs to run for a list of paths.

    select_checks.py [-z] [--ci] < paths     the selection, one job name per line, steps first

select(paths) is the kind's base list (factory/ci/kind_base.csv, and for docs the docs-only steps and unit tests) plus
every step and unit job whose declared reads match a changed path, plus what always runs: the guards, public-text, the
ruling enforcers and test_private_hosts. A `full` path, an empty list and an unmapped path (factory/ci/path_kinds.py)
select everything. Unit jobs are named as factory/check.sh queues them; `ci` names unit-jmri as CI's one job. Not yet
wired into check.sh or check.yml. A manifest, check.sh or table that does not load raises: the caller runs everything.
"""

from __future__ import annotations

import csv
import functools
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/pipeline")
import docs_unit_tests
import manifest
import path_gate
import path_kinds
import unit_decls

BASE_CSV = Path(__file__).with_name("kind_base.csv")
CHECK_SH = ROOT / "factory/check.sh"
GUARDS_SH = ROOT / "factory/ci/guards.sh"
SOLO_TXT = ROOT / "factory/ci/unit_solo.txt"
ALWAYS_STEPS = ("public-text",)
ALWAYS_TESTS = ("factory/audit/tests/test_private_hosts.py",)
JMRI = "unit-jmri"


class SelectError(Exception):
    pass


@dataclass(frozen=True)
class Selection:
    steps: frozenset[str]
    units: frozenset[str]
    everything: bool
    why: str


@dataclass(frozen=True)
class Unit:
    job: str
    key: str
    tests: tuple[str, ...]
    reads: tuple[str, ...]


@functools.cache
def _words(var: str) -> frozenset[str]:
    text = CHECK_SH.read_text(encoding="utf-8")
    found = re.findall(rf'^\s*(?:.*\|\| )?{var}\+?="([^"]*)"', text, re.M)
    if not found:
        raise SelectError(f"factory/check.sh: no {var}")
    return frozenset(w for chunk in found for w in chunk.split())


@functools.cache
def _solo() -> frozenset[str]:
    lines = SOLO_TXT.read_text(encoding="utf-8").splitlines()
    return frozenset(x for x in lines if x and x[0] != "#")


def _classes(test: str) -> list[str]:
    script = ROOT / "factory/audit/test_classes.py"
    run = subprocess.run([sys.executable, str(script), test], cwd=ROOT, capture_output=True, text=True, check=False)
    if run.returncode or not run.stdout.split():
        raise SelectError(f"factory/audit/test_classes.py {test}: {run.stderr.strip() or 'no class'}")
    return run.stdout.split()


def _file_units(kind: str, folder: str, f: str) -> list[Unit]:
    stem, test = f.removesuffix(".py"), f"{folder}/{f}"
    key = f"{kind} {stem}"
    reads = unit_decls.declared(key) or ()
    if folder == "factory/audit/tests" and stem in _words("LE_TESTS"):
        return [Unit(f"unit-guards layout-editor ({LE_TESTS()})", key, (test,), reads)]
    if f in _words("BY_CLASS"):
        return [Unit(f"{kind} {c}", key, (test,), reads) for c in _classes(test)]
    own = kind == JMRI or f in _words("SLOW") or key in _solo()
    return [Unit(key if own else f"{kind} tiny", key, (test,), reads)]


def LE_TESTS() -> str:
    found = re.search(r'^LE_TESTS="([^"]*)"', CHECK_SH.read_text(encoding="utf-8"), re.M)
    if not found:
        raise SelectError("factory/check.sh: no LE_TESTS")
    return found[1]


def _folder_units(folder: str, job: str, per_file: bool, ci: bool) -> list[Unit]:
    files = sorted(p.name for p in (ROOT / folder).glob("test*.py"))
    if not files:
        raise SelectError(f"{folder}: no test file")
    kind = job.split(" ", 1)[0]
    if per_file:
        return [u for f in files for u in _file_units(kind, folder, f)]
    reads = unit_decls.declared(job) or ()
    if kind == JMRI and ci:
        reads = tuple(dict.fromkeys(p for f in files for p in unit_decls.declared(f"{kind} {f[:-3]}") or ()))
    return [Unit(job, job, tuple(f"{folder}/{f}" for f in files), reads)]


@functools.cache
def units(ci: bool = False) -> tuple[Unit, ...]:
    """Every unit job check.sh queues for the test folders of unit_folders.csv, with its test files and declared reads."""
    text = CHECK_SH.read_text(encoding="utf-8")
    file_kinds = set(re.findall(r"^\s*unit_files (unit-[\w-]+) ", text, re.M))
    jmri = re.findall(r"^JMRI_TESTS=(\S+)$", text, re.M)
    out: list[Unit] = []
    for folder, job in unit_decls.TEST_FOLDERS.items():
        if job is not None:
            per_file = job in file_kinds or (job == JMRI and not ci and folder in jmri)
            out += _folder_units(folder, job, per_file, ci)
    return tuple(out)


@functools.cache
def step_reads() -> dict[str, tuple[str, ...]]:
    return {job: tuple(dict.fromkeys((*d.patterns, d.script))) for job, (d,) in manifest.declarations().items()}


@functools.cache
def docs_steps() -> frozenset[str]:
    steps = manifest.load()
    return frozenset(s.name for s in manifest.select(steps, "check", docs_only=True))


def guards() -> frozenset[str]:
    found = re.search(r"^GUARDS=\(([^)]*)\)", GUARDS_SH.read_text(encoding="utf-8"), re.M)
    if not found:
        raise SelectError("factory/ci/guards.sh: no GUARDS list")
    return frozenset(found[1].split())


def base_rows() -> dict[str, tuple[str, ...]]:
    out: dict[str, list[str]] = {}
    for row in csv.DictReader(BASE_CSV.read_text(encoding="utf-8").splitlines()):
        if row.get("kind") not in path_kinds.KINDS or not row.get("job"):
            raise SelectError(f"{BASE_CSV.name}: a row with no job or a kind not in {', '.join(path_kinds.KINDS)}")
        out.setdefault(row["kind"], []).append(row["job"])
    return {k: tuple(v) for k, v in out.items()}


def jobs_of(tests: Iterable[str], ci: bool, keys: bool = False) -> set[str]:
    wanted = set(tests)
    return {u.job for u in units(ci) if wanted & set(u.tests) or (keys and u.key in wanted)}


def always(ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    """The steps and unit jobs that run for every kind of change."""
    tests = (*path_gate.enforcer_tests(), *ALWAYS_TESTS)
    return guards() | frozenset(ALWAYS_STEPS), frozenset(jobs_of(tests, ci))


def docs_base(ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    stamps = {t.stamp for t in docs_unit_tests.tests()}
    return docs_steps(), frozenset(jobs_of(stamps, ci, keys=True))


def declared_hits(paths: Iterable[str], ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    """The steps and unit jobs with a declared read that covers one of the paths."""
    paths = list(paths)

    def hit(reads: tuple[str, ...]) -> bool:
        return any(manifest.covers(pat, p) for pat in reads for p in paths)

    steps = frozenset(job for job, reads in step_reads().items() if hit(reads))
    return steps, frozenset(u.job for u in units(ci) if hit(u.reads))


def everything(ci: bool, why: str) -> Selection:
    return Selection(frozenset(step_reads()), frozenset(u.job for u in units(ci)), True, why)


def kind_base(kind: str, ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    """The steps and unit jobs a kind of change always needs: its kind_base.csv rows, and for docs the docs-only path's."""
    rows = base_rows().get(kind, ())
    steps, jobs = {j for j in rows if j in step_reads()}, {j for j in rows if j not in step_reads()}
    if kind == "docs":
        docs_steps_, docs_jobs = docs_base(ci)
        steps, jobs = steps | docs_steps_, jobs | docs_jobs
    return frozenset(steps), frozenset(jobs)


def select(paths: Iterable[str], ci: bool = False) -> Selection:
    paths = [p for p in paths if p.strip()]
    kinds = path_kinds.classify(paths)
    if "full" in kinds:
        return everything(ci, "a full path, an unmapped path or no path: " + ", ".join(sorted(kinds)))
    steps, jobs = (set(x) for x in always(ci))
    for kind in kinds:
        base_steps, base_jobs = kind_base(kind, ci)
        steps |= base_steps
        jobs |= base_jobs
    plain = [p for p in map(path_kinds.plain, paths) if p is not None]
    hit_steps, hit_jobs = declared_hits(plain, ci)
    return Selection(
        frozenset(steps) | hit_steps, frozenset(jobs) | hit_jobs, False, "kinds: " + ", ".join(sorted(kinds))
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    nul, ci = "-z" in args, "--ci" in args
    if set(args) - {"-z", "--ci"}:
        print("usage: select_checks.py [-z] [--ci] < paths", file=sys.stderr)
        return 2
    text = sys.stdin.read()
    try:
        got = select(text.split("\0") if nul else text.splitlines(), ci)
    except (SelectError, path_kinds.KindError, manifest.ManifestError, OSError) as err:
        print(f"select_checks.py: {err}", file=sys.stderr)
        return 2
    print("\n".join([*sorted(got.steps), *sorted(got.units)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
