#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/ci")
import changed_kind
import unit_decls

ROOT = changed_kind.ROOT
RULINGS = "wiki/rulings.toml"
TEST_PREFIX = "test:"
SHOWN = 5
# why: the floor's own half: a test file that names a hook, check.sh, factory/ci, .github, the Makefile, make ready or
# make land, or a guard module, tests the guards and CI and runs on every pull request. Read from the file's text, so
# a new guard test is in the floor with no row to add. GATE_FLOOR (unit_reads.csv) lists the rest of the floor
GUARD_TEST = re.compile(
    r"\.claude/hooks|factory/check\.sh|factory/ci\b|\.github/|\bMakefile\b|factory/agent/(ready|land)|guards\.sh"
    r"|^(import|from) (ready|land)\w*|\w+_guard\b|push_gate|shell_parse|shell_loops|subagent_allow",
    re.M,
)


@dataclass
class Gate:
    skip: dict[str, str] = field(default_factory=dict)
    run: dict[str, str] = field(default_factory=dict)
    keep: list[str] = field(default_factory=list)
    why: dict[str, str] = field(default_factory=dict)  # keep file -> why it runs

    def lines(self) -> list[str]:
        out = [f"skip {k}: {why}" for k, why in self.skip.items()] + [f"run {k}: {why}" for k, why in self.run.items()]
        return out + [f"keep {f}: {self.why.get(f, 'kept')}" for f in self.keep]


def enforcer_tests(root: Path = ROOT) -> list[str]:
    data = tomllib.loads((root / RULINGS).read_text(encoding="utf-8"))
    out: dict[str, None] = {}
    for ruling in data.get("ruling", []):
        for e in ruling.get("enforcer", []):
            if isinstance(e, str) and e.startswith(TEST_PREFIX):
                out[e.removeprefix(TEST_PREFIX).split("::", 1)[0]] = None
    return list(out)


def kind_of(test_file: str) -> str | None:
    folder = str(Path(test_file).parent.as_posix())
    job = unit_decls.TEST_FOLDERS.get(folder)
    return job.split(" ", 1)[0] if job else None


def kind_patterns(d: changed_kind.Declarations, kind: str) -> tuple[str, ...]:
    """What every test file of `kind` may read: the kind's own declaration. A file's EXTRA lines keep only that file."""
    return tuple(dict.fromkeys((*d.units.get(kind, ()), "factory/check.sh")))


def folder_of(kind: str) -> str | None:
    return next((f for f, job in unit_decls.TEST_FOLDERS.items() if job == kind), None)


def kept_files(kind: str, paths: list[str], d: changed_kind.Declarations, root: Path = ROOT) -> dict[str, str]:
    """The test files of skipped `kind` that run anyway, each with why: a file in GATE_FLOOR (unit_reads.csv), or one
    whose EXTRA lines (unit_decls.EXTRA) cover a changed path."""
    folder = folder_of(kind)
    if folder is None:
        return {}
    out: dict[str, str] = {}
    for f in sorted((root / folder).glob("test*.py")):
        rel = f"{folder}/{f.name}"
        hit = next((p for p in paths for pat in d.units.get(f"{kind} {f.stem}", ()) if d.covers(pat, p)), None)
        if any(d.covers(pat, rel) for pat in unit_decls.GATE_FLOOR):
            out[rel] = "it is in the floor (GATE_FLOOR, factory/ci/unit_reads.csv)"
        elif GUARD_TEST.search(f.read_text(encoding="utf-8")):
            out[rel] = "it tests the guards or CI (path_gate.GUARD_TEST)"
        elif hit:
            out[rel] = f"it reads {hit} (unit_decls.EXTRA)"
    return out


def unknown(paths: Iterable[str], d: changed_kind.Declarations) -> list[str]:
    # why: no unit job declares it and it is no docs file; the check.sh steps' catch-all globs (**/*) do not count
    pats = [*(p for ps in d.units.values() for p in ps), "factory/check.sh"]
    out = []
    for raw in paths:
        p = changed_kind.plain(raw)
        if p is None or not (changed_kind.is_docs(p) or any(d.covers(pat, p) for pat in pats)):
            out.append(raw)
    return out


def run_all(why: str) -> Gate:
    return Gate(run=dict.fromkeys(unit_decls.GATED, why))


def plan(paths: list[str], event: str, d: changed_kind.Declarations, enforcers: list[str]) -> Gate:
    paths = [p for p in paths if p]
    if event != "pull_request":
        return run_all(f"a {event or 'unnamed'} run runs every job")
    if not paths:
        return run_all("no changed path: what changed is unknown")
    odd = unknown(paths, d)
    if odd:
        more = f" and {len(odd) - SHOWN} more" if len(odd) > SHOWN else ""
        return run_all(f"no declaration covers {', '.join(odd[:SHOWN])}{more}, so what reads it is unknown")
    gate = Gate()
    for kind in unit_decls.GATED:
        pats = kind_patterns(d, kind)
        hit = next((p for p in paths if any(d.covers(pat, p) for pat in pats)), None)
        if hit:
            gate.run[kind] = f"it reads {hit}"
        else:
            gate.skip[kind] = f"none of the {len(paths)} changed paths is among its {len(pats)} declared patterns"
    why = {f: "it enforces a ruling (wiki/rulings.toml)" for f in enforcers if kind_of(f) in gate.skip}
    for kind in gate.skip:
        why = {**kept_files(kind, paths, d), **why}
    gate.keep, gate.why = list(why), why
    return gate


def summary(gate: Gate) -> str:
    rows = [f"| {k} | skipped | {why} |" for k, why in gate.skip.items()]
    rows += [f"| {k} | runs | {why} |" for k, why in gate.run.items()]
    keep = "".join(f"- `{f}` runs: {gate.why.get(f, 'kept')}\n" for f in gate.keep)
    head = "### Path gate (factory/ci/path_gate.py, D1214-12a6)\n\n| job | verdict | why |\n|---|---|---|\n"
    return head + "\n".join(rows) + "\n\n" + keep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="the unit jobs a pull request skips (D1214-12a6)")
    ap.add_argument("-z", dest="nul", action="store_true", help="the paths on stdin are NUL-separated")
    ap.add_argument("--event", required=True, help="github.event_name")
    ap.add_argument("--github-output", type=Path, help="append skip= and keep= lines here")
    ap.add_argument("--summary", type=Path, help="append the verdict table here (the job summary)")
    a = ap.parse_args(argv)
    text = sys.stdin.read()
    paths = text.split("\0") if a.nul else text.splitlines()
    # why: no catch: a failure exits non-zero, and check.yml copies the outputs only after the step passed
    gate = plan(paths, a.event, changed_kind.load_declarations(), enforcer_tests())
    print("\n".join(gate.lines()))
    if a.github_output:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"skip={' '.join(gate.skip)}\nkeep={' '.join(gate.keep)}\n")
    if a.summary:
        with a.summary.open("a", encoding="utf-8") as f:
            f.write(summary(gate))
    return 0


if __name__ == "__main__":
    sys.exit(main())
