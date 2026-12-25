#!/usr/bin/env hart-python
"""Say whether a change needs the full checks, the light checks (factory/ci/light_checks.sh) or only the quick docs
checks (factory/ci/docs_checks.sh).

    git diff -z --name-only A B | changed_kind.py -z [--compare A] [--why]
                                      print "docs", "light" or "full" for the paths on stdin (CI; -z: NUL-separated,
                                      as git prints a name outside printable ASCII unquoted only with -z); --why
                                      prints the verdict with its reason; --compare is the ref the changed files are
                                      compared with (accepted; no rule reads it now)
    changed_kind.py --git [--base origin/main]
                                      the same for this checkout's changes (factory/check.sh, make pr-kind): print
                                      "docs: <why>", "light: <why>", "full: <why>" or "unknown: <why>"
    changed_kind.py --jobs (--git [--base B] | --compare A)
                                      the check.sh jobs a light change runs, one per line; exit 1 when it is not light
    changed_kind.py --private (--git [--base B] | [-z] < paths)
                                      make ready's gate for a full change: "remote: <why>" when a changed path feeds
                                      a check step that reads the owner's plan (PLAN_READERS, PLAN_TESTS; make
                                      ready then runs the plan checks on the Mac), else "github: <why>"

"docs" only when every path is prose that the quick docs checks cover: Markdown outside the agent rules (CLAUDE.md
and the folders' AGENTS.md; the root AGENTS.md is docs, ROOT_AGENTS) and the generated map folder, and under .claude/
only the skills' and subagents' (CLAUDE_DOCS). "light"
when every path is docs, or a data file that no code, host or full-only test depends on (light_problem says each
rule), so make static, the static checks that read it and the quick docs checks cover it. Anything else, and an
empty list, is "full". The paths are
repo-relative with "/" separators (git diff --name-only).

Which checks read a data file comes from the declarations, never a list here: each check.sh job's step in
factory/pipeline/checks.toml and panels.toml (inputs, quiet_inputs, outputs, programs; manifest.declarations) and the
unit jobs' declarations in factory/ci/unit_decls.py (BY_KIND, EXTRA: unit_decls.declared). A path those cannot settle
is full, with the reason.

With --git the paths are the branch against its merge base with --base, plus uncommitted and untracked files, read
the way the portal job reads them (factory/audit/portal_inputs.changed_files). "unknown" means git could not say what
changed (no merge base: a shallow clone, no origin/main); the caller runs the full checks and prints the reason.
"""

from __future__ import annotations

import argparse
import ast
import csv
import functools
import importlib.util
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
from portal_inputs import ChangedFilesError, changed_files, git_lines

