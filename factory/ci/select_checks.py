#!/usr/bin/env hart-python
"""The checks a change can break (rerail W2b, step 2): the manifest steps and unit jobs to run for a list of paths.

    select_checks.py [-z] [--name-status] [--ci] [--github-output FILE] < paths   the selection, one name per line

select(paths) is the kind's base list (factory/ci/kind_base.csv, and for docs the docs-only steps and unit tests) plus
every step and unit job whose declared reads match a changed path, plus what always runs: the guards, public-text, the
ruling enforcers (tests and steps) and test_private_hosts. A `full` path, an empty list and an unmapped path
(factory/ci/path_kinds.py) select everything, less, when every path is mapped, the unit_decls.OWN jobs none of them
feeds. Unit jobs are named as factory/check.sh queues them; `ci` names unit-jmri as CI's one job. --name-status reads
`git diff -z --name-status`: any status but M (an edit) selects as a `full` path does. plan() gives check.yml's plan
outputs, written to FILE only when whole: `shards` (1 for a narrow selection, else 3), `matrix`, `skip` (the jobs
three shards leave out, tab-joined), `only` (check.sh's CHECK_ONLY, the exact job names) and `names` (the same
names, tab-joined, which `check` holds the results to). A manifest, check.sh or table that does not load exits 2 and
writes nothing: check.yml then runs everything on three shards.
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import re
import subprocess
import sys
import tomllib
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
import path_kinds
import unit_decls

BASE_CSV = Path(__file__).with_name("kind_base.csv")
CHECK_SH = ROOT / "factory/check.sh"
GUARDS_SH = ROOT / "factory/ci/guards.sh"
SOLO_TXT = ROOT / "factory/ci/unit_solo.txt"
ALWAYS_STEPS = ("public-text",)
ALWAYS_TESTS = ("factory/audit/tests/test_private_hosts.py",)
JMRI = "unit-jmri"
RULINGS = "wiki/rulings.toml"
TEST_PREFIX = "test:"
STEP_PREFIX = "check:"
FULL_SHARDS = 3
PORTAL_IN_CI = "portal skipped in CI"


class SelectError(Exception):
    pass


@dataclass(frozen=True)
class Selection:
    steps: frozenset[str]
    units: frozenset[str]
    everything: bool
    why: str
    skip: frozenset[str] = frozenset()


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
    return frozenset(s.name for s in manifest.select(steps, docs_only=True))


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
    tests = (*enforcer_tests(), *ALWAYS_TESTS)
    return guards() | frozenset(ALWAYS_STEPS) | frozenset(enforcer_steps()), frozenset(jobs_of(tests, ci))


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


def own_unread(paths: Iterable[str], ci: bool = False) -> frozenset[str]:
    """The jobs of test files with reads of their own (unit_decls.OWN) that none of the paths feeds."""
    paths = list(paths)
    if not paths or path_kinds.unmapped(paths):
        return frozenset()
    own = frozenset(u.job for u in units(ci) if u.key in unit_decls.OWN)
    plain = [p for p in map(path_kinds.plain, paths) if p is not None]
    return own - declared_hits(plain, ci)[1] - always(ci)[1]


def everything(ci: bool, why: str, paths: Iterable[str] = ()) -> Selection:
    skip = own_unread(paths, ci)
    return Selection(frozenset(step_reads()), frozenset(u.job for u in units(ci)) - skip, True, why, skip)


def kind_base(kind: str, ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    """The steps and unit jobs a kind of change always needs: its kind_base.csv rows, and for docs the docs-only path's."""
    rows = base_rows().get(kind, ())
    by_name: dict[str, set[str]] = {}
    for u in units(ci):
        for name in (u.job, u.job.split(" ", 1)[0]):
            by_name.setdefault(name, set()).add(u.job)
    if stale := [j for j in rows if j not in step_reads() and j not in by_name]:
        raise SelectError(f"{BASE_CSV.name}: {stale} is no step, unit job or unit kind")
    steps, jobs = {j for j in rows if j in step_reads()}, {job for j in rows for job in by_name.get(j, ())}
    if kind == "docs":
        docs_steps_, docs_jobs = docs_base(ci)
        steps, jobs = steps | docs_steps_, jobs | docs_jobs
    return frozenset(steps), frozenset(jobs)


