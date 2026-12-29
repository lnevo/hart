#!/usr/bin/env hart-python
"""Say whether a change needs the full checks or only the quick docs checks (factory/ci/docs_checks.sh).

    git diff -z --name-only A B | changed_kind.py -z [--compare A] [--why]
                                      print "docs" or "full" for the paths on stdin (CI; -z: NUL-separated, as git
                                      prints a name outside printable ASCII unquoted only with -z); --why prints the
                                      verdict with its reason; --compare is the ref the changed files are compared
                                      with (accepted; no rule reads it now)
    changed_kind.py --git [--base origin/main]
                                      the same for this checkout's changes (factory/check.sh, make pr-kind): print
                                      "docs: <why>", "full: <why>" or "unknown: <why>"
    changed_kind.py --private (--git [--base B] | [-z] < paths)
                                      make ready's gate for a full change: "remote: <why>" when a changed path feeds
                                      a check step that reads the owner's plan (PLAN_READERS, PLAN_TESTS; make
                                      ready then runs the plan checks on the Mac), else "github: <why>"

"docs" only when every path is prose that the quick docs checks cover: Markdown outside the agent rules (CLAUDE.md
and the folders' AGENTS.md; the root AGENTS.md is docs, ROOT_AGENTS), and under .claude/
only the skills' and subagents' (CLAUDE_DOCS). Anything else, and an empty list, is "full". The paths are
repo-relative with "/" separators (git diff --name-only).

With --git the paths are the branch against its merge base with --base, plus uncommitted and untracked files, read
the way the portal job reads them (factory/audit/portal_inputs.changed_files). "unknown" means git could not say what
changed (no merge base: a shallow clone, no origin/main); the caller runs the full checks and prints the reason.
"""

from __future__ import annotations

import argparse
import ast
import csv
import functools
import sys
import unicodedata
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
from portal_inputs import ChangedFilesError, changed_files

# Rules for agents.
AGENT_FILES = {"AGENTS.md", "CLAUDE.md"}
# The root AGENTS.md is docs. A folder's AGENTS.md stays full: jmri/ and cats/ are code, and unit jobs declare the others.
ROOT_AGENTS = "AGENTS.md"
# The folders under .claude/ whose Markdown is docs: the skills and the subagents. The unit suites that read them
# declare them (factory/ci/unit_decls.py AGENT_DOCS) and the docs path runs those (factory/ci/docs_unit_tests.py).
# Every other file under .claude/ (hooks, settings, commands) is code or agent rules.
CLAUDE_DOCS = (".claude/skills/", ".claude/agents/")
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

Kind = Literal["docs", "full"]


@dataclass(frozen=True)
class Verdict:
    kind: Kind
    why: str

    @property
    def line(self) -> str:
        """The verdict with its reason: "docs: ..." or "full: ..."."""
        return f"{self.kind}: {self.why}"


def plain(path: str) -> str | None:
    """The path as a plain repo path, or None: git quotes a path with odd bytes in double quotes, and a "..", "." or
    empty segment could step out of the folders checked here."""
    path = path.strip().removeprefix("./")
    if not path or path.startswith('"') or any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def is_docs(path: str) -> bool:
    p = plain(path)
    if p is None or (p.split("/")[-1] in AGENT_FILES and p != ROOT_AGENTS):
        return False
    if p.startswith(".claude/") and not p.startswith(CLAUDE_DOCS):
        return False
    return p.endswith(".md")


def verdict(paths: list[str], compare: str | None = None) -> Verdict:
    """The verdict for `paths`. `compare` (the base ref) is accepted for the callers that pass it; no rule reads a
    base copy since the map is no longer committed."""
    paths = [p for p in paths if p.strip()]
    if not paths:
        return Verdict("full", "no changed paths")
    n = f"{len(paths)} changed path{'s' if len(paths) != 1 else ''}"
    raw = next((p for p in paths if not is_docs(p)), None)
    if raw is None:
        return Verdict("docs", f"{n}, all Markdown docs")
    p = plain(raw)
    if p is None:
        return Verdict("full", f"{raw.strip()} is not a plain repo path")
    return Verdict("full", f"{p} is not Markdown docs")