# Rules for agents: factory/audit/check_agent_docs.py reads these and the rest of check.sh follows from them.
AGENT_FILES = {"AGENTS.md", "CLAUDE.md"}
# The root AGENTS.md is docs. A folder's AGENTS.md stays full: jmri/ and cats/ are code, and unit jobs declare the others.
ROOT_AGENTS = "AGENTS.md"
# Generated from the repo and compared by tests that only the full run executes.
GENERATED = ("docs/pipeline-map/",)
# The folders under .claude/ whose Markdown is docs: the skills and the subagents. The unit suites that read them
# declare them (factory/ci/unit_decls.py AGENT_DOCS) and the docs path runs those (factory/ci/docs_unit_tests.py).
# Every other file under .claude/ (hooks, settings, commands) is code or agent rules.
CLAUDE_DOCS = (".claude/skills/", ".claude/agents/")
# Code, for the light rule: the suffixes of programs, configuration and JMRI or CATS files, and the folders whose every
# file is code or rules (the JMRI and CATS trees, CI, git hooks, the agent rules). check.sh and checks.toml are .sh
# and .toml files.
CODE_SUFFIXES = (".py", ".js", ".mjs", ".sh", ".ps1", ".php", ".toml", ".xml", ".mk")
CODE_PREFIXES = ("jmri/", "cats/", ".github/", ".githooks/", ".claude/")
CODE_FILES = {"Makefile"}
# Data files a light change may hold; any other suffix (a page, an image, a binary) is full.
DATA_SUFFIXES = (".json", ".csv", ".tsv", ".txt", ".md")
LIVE_PATHS = "tools/hosts/live_paths.txt"
# A pattern from the repo root's "**" matches files anywhere (a scanner's scan list), so it declares no file.
CATCH_ALL = "**"
# The files that say what every check step runs: a change to one can change what a private-reading step does.
STEP_FILES = ("factory/pipeline/checks.toml", "factory/pipeline/panels.toml", "factory/check.sh")
PLAN = "ext:anyrail-plan"
# The check.sh jobs whose script reads the plan: job -> script. Its script, import_closure and PLAN_READS rows feed it:
# a "code" folder by prefix (a new module is covered at once) less its tests and Markdown (NOT_READ_*), which no plan
# job reads; a "data" path as a file or a folder by prefix (a submodule's pin included).
PLAN_READERS = {
    "panels-plan-lengths": "jmri/build/schematic/plan_lengths.py",
    "levels-page": "jmri/build/anyrail/levels_page.py",
}
PLAN_READS = ROOT / "factory/ci/plan_reads.csv"
NOT_READ_DIRS = ("tests",)  # a folder of this name under a code folder holds tests, which no plan job imports
NOT_READ_SUFFIXES = (".md",)  # README, AGENTS.md and other prose under a code folder
# The test files that skip where the plan is absent (factory/ship_plan.py PLAN_SKIP finds them by that skip; a test
# checks the two agree): make ready runs them with the plan jobs and GitHub only skips them.
PLAN_TESTS = (
    "jmri/build/anyrail/tests/test_anyplan.py",
    "jmri/build/anyrail/tests/test_levels_svg.py",
    "jmri/layouts/hart/scripts/tests/test_plan_routes.py",
)
PLAN_TEST_JOB = "plan tests"
# Where a step script's imports resolve, besides the importing file's own folder (the scripts' sys.path entries).
IMPORT_ROOTS = ("tools/hartlib/src", "ops/lib", "jmri/build/schematic", "tools", "factory/audit/tests", ".")
# The plan rule's roots: also each folder a plan script, a plan test or a file they import passes to hartlib.root.use
# (test_private_reads finds those and fails on one missing here). Unit jobs keep IMPORT_ROOTS.
PLAN_IMPORT_ROOTS = (
    *IMPORT_ROOTS,
    "jmri/layouts/hart/scripts",
    "jmri/layouts/hart/scripts/speedmatch",
    "jmri/build/anyrail",
    "docs/wiring/scripts",
    "www/scripts",
)

Kind = Literal["docs", "light", "full"]


@dataclass(frozen=True)
class Verdict:
    kind: Kind
    why: str
    jobs: tuple[str, ...] = ()  # light: the check.sh jobs to run, make static's first

    @property
    def line(self) -> str:
        """The verdict with its reason: "docs: ...", "light: ..." or "full: ..."."""
        return f"{self.kind}: {self.why}"


class JobDecl(NamedTuple):
    """A check.sh manifest job as the light rule reads it."""

    patterns: tuple[str, ...]  # its declared inputs, quiet inputs, outputs and programs
    on_light_path: bool  # in the static group or on the docs-only path
    outputs: tuple[str, ...] = ()


class Units(NamedTuple):
    units: dict[str, tuple[str, ...]]
    covers: Callable[[str, str], bool]


@dataclass
class Declarations:
    """What the light rule reads, loaded once: check.sh's manifest jobs, the unit jobs' stamp declarations and the
    paths the deploy ships."""

    jobs: dict[str, JobDecl]
    static: tuple[str, ...]  # make static's jobs: the static group less the panels-* jobs
    units: dict[str, tuple[str, ...]]
    live: tuple[str, ...]
    # manifest.covers(pattern, path): a declared path or glob. The unit jobs' stamp declarations are matched by it
    # too: on a plain path (plain()) it agrees with docs_unit_tests.glob_match, which a test checks on every
    # declared pattern
    covers: Callable[[str, str], bool]


