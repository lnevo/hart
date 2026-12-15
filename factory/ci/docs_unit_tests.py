#!/usr/bin/env hart-python
"""The unit tests a docs-only change runs (factory/ci/docs_checks.sh), from the unit-job declarations of what reads docs.

    python3 factory/ci/docs_unit_tests.py      one shell line per test file: its name, then its unittest command

A unit test whose declaration (factory/ci/unit_decls.py: BY_KIND, EXTRA) covers a Markdown file under docs/, wiki/,
.claude/skills/ or .claude/agents/ can break on a docs-only change, so the docs-only path runs it, unless LEFT_OUT says
why not (a short list: whole suites that only partly read docs stay out). Its -k filter, when only one class reads
docs, is unit_decls.DOCS_K's. A line is the job name with a hyphen
("unit-guards-test_name_copies"), then `python3 -m unittest discover -b -q -s DIR -p FILE [-k K]`, the form
docs_checks.sh reads for the manifest's lines.

Exit 1, naming each problem, when no test is left, a declaration on docs is a whole kind or a folder check.sh does
not test here (it must go in LEFT_OUT), a test file is gone, LEFT_OUT or DOCS_K names a test no longer declared on
docs, or a -k filter is no single word: a docs-only run never passes with its unit tests quietly dropped.
"""

from __future__ import annotations

import re
import shlex
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple, Protocol

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import unit_decls

# check.sh's unit job kinds by test folder (factory/check.sh), for the job names of the tests this runs.
KIND_DIRS = {
    "unit-guards": "factory/audit/tests",
    "unit-hosts": "tools/hosts/tests",
    "unit-schematic": "jmri/build/schematic/tests",
    "unit-jmri": "jmri/layouts/hart/scripts/tests",
}
# The declarations that cover Markdown under docs/ or wiki/ but whose tests the docs-only path leaves out, each with
# why. A new or changed declaration on docs/ or wiki/ runs on the docs-only path unless it is listed here.
LEFT_OUT = {
    "unit-portal": "whole suite of site builders (39 s); the repo-guide check builds the repo guide (the wiki "
    "it also reads is left off on purpose)",
    "unit-hart-ops": "whole suite (car cards, publications); reads docs only in part",
    "unit-schematic": "whole suite; reads wiki/pipelines/ only in part",
    "unit-jmri-scripts": "whole suite; reads docs/wiring/README.md only in part",
    "unit-guards test_pipeline_map": "its real-map tests read the graph and the pages, which only a full-path change "
    "(docs/pipeline-map/) alters; both pages are the pipeline-map check",
    "unit-guards test_pipeline_map_draw": "its tests draw the real graph's pages, which only a full-path change "
    "(docs/pipeline-map/) alters; both pages are the pipeline-map check",
    "unit-guards test_map_lane": "its tests on the real map (the committed graph is current, a hand edit fails) are "
    "what the pipeline-map check's build_pipeline_map.py --check also fails on",
    "unit-guards test_agent_docs_cells": "its runs of check_agent_docs.py on the real wiki and AGENTS.md are what "
    "the agent-docs check in docs_checks.sh's list checks",
    "unit-guards test_helix_stl_index": "lists the docs/benchwork/helix/stl/ models, no Markdown",
    "unit-guards test_publish_draft": "reads docs/ops/ drawings and JSON, no Markdown",
}
K_RE = re.compile(r"[A-Za-z_]\w*\.?")  # a class ("Name.") or a word, as check.sh writes its -k filters


class Problem(Exception):
    """The list cannot be made as the declarations stand; the message names each reason."""


class UnitTest(NamedTuple):
    """One test file the docs-only path runs."""

    stamp: str  # its job name, "unit-guards test_name_copies"
    folder: str  # the test folder, repo-relative (KIND_DIRS)
    file: str  # the test file in that folder
    k: str | None  # unit_decls.DOCS_K's -k filter, or None for the whole file


class StampDecls(Protocol):
    """What this reads from unit_decls (tests pass a stand-in)."""

    BY_KIND: Mapping[str, tuple[str, ...]]
    EXTRA: Mapping[str, tuple[str, ...]]
    DOCS_K: Mapping[str, str]