class PrivateRead(NamedTuple):
    """A changed path that feeds a check step that reads the owner's plan."""

    path: str
    job: str  # the check.sh job of that step, or PLAN_TEST_JOB
    script: str
    folder: str = ""  # set when the path only lies in one of the job's code folders (the script may not import it)


def _under(path: str, box: str) -> bool:
    return path == box or path.startswith(box.rstrip("/") + "/")


def _statements(tree: ast.Module) -> Iterator[ast.AST]:
    """The module's statements at any depth, in ast.walk's order, without their expressions."""
    todo: deque[ast.AST] = deque([tree])
    while todo:
        node = todo.popleft()
        yield node
        for field in ("body", "cases", "handlers", "orelse", "finalbody"):
            todo.extend(getattr(node, field, ()))


def _imported_names(nodes: Iterable[ast.AST]) -> list[tuple[int, str]]:
    """(relative level, dotted name) of each import in a module: import a.b, from a import b (as a.b and a),
    from . import b, and importlib.import_module("a") with a constant name."""
    names: list[tuple[int, str]] = []
    for node in nodes:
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


def import_closure(script: str, root: Path = ROOT, roots: tuple[str, ...] = IMPORT_ROOTS) -> set[str]:
    """The repo files `script` imports, directly or through the files it imports, by parsing each with ast. A name is
    looked up in the importing file's folder, then `roots`; one found in none (the standard library, a package
    from pip) is left out."""
    return import_closures([script], root, roots)[script]


def import_closures(
    scripts: Iterable[str], root: Path = ROOT, roots: tuple[str, ...] = IMPORT_ROOTS
) -> dict[str, set[str]]:
    """Each script's import_closure, from one ImportGraph: a file that several of them reach is read once."""
    graph = ImportGraph(root, roots)
    return {script: graph.closure(script) for script in scripts}


class ImportGraph:
    """The imports between a repo's files as they are on disk now. Each path is resolved, read and looked up once, so
    a graph is for one call and is not kept while files change."""

    def __init__(self, root: Path, roots: tuple[str, ...]) -> None:
        self.root = root
        self.real_root = root.resolve()
        self.folders = [root / r for r in roots]
        self.rel = functools.cache(self._rel)
        self.imports = functools.cache(self._imports)
        self.module_file = functools.cache(self._module_file)
        self.is_dir = functools.cache(Path.is_dir)

    def closure(self, script: str) -> set[str]:
        seen: set[str] = set()
        todo = [self.root / script]
        while todo:
            path = todo.pop()
            rel = self.rel(path)
            if rel is None or rel in seen:
                continue
            seen.add(rel)
            todo += self.imports(path)
        seen.discard(script)
        return seen

    def _rel(self, path: Path) -> str | None:
        try:
            return path.resolve().relative_to(self.real_root).as_posix()
        except ValueError:
            return None

    def _imports(self, path: Path) -> list[Path]:
        try:
            stat = path.stat()
        except OSError:
            return []
        found = []
        for level, name in _file_imports(path, stat.st_mtime_ns, stat.st_size):
            if level:
                folder = path.parent
                for _ in range(level - 1):
                    folder = folder.parent
                folders = [folder]
            else:
                folders = [path.parent, *self.folders]
            hit = next((f for f in (self.module_file(d, name) for d in folders) if f is not None), None)
            if hit is not None:
                found.append(hit)
        return found

    def _module_file(self, folder: Path, dotted: str) -> Path | None:
        stem = folder.joinpath(*dotted.split(".")) if dotted else folder
        if not self.is_dir(stem.parent):
            return None
        for found in (stem.with_name(stem.name + ".py"), stem / "__init__.py"):
            if found.is_file():
                return found
        return None


@functools.cache
def _file_imports(path: Path, mtime_ns: int, size: int) -> list[tuple[int, str]]:
    """_imported_names of the file at `path`; its time and size make a changed file a new entry."""
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return []
    names = text if text.isascii() else unicodedata.normalize("NFKC", text)
    return _imported_names(ast.walk(tree) if "import_module" in names else _statements(tree))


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


def checkout(root: Path, base: str) -> Verdict | str:
    """This checkout's Verdict, or the "unknown: ..." line when git cannot say what changed."""
    try:
        paths = changed_files(root, base)
    except ChangedFilesError as e:
        return f"unknown: {e}"
    return verdict(paths)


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
    print(line if args.git or args.why or isinstance(v, str) else v.kind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