def plain(path: str) -> str | None:
    """The path as a plain repo path, or None: git quotes a path with odd bytes in double quotes, and a "..", "." or
    empty segment could step out of the folders checked here."""
    path = path.strip().removeprefix("./")
    if not path or path.startswith('"') or any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def is_docs(path: str) -> bool:
    p = plain(path)
    if p is None or (p.split("/")[-1] in AGENT_FILES and p != ROOT_AGENTS) or p.startswith(GENERATED):
        return False
    if p.startswith(".claude/") and not p.startswith(CLAUDE_DOCS):
        return False
    return p.endswith(".md")


def _by_path(name: str, rel: str) -> ModuleType:
    """The module in the file `rel`, loaded once under `name` in sys.modules (the manifest's dataclasses look their
    module up there)."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {rel}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def load_units() -> Units:
    pm = _by_path("pipeline_manifest", "factory/pipeline/manifest.py")
    unit_decls = _by_path("unit_decls", "factory/ci/unit_decls.py")
    units: dict[str, tuple[str, ...]] = {}
    for name in (*unit_decls.BY_KIND, *unit_decls.EXTRA):
        units[name] = tuple(p for p in (unit_decls.declared(name) or ()) if p != "factory/check.sh")
    return Units(units, pm.covers)


def _paths(items: list) -> tuple[str, ...]:
    return tuple(i.get("path") if isinstance(i, dict) else i for i in items)


def load_declarations(root: Path = ROOT) -> Declarations:
    """The declarations from the files themselves. Raises (ImportError, OSError, ValueError, the manifest's error)
    when one cannot be read: the caller makes that a full verdict with the reason. They are this checkout's (ROOT):
    another `root` (a scratch repo) is refused rather than read half from each."""
    if root.resolve() != ROOT:
        raise ValueError(f"the declarations are read from {ROOT}, not {root}")
    pm = _by_path("pipeline_manifest", "factory/pipeline/manifest.py")
    declared = pm.declarations()
    steps = {e["name"]: e for e in pm.read(pm.MANIFEST)[0]["step"]}
    panels = next((e for e in steps.values() if pm.runs_panels(e["cmd"])), None)
    outputs = {name: _paths(e.get("outputs", [])) for name, e in steps.items()}
    if panels is not None:
        outputs |= {
            j: tuple(o.path for o in s.outputs) for j, (_, s) in pm.panel_jobs(panels, pm.PANELS, steps).items()
        }
    jobs: dict[str, JobDecl] = {}
    for job, (decl,) in declared.items():
        step = steps.get(job) or (panels if job.startswith(pm.PANEL_JOB_PREFIX) else None)
        if step is None:
            raise ValueError(f"check.sh job {job!r} has no step in {pm.MANIFEST.as_posix()}")
        light = step.get("group") == "static" or step.get("docs_only", False)
        jobs[job] = JobDecl(tuple(decl.patterns), light, outputs[job])
    static = tuple(
        name
        for name, e in steps.items()
        if e.get("runner") == "check"
        and e.get("runs_in", "ci") == "ci"
        and e.get("group") == "static"
        and not pm.runs_panels(e["cmd"])
    )
    if not static:
        raise ValueError(f"{pm.MANIFEST.as_posix()} has no static check step")
    units = load_units().units
    live = tuple(
        line.strip()
        for line in (root / LIVE_PATHS).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    return Declarations(jobs, static, units, live, pm.covers)


def first_rule(p: str) -> str | None:
    """Why plain path `p` is not light by its name alone (code, or not a data file), or None."""
    name = p.split("/")[-1]
    if p.endswith(CODE_SUFFIXES):
        return f"is code or configuration ({'.' + name.rsplit('.', 1)[-1]})"
    if p.startswith(CODE_PREFIXES):
        return f"is under {p.split('/')[0]}/, where every file is code, JMRI or CATS data, or agent rules"
    if name in CODE_FILES or name in AGENT_FILES:
        return "is code or agent rules"
    if not p.endswith(DATA_SUFFIXES):
        return f"is not a data file ({', '.join(DATA_SUFFIXES)})"
    return None


def light_problem(p: str, d: Declarations) -> tuple[str | None, tuple[str, ...]]:
    """(why data path `p` is not light, or None; the panels-* jobs that read it, which make static leaves out).
    Light needs: no host gets it, a job names it by a pattern not CATCH_ALL, no job writes it or names it and writes
    files, every job that declares it is static or on the docs path, and no unit job's declaration covers it."""
    shipped = [lp for lp in d.live if p == lp or p.startswith(lp.rstrip("/") + "/")]
    if shipped:
        return f"ships to the layout hosts ({LIVE_PATHS}: {shipped[0]})", ()
    named = [
        j for j, job in d.jobs.items() if any(not t.startswith(CATCH_ALL) and d.covers(t, p) for t in job.patterns)
    ]
    units = [u for u, pats in d.units.items() if any(d.covers(pat, p) for pat in pats)]
    if not named and not units:
        return "is declared by no check step and no unit job, so what reads or writes it is unknown", ()
    writers = [j for j, job in d.jobs.items() if any(d.covers(pat, p) for pat in job.outputs)]
    if writers:
        return f"is written by check.sh job {writers[0]}: a built file, which full-only tests compare", ()
    readers = [j for j, job in d.jobs.items() if any(d.covers(pat, p) for pat in job.patterns)]
    heavy = [j for j in readers if not d.jobs[j].on_light_path]
    if heavy:
        return f"is read by check.sh job {', '.join(heavy)}, outside the static group and the docs path", ()
    if units:
        more = f" and {len(units) - 1} more" if len(units) > 1 else ""
        return f"may be read by {units[0]}{more} (factory/ci/unit_decls.py), which only the full run runs", ()
    builds = [j for j in named if d.jobs[j].outputs]
    if builds:
        return f"is read by check.sh job {builds[0]}, which writes files: whether a build writes it is unknown", ()
    # a docs-only step in no group (public-text) runs from docs_checks.sh's list
    return None, tuple(j for j in readers if j.startswith("panels-"))


def verdict(
    paths: list[str],
    root: Path = ROOT,
    compare: str | None = None,
    load: Callable[[Path], Declarations] = load_declarations,
) -> Verdict:
    """The verdict for `paths`. `compare` (the base ref) is accepted for the callers that pass it; no rule reads a
    base copy since the map is no longer committed."""
    paths = [p for p in paths if p.strip()]
    if not paths:
        return Verdict("full", "no changed paths")
    n = f"{len(paths)} changed path{'s' if len(paths) != 1 else ''}"
    if all(is_docs(p) for p in paths):
        return Verdict("docs", f"{n}, all Markdown docs")
    data: list[str] = []
    extra: list[str] = []
    for raw in (p for p in paths if not is_docs(p)):
        p = plain(raw)
        if p is None:
            return Verdict("full", f"{raw.strip()} is not a plain repo path")
        why = first_rule(p)
        if why:
            return Verdict("full", f"{p} {why}")
        data.append(p)
    try:
        d = load(root)
    except Exception as err:  # why: a declaration that cannot be read makes the run full, with the reason
        return Verdict("full", f"the declarations cannot be read ({type(err).__name__}: {err})")
    for p in data:
        why, jobs = light_problem(p, d)
        if why:
            return Verdict("full", f"{p} {why}")
        extra += jobs
    shown = ", ".join(data[:3]) + (f" and {len(data) - 3} more" if len(data) > 3 else "")
    return Verdict(
        "light", f"{n}, docs or data that only static checks read: {shown}", tuple(dict.fromkeys((*d.static, *extra)))
    )


class PrivateRead(NamedTuple):
    """A changed path that feeds a check step that reads the owner's plan."""

    path: str
    job: str  # the check.sh job of that step, or PLAN_TEST_JOB
    script: str
    folder: str = ""  # set when the path only lies in one of the job's code folders (the script may not import it)


def _under(path: str, box: str) -> bool:
    return path == box or path.startswith(box.rstrip("/") + "/")


def _imported_names(tree: ast.AST) -> list[tuple[int, str]]:
    """(relative level, dotted name) of each import in a module: import a.b, from a import b (as a.b and a),
    from . import b, and importlib.import_module("a") with a constant name."""
    names: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [(0, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names.append((node.level, base))
            names += [(node.level, f"{base}.{a.name}" if base else a.name) for a in node.names]
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "import_module"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            names.append((0, node.args[0].value))
    return [(level, name) for level, name in names if name or level]


def _module_file(folder: Path, dotted: str) -> Path | None:
    stem = folder.joinpath(*dotted.split(".")) if dotted else folder
    for found in (stem.with_name(stem.name + ".py"), stem / "__init__.py"):
        if found.is_file():
            return found
    return None


def import_closure(script: str, root: Path = ROOT, roots: tuple[str, ...] = IMPORT_ROOTS) -> set[str]:
    """The repo files `script` imports, directly or through the files it imports, by parsing each with ast. A name is
    looked up in the importing file's folder, then `roots`; one found in none (the standard library, a package
    from pip) is left out."""
    seen: set[str] = set()
    todo = [root / script]
    while todo:
        path = todo.pop()
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
        if rel in seen:
            continue
        seen.add(rel)
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            continue
        todo += _direct_imports(path, root, mtime, roots)
    seen.discard(script)
    return seen


@functools.cache
def _direct_imports(path: Path, root: Path, mtime_ns: int, roots: tuple[str, ...]) -> list[Path]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return []
    found = []
    for level, name in _imported_names(tree):
        if level:
            folder = path.parent
            for _ in range(level - 1):
                folder = folder.parent
            folders = [folder]
        else:
            folders = [path.parent, *(root / r for r in roots)]
        hit = next((f for f in (_module_file(d, name) for d in folders) if f is not None), None)
        if hit is not None:
            found.append(hit)
    return found


def _names(p: str, box: str) -> bool:
    """True when `p` is `box`, lies under it, or is a folder above it (a submodule's pin)."""
    return _under(p, box) or box.startswith(p.rstrip("/") + "/")


def _code_folder(p: str, folders: tuple[str, ...]) -> str:
    """The code folder `p` lies in, or "" when none, or when it is a tests folder or Markdown there (NOT_READ_*)."""
    for folder in folders:
        if _under(p, folder):
            inside = p[len(folder.rstrip("/")) + 1 :].split("/")
            if p.endswith(NOT_READ_SUFFIXES) or any(d in NOT_READ_DIRS for d in inside[:-1]):
                return ""
            return folder
    return ""


def plan_reads(path: Path | None = None) -> dict[str, dict[str, tuple[str, ...]]]:
    """PLAN_READS (or `path`) as job -> {"code": folders, "data": paths}; ValueError when a row names another job or
    kind, or a job has no code or no data row."""
    path = path or PLAN_READS
    found: dict[str, dict[str, tuple[str, ...]]] = {job: {"code": (), "data": ()} for job in PLAN_READERS}
    with path.open(encoding="utf-8", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            job, kind, where = row.get("job"), row.get("kind"), (row.get("path") or "").strip()
            if job not in found or kind not in ("code", "data") or not where:
                raise ValueError(f"{path.name}:{n}: want a job of PLAN_READERS, code or data, and a path: {row}")
            found[job][kind] += (where,)
    if empty := [job for job, kinds in found.items() if not kinds["code"] or not kinds["data"]]:
        raise ValueError(f"{path.name}: no code or data row for {', '.join(empty)}")
    return found


def private_reads(paths: list[str]) -> list[PrivateRead]:
    """The changed paths that feed a check step that reads the owner's plan: its script, a file the script imports
    (import_closure), one of its data paths (a submodule's pin included), one of STEP_FILES or one of PLAN_TESTS with
    its imports; then a path that only lies in one of its code folders (PrivateRead.folder set), listed last."""
    sure: list[PrivateRead] = []
    near: list[PrivateRead] = []
    reads = plan_reads()
    rows = [
        (job, script, reads[job]["code"], (*reads[job]["data"], *STEP_FILES)) for job, script in PLAN_READERS.items()
    ]
    rows += [(PLAN_TEST_JOB, test, (), ()) for test in PLAN_TESTS]
    for job, script, folders, data in rows:
        feeds = {script, *import_closure(script, roots=PLAN_IMPORT_ROOTS)}
        for raw in paths:
            p = plain(raw) or raw.strip()
            if not p:
                continue
            if p in feeds or any(_names(p, f) for f in data):
                sure.append(PrivateRead(p, job, script))
            elif folder := _code_folder(p, folders):
                near.append(PrivateRead(p, job, script, folder))
    return sure + near


def private_line(paths: list[str]) -> str:
    """make ready's gate for a full change: "remote: <why>" (a job the first path really feeds, when one does) when a
    changed path feeds a plan check, which make ready runs on the Mac (ship_plan.py), else "github: <why>"."""
    try:
        hits = private_reads([p for p in paths if p.strip()])
    except (OSError, ValueError) as err:  # why: a list that cannot be read runs the plan checks, never skips them
        return f"remote: the plan-reads list cannot be read ({type(err).__name__}: {err})"
    if hits:
        h = hits[0]
        if h.path == h.script:
            what = h.path
        elif h.folder:
            what = f"{h.path} is in {h.folder}, a code folder of {h.script}, which"
        else:
            what = f"{h.path} feeds {h.script}, which"
        more = f"; {len(hits) - 1} more" if len(hits) > 1 else ""
        return f"remote: {what} reads {PLAN} (check {h.job}{more})"
    return f"github: no changed path feeds a check step that reads private files ({PLAN})"


def merge_base(root: Path, base: str) -> str | None:
    try:
        found = git_lines(root, "merge-base", base, "HEAD")
    except ChangedFilesError:
        return None
    return found[0] if len(found) == 1 else None


def checkout(root: Path, base: str) -> Verdict | str:
    """This checkout's Verdict, or the "unknown: ..." line when git cannot say what changed."""
    try:
        paths = changed_files(root, base)
    except ChangedFilesError as e:
        return f"unknown: {e}"
    return verdict(paths, root, merge_base(root, base))


def checkout_private(root: Path, base: str) -> str:
    """private_line for this checkout's changes; "remote: ..." when git cannot say what changed."""
    try:
        paths = changed_files(root, base)
    except ChangedFilesError as e:
        return f"remote: git cannot say what changed ({e})"
    return private_line(paths)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--git", action="store_true", help="read this checkout's changes from git, not stdin")
    parser.add_argument("--base", help="with --git: the branch to diff against (default origin/main)")
    parser.add_argument("--compare", help="without --git: the ref holding the base copies of the changed files")
    parser.add_argument("--why", action="store_true", help="without --git: print the verdict with its reason")
    parser.add_argument("--jobs", action="store_true", help="print the check.sh jobs of a light change")
    parser.add_argument(
        "--private",
        action="store_true",
        help='print "remote: <why>" when a changed path feeds a check step that reads a private '
        'file, else "github: <why>" (make ready\'s gate)',
    )
    parser.add_argument(
        "-z",
        dest="nul",
        action="store_true",
        help="without --git: the paths on stdin are NUL-separated (git diff -z --name-only)",
    )
    args = parser.parse_args(argv)
    if args.base is not None and not args.git:
        parser.error("--base goes with --git")
    if args.git and (args.compare is not None or args.why or args.nul):
        parser.error("--compare, --why and -z go without --git")
    if args.private and args.jobs:
        parser.error("--private and --jobs are two questions; ask one")
    for ref in (args.base, args.compare):
        if ref is not None and (not ref.strip() or ref.startswith("-")):
            parser.error(f"--base and --compare must name a branch or commit, not {ref!r}")
    base = args.base if args.base is not None else "origin/main"
    stdin_paths: list[str] = []
    if not args.git:
        text = sys.stdin.read()
        stdin_paths = text.split("\0") if args.nul else text.splitlines()
    if args.private:
        print(checkout_private(ROOT, base) if args.git else private_line(stdin_paths))
        return 0
    v: Verdict | str = checkout(ROOT, base) if args.git else verdict(stdin_paths, compare=args.compare)
    line = v if isinstance(v, str) else v.line
    if args.jobs:
        if isinstance(v, str) or v.kind != "light":
            print(f"changed_kind.py: not a light change: {line}", file=sys.stderr)
            return 1
        print("\n".join(v.jobs))
    else:
        print(line if args.git or args.why or isinstance(v, str) else v.kind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