def select(paths: Iterable[str], ci: bool = False, edits: bool = True) -> Selection:
    paths = [p for p in paths if p]
    kinds = path_kinds.classify(paths)
    if "full" in kinds or not edits:
        return everything(ci, "a full, unmapped or not only edited path, or none: " + ", ".join(sorted(kinds)), paths)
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


@dataclass(frozen=True)
class Plan:
    shards: int
    only: str
    skip: str = ""


def enforcers(root: Path, prefix: str) -> list[str]:
    data = tomllib.loads((root / RULINGS).read_text(encoding="utf-8"))
    rows = (e for ruling in data.get("ruling", []) for e in ruling.get("enforcer", []) if isinstance(e, str))
    return list(dict.fromkeys(e.removeprefix(prefix) for e in rows if e.startswith(prefix)))


def enforcer_tests(root: Path = ROOT) -> list[str]:
    return list(dict.fromkeys(e.split("::", 1)[0] for e in enforcers(root, TEST_PREFIX)))


def enforcer_steps(root: Path = ROOT) -> list[str]:
    found = enforcers(root, STEP_PREFIX)
    if stale := [s for s in found if s not in step_reads()]:
        raise SelectError(f"{RULINGS}: enforcer step {stale} is no manifest step")
    return found


def queued_names(got: Selection, ci: bool) -> list[str]:
    """The names check.sh queues for a selection: a step's own, but the portal step is "portal skipped in CI" there."""
    steps = [PORTAL_IN_CI if ci and s == "portal" else s for s in sorted(got.steps)]
    return [*steps, *sorted(got.units)]


def ere(name: str) -> str:
    return re.sub(r"([\\.\[\](){}*+?^$|])", r"\\\1", name)


def plan(paths: Iterable[str], ci: bool = True, edits: bool = True) -> Plan:
    """Three shards, no CHECK_ONLY and the jobs to skip for everything, else one shard of exactly the selected names."""
    got = select(paths, ci, edits)
    if got.everything:
        return Plan(FULL_SHARDS, "", "\t".join(sorted(got.skip)))
    names = queued_names(got, ci)
    only = "^(" + "|".join(map(ere, names)) + ")$"
    return Plan(1, only)


def edited(text: str) -> tuple[list[str], bool]:
    """The paths of a --name-status list, and whether every one is an edit."""
    words = text.removesuffix("\0").split("\0") if text else []
    paths: list[str] = []
    only_edits, i = True, 0
    while i < len(words):
        take = 2 if words[i][:1] in ("R", "C") else 1
        if words[i][:1] not in tuple("MADTRC") or i + take >= len(words):
            raise SelectError(f"--name-status: {words[i : i + 3]!r} is not a status and its paths")
        only_edits &= words[i] == "M"
        paths += words[i + 1 : i + 1 + take]
        i += take + 1
    return paths, only_edits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-z", dest="nul", action="store_true", help="the paths on stdin are NUL-separated")
    ap.add_argument("--name-status", action="store_true", help="stdin is `git diff -z --name-status`: only M narrows")
    ap.add_argument("--ci", action="store_true", help="name the jobs as CI's check.sh queues them")
    ap.add_argument("--github-output", type=Path, help="append shards=, matrix=, skip=, only= and names= lines here")
    a = ap.parse_args(argv)
    text = sys.stdin.read()
    try:
        paths, edits = edited(text) if a.name_status else (text.split("\0") if a.nul else text.splitlines(), True)
        got = select(paths, a.ci, edits)
        chosen = plan(paths, a.ci, edits)
        if not (got.steps or got.units):
            raise SelectError("the selection is empty")
    except (SelectError, path_kinds.KindError, manifest.ManifestError, OSError) as err:
        print(f"select_checks.py: {err}", file=sys.stderr)
        return 2
    names = queued_names(got, a.ci)
    print("\n".join(names))
    if a.github_output:
        matrix = json.dumps(list(range(1, chosen.shards + 1)))
        # why: the guards job runs guards.sh's list and no shard queues it, so `check` waits for no result of those
        chosen_names = "\t".join(n for n in names if n not in guards()) if chosen.only else ""
        lines = f"shards={chosen.shards}\nmatrix={matrix}\nskip={chosen.skip}\n"
        lines += f"only={chosen.only}\nnames={chosen_names}\n"
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