# Where the Markdown docs are: docs/, wiki/, and the skills and subagents under .claude/ (changed_kind.CLAUDE_DOCS).
DOCS_ROOTS = ("docs/", "wiki/", ".claude/skills/", ".claude/agents/")


def covers_markdown_docs(patterns: tuple[str, ...]) -> bool:
    """Whether a declaration covers a Markdown doc (DOCS_ROOTS), matched by glob_match. Each pattern under DOCS_ROOTS is probed with a path made from its own segments, a
    wildcard segment named "x" and the last one "x.md"."""
    probes = {"docs/x.md", "wiki/x.md", ".claude/skills/x/SKILL.md", ".claude/agents/x.md"}
    for p in patterns:
        if p.startswith(DOCS_ROOTS):
            parts = ["x" if "*" in part else part for part in p.split("/")]
            if not parts[-1].endswith(".md"):
                parts[-1] = "x.md"
            probes.add("/".join(parts))
    return any(glob_match(probe, p) for p in patterns for probe in probes)


def glob_match(rel: str, pat: str) -> bool:
    """Whether the repo path `rel` matches the glob `pat` as Path.glob reads it: ** crosses folders, * and ? stay in
    one folder."""
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("**", i):
            out += ".*"
            i += 2
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        elif pat[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pat[i])
            i += 1
    return re.fullmatch(out, rel) is not None


def on_docs(stamps: StampDecls = unit_decls) -> set[str]:
    """Every declaration that covers a Markdown doc."""
    declared = {**stamps.BY_KIND, **stamps.EXTRA}
    return {k for k, v in declared.items() if covers_markdown_docs(v)}


def tests(stamps: StampDecls = unit_decls, left_out: Mapping[str, str] = LEFT_OUT, root: Path = ROOT) -> list[UnitTest]:
    """Each test to run, sorted by job name; Problem otherwise."""
    found, problems = on_docs(stamps), []
    problems += [f"LEFT_OUT names {k!r}, no longer declared on docs/ or wiki/" for k in sorted(set(left_out) - found)]
    keys = stamps.DOCS_K
    problems += [
        f"unit_decls.DOCS_K names {k!r}, which this does not run" for k in sorted(set(keys) - found - set(left_out))
    ]
    problems += [f"unit_decls.DOCS_K names {k!r}, which LEFT_OUT leaves out" for k in sorted(set(keys) & set(left_out))]
    out: list[UnitTest] = []
    for stamp in sorted(found - set(left_out)):
        kind, _, test = stamp.partition(" ")
        if kind not in KIND_DIRS or not re.fullmatch(r"test\w*", test):
            problems.append(
                f"{stamp!r} is declared on docs/ or wiki/ but is not one test file of "
                f"{', '.join(KIND_DIRS)}: list it in LEFT_OUT with the reason"
            )
            continue
        folder, k = KIND_DIRS[kind], keys.get(stamp)
        if not (root / folder / f"{test}.py").is_file():
            problems.append(f"{stamp!r}: {folder}/{test}.py is gone; drop its unit_decls.EXTRA line")
        if k is not None and not (isinstance(k, str) and K_RE.fullmatch(k)):
            problems.append(f"{stamp!r}: unit_decls.DOCS_K's -k {k!r} is not a class or test name")
        out.append(UnitTest(stamp, folder, f"{test}.py", k))
    if not out:
        problems.append("no unit test is declared on docs/ or wiki/ outside LEFT_OUT; a docs-only run would run none")
    if problems:
        raise Problem("\n".join(problems))
    return out


def lines(chosen: Iterable[UnitTest]) -> list[str]:
    """Each test as a docs_checks.sh line: its name, then its command, shell-quoted."""
    out = []
    for stamp, folder, file, k in chosen:
        argv = [
            "python3",
            "-m",
            "unittest",
            "discover",
            "-b",
            "-q",
            "-s",
            folder,
            "-p",
            file,
            *(["-k", k] if k else []),
        ]
        out.append(" ".join(shlex.quote(w) for w in (stamp.replace(" ", "-"), *argv)))
    return out


def main() -> int:
    try:
        print("\n".join(lines(tests())))
    except Problem as err:
        print(f"docs_unit_tests.py: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
