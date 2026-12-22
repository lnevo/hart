#!/usr/bin/env hart-python
"""The unit tests a change needs, from the diff base..tree (needs()): docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit", "factory/pipeline")
import changed_kind
import data_tests
import manifest_jobs
import unit_decls
from hartlib.core.paths import main_checkout
from portal_inputs import ChangedFilesError, git_lines, git_paths

CODE = (".py", ".sh", ".js")
EXIT_EVERYTHING = 3
REMOTE = 'make remote CMD="./factory/check.sh"'
GENERIC = frozenset({"__init__", "main", "util", "utils", "common", "helpers"})
# why: the only coverage of what they scan; they run on every change (test-cleanup ruling of 2026-12-20)
SOLO = (
    "factory/audit/tests/test_check_boundaries.py",
    "factory/audit/tests/test_check_data_readers.py",
    "factory/audit/tests/test_check_hand_tables.py",
    "factory/audit/tests/test_unit_imports.py",
)
# why: they read every tracked file of a kind (R26 LAN addresses, shebangs, process patterns): a new file anywhere
SCANS = (
    "factory/audit/tests/test_private_hosts.py",
    "factory/audit/tests/test_repo_python.py",
    "factory/audit/tests/test_jmri_process_patterns.py",
    "www/scripts/tests/test_repo_guide_page.py",  # why: the repo guide counts each folder's scripts (#3025)
)
# why: every test run reads these (CI, runner, driver, pins, Python; tests run make, which includes factory/mk/*.mk)
EVERYTHING_EXACT = frozenset({"factory/check.sh", ".python-version", "Makefile"})
EVERYTHING_UNDER = (".github/", "factory/ci/")


def everything_reason(path: str) -> str:
    name = Path(path).name
    if path in EVERYTHING_EXACT or name == "conftest.py" or name.startswith("requirements"):
        return path
    if path.startswith("factory/mk/") and path.endswith(".mk"):
        return f"{path} (the Makefile includes it)"
    if path.startswith(EVERYTHING_UNDER) and "/tests/" not in path:
        return path
    return ""


class NeedsError(Exception):
    pass  # why: git cannot say what changed, or root does not hold the tree asked for; main exits 2


@dataclass
class Needs:
    changed: list[str]
    tests: list[str] = field(default_factory=list)
    everything: str = ""  # why: names the paths that run every test; "" when the selection holds


RAN = re.compile(r"^Ran (\d+) tests?", re.M)


def note_tests_ran(count: int) -> None:
    # why: a tests row says how many tests ran; run_progress.extras reads this file
    if file := os.environ.get("HART_TESTS_RAN_FILE"):
        try:
            Path(file).write_text(str(count), encoding="utf-8")
        except OSError:
            return


def workers() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def names(path: str, shared: Collection[str] = ()) -> re.Pattern[str]:
    p = Path(path)
    forms = [rf"(?<![\w.-]){re.escape(path)}(?![\w-])"]
    if path.endswith(".py"):
        mod = list(p.with_suffix("").parts)
        if p.stem == "__init__" and len(mod) >= 3:
            # why: a package is used by importing it; "hartlib.core.paths" in a docstring is no use of hartlib.core
            parent, leaf = re.escape(mod[-3]), re.escape(mod[-2])
            forms += [
                rf"\bimport\s+[\w.]*\b{parent}\.{leaf}(?![\w.])",
                rf"\bfrom\s+[\w.]*\b{parent}\.{leaf}\s+import\b",
                rf"\bfrom\s+[\w.]*\b{parent}\s+import\s+[^\n]*\b{leaf}\b",
            ]
        elif p.stem != "__init__" and len(mod) >= 2:
            parent, leaf = re.escape(mod[-2]), re.escape(mod[-1])
            forms += [rf"(?<!\w){parent}\.{leaf}\b", rf"\bfrom\s+[\w.]*\b{parent}\s+import\s+[^\n]*\b{leaf}\b"]
    if p.stem not in GENERIC and p.name not in shared:
        forms.append(rf"(?<![\w.-]){re.escape(p.name)}(?![\w-])")
        if path.endswith(".py"):
            forms.append(rf"\b(?:import|from)\s+{re.escape(p.stem)}\b")
    return re.compile("|".join(forms))


def inert_body(text: str | None) -> str | None:
    if text is None:
        return None
    try:
        body = ast.parse(text).body
    except (SyntaxError, ValueError):
        return None
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    for node in body:
        targets = (
            node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        )
        if not targets or any(not (isinstance(t, ast.Name) and t.id == "__all__") for t in targets):
            return None
    return ast.dump(ast.Module(body=body, type_ignores=[]))


def inert(path: str, before: str | None, after: str | None) -> bool:
    # why: an __init__.py whose two sides hold only a docstring and the same __all__ changes nothing a test sees
    if Path(path).name != "__init__.py":
        return False
    a, b = inert_body(before), inert_body(after)
    return a is not None and a == b


def shared_names(root: Path, everything: bool = False) -> set[str]:
    seen = Counter(Path(f).name for f in git_lines(root, "ls-files", *(() if everything else (f"*{s}" for s in CODE))))
    return {name for name, count in seen.items() if count > 1}


def read_text(path: Path) -> str:
    return path.read_text("utf-8")


def tests_for_code(
    code: list[str],
    test_files: list[str],
    root: Path,
    shared: Collection[str] = (),
    memo: dict[str, tuple[set[str], str]] | None = None,
) -> list[str]:
    # why: every form names() matches holds the stem (a package's name for __init__.py); a substring test is cheap
    patterns = [(Path(p).parent.name if Path(p).stem == "__init__" else Path(p).stem, names(p, shared)) for p in code]
    wanted = set(code)
    memo = {} if memo is None else memo  # why: one select reads each test's imports and text once, not once a path
    found = []
    for rel in test_files:
        if rel not in memo:
            try:
                text = read_text(root / rel)
            except (OSError, UnicodeDecodeError):
                text = ""
            memo[rel] = (changed_kind.import_closure(rel, root), text)
        closure, text = memo[rel]
        if rel in wanted or wanted & closure or any(tok in text and p.search(text) for tok, p in patterns):
            found.append(rel)
    return found


def mentions(path: str, shared: Collection[str]) -> tuple[str, re.Pattern[str]]:
    name = Path(path).name
    forms = [re.escape(path)] + ([re.escape(name)] if Path(path).stem not in GENERIC and name not in shared else [])
    token = name if len(forms) > 1 else path
    return token, re.compile(rf"(?<![\w.-])(?:{'|'.join(forms)})(?![\w-])")


def callers(path: str, scripts: dict[str, str], shared: Collection[str]) -> list[str]:
    # why: tests run a script that runs or sources the changed file (sync_hart_package.sh runs deploy/gate.sh)
    # why: the scripts naming it, then shell scripts naming those in turn; a .py caller's callers stay out (prose)
    seen, todo = {path}, [path]
    while todo:
        token, pattern = mentions(todo.pop(), shared)
        for rel, text in scripts.items():
            if rel not in seen and token in text and pattern.search(text):
                seen.add(rel)
                if rel.endswith(".sh"):
                    todo.append(rel)
    return sorted(seen - {path})


def fallback(path: str, tests: list[str]) -> list[str] | None:
    # why: tests reach a shell or JS file through a page, a folder glob or a node test, from the nearest tests folder
    parts = Path(path).parts[:-1]
    for depth in range(len(parts), 0, -1):
        folder = "/".join(parts[:depth]) + "/"
        if hits := [t for t in tests if t.startswith(folder)]:
            return hits
    return None


def test_files(root: Path, changed: Iterable[str] = ()) -> list[str]:
    tracked = git_lines(root, "ls-files", "*tests/test_*.py")
    new = [p for p in changed if re.search(r"tests/test_[^/]*\.py$", p) and p not in tracked]
    return [t for t in tracked + new if not t.startswith(data_tests.LEFT_OUT) and (root / t).is_file()]


def scripts_of(root: Path, tests: Collection[str]) -> dict[str, str]:
    found = {}
    for rel in git_lines(root, "ls-files", *(f"*{s}" for s in CODE)):
        if rel.startswith(data_tests.LEFT_OUT) or rel in tests:
            continue
        try:
            found[rel] = read_text(root / rel)
        except (OSError, UnicodeDecodeError):
            continue
    return found


def folder_tests(path: str, texts: dict[str, str]) -> list[str]:
    # why: a test that globs or lists a folder ("www/js", ".claude/agents/*.md") reads every file in it
    folder = Path(path).parent.as_posix()
    if folder.count("/") < 1:
        return []
    pattern = re.compile(
        rf"(?<![\w.-]){re.escape(folder)}/?(?:\*|[\"'][^\n]{{0,40}}?(?:glob|iterdir|listdir|ls-files|walk))"
    )
    return [t for t, text in texts.items() if folder in text and pattern.search(text)]


def declared_tests(path: str, tests: list[str], whole_kinds: bool) -> list[str]:
    # why: unit_decls declares what a test file (EXTRA) or a whole suite (BY_KIND, less CODE) reads by glob
    found = []
    for key, pats in [*unit_decls.EXTRA.items(), *((k, unit_decls.BY_KIND[k]) for k in whole_kinds_of(whole_kinds))]:
        if any(p not in unit_decls.CODE and manifest_jobs.covers(p, path) for p in pats):
            kind, _, stem = key.partition(" ")
            folders = [f for f, job in unit_decls.TEST_FOLDERS.items() if job and job.split(" ", 1)[0] == kind]
            found += [t for t in tests if str(Path(t).parent) in folders and (not stem or Path(t).stem == stem)]
    return found


def whole_kinds_of(on: bool) -> list[str]:
    return sorted(unit_decls.LISTED_KINDS) if on else []


def select(
    paths: Iterable[str],
    root: Path = ROOT,
    graph: Callable[[Path], dict] = data_tests.load_graph,
    skip: Collection[str] = (),
) -> Needs:
    paths = [p for p in paths if not p.startswith(data_tests.LEFT_OUT) and not (root / p).is_dir()]
    out = Needs(changed=paths)
    if reasons := [r for r in map(everything_reason, paths) if r]:
        out.everything = ", ".join(reasons)
        return out
    tests = test_files(root, paths)
    memo: dict[str, tuple[set[str], str]] = {}
    tests_for_code([], tests, root, memo=memo)
    texts = {t: text for t, (_, text) in memo.items()}
    shared, every = shared_names(root), shared_names(root, everything=True)
    scripts = scripts_of(root, set(tests))
    g = graph(root) if any(not p.endswith(CODE) for p in paths) else {"nodes": [], "edges": []}
    read = lambda p: texts.get(p.relative_to(ROOT).as_posix(), "")
    found: set[str] = {t for t in (*SOLO, *SCANS) if t in tests}
    for p in (p for p in paths if p not in skip):
        code = p.endswith(CODE)
        # why: Markdown is named in messages and docstrings of hundreds of scripts; its readers are declared or name it
        reach = [p] if p.endswith(".md") else [p, *callers(p, scripts, shared if code else every)]
        hits = tests_for_code(reach, tests, root, shared=shared if code else every, memo=memo)
        hits += declared_tests(p, tests, whole_kinds=False)
        if not p.endswith(".py"):
            hits += folder_tests(p, texts)
        if not code:
            hits += data_tests.tests_for(data_tests.data_files([p], g), g, tests, read=read)
        if not hits and p.endswith((".sh", ".js")) and (hits := fallback(p, tests) or []) == []:
            out.everything = f"{p} (no test names it and no folder above it holds tests)"
            return out
        if not hits and not code and not changed_kind.is_docs(p):
            hits = declared_tests(p, tests, whole_kinds=True)
        found |= set(hits)
    out.tests = sorted(importers(found, memo))
    return out


def importers(found: set[str], memo: dict[str, tuple[set[str], str]]) -> set[str]:
    # why: a test that imports a selected test runs what it runs (test_deploy_gates_ship takes SYNC from preflight)
    while more := {t for t, (closure, _) in memo.items() if t not in found and closure & found}:
        found |= more
    return found


def show(root: Path, rev: str, path: str) -> str | None:
    run = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{path}"], capture_output=True, text=True, check=False)
    return run.stdout if run.returncode == 0 else None


def diff(root: Path, base: str, tree: str | None) -> list[str]:
    try:
        if tree is None:
            found = git_paths(root, "diff", "--name-only", "--no-renames", "--ignore-submodules=dirty", base)
            found += git_paths(root, "ls-files", "--others", "--exclude-standard")
            return sorted(set(found))
        head, want = (git_lines(root, "rev-parse", f"{r}^{{tree}}") for r in ("HEAD", tree))
        if head != want:
            raise NeedsError(f"{root} holds tree {head} at HEAD, not {tree}'s tree {want}: check out {tree} first")
        return sorted(set(git_paths(root, "diff", "--name-only", "--no-renames", base, tree)))
    except ChangedFilesError as e:
        raise NeedsError(f"git cannot diff {base}..{tree or 'the working tree'}: {e}") from e


def needs(
    tree: str | None, base: str, root: Path = ROOT, graph: Callable[[Path], dict] = data_tests.load_graph
) -> Needs:
    paths = diff(root, base, tree)

    def after(p: str) -> str | None:
        try:
            return read_text(root / p)
        except (OSError, UnicodeDecodeError):
            return None

    skip = [p for p in paths if Path(p).name == "__init__.py" and inert(p, show(root, base, p), after(p))]
    return select(paths, root, graph, skip)


def merge_base(root: Path, ref: str = "origin/main") -> str:
    try:
        return git_lines(root, "merge-base", ref, "HEAD")[0]
    except (ChangedFilesError, IndexError) as e:
        raise NeedsError(f"no merge base with {ref} (a shallow clone, or no {ref}): {e}") from e


def main(argv: list[str] | None = None, root: Path = ROOT, run=data_tests.run_test) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", nargs="*", help="the changed paths (default: the diff --base..--tree)")
    parser.add_argument("--base", help="the commit to diff against (default: the merge base with origin/main)")
    parser.add_argument("--tree", help="the commit checked out in this folder (default: the working tree)")
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--list", action="store_true", help="print the test files, or EVERYTHING and why; run none")
    out.add_argument("--json", action="store_true", help="print {changed, tests, everything} as JSON; run none")
    parser.add_argument("--quiet", action="store_true", help="print the failures and the last line only")
    args = parser.parse_args(argv)
    try:
        got = select(args.paths, root) if args.paths else needs(args.tree, args.base or merge_base(root), root)
    except NeedsError as e:
        print(f"changed tests: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(got)))
        return 0
    if got.everything:
        if args.list:
            print(f"EVERYTHING: {got.everything}")
            return 0
        print(f"changed tests: every test must run ({got.everything}); not run here: {REMOTE}")
        return EXIT_EVERYTHING
    tests = got.tests
    if not tests:
        print(f"changed tests: none ({len(got.changed)} changed file(s), no test file imports or names them)")
        return 0
    if args.list:
        print("\n".join(tests))
        return 0
    return run_all(tests, root, run, args.quiet)


def run_all(tests: list[str], root: Path, run: Callable, quiet: bool) -> int:
    main_root = main_checkout(root) if any(t.startswith(data_tests.OPS) for t in tests) else None
    with ThreadPoolExecutor(workers()) as pool:
        results = list(pool.map(lambda t: run(t, root, main=main_root), tests))
    for rel, (ok, output) in zip(tests, results, strict=True):
        if not ok or not quiet:
            print(f"{'ok' if ok else 'FAILED'} {rel}")
        if not ok:
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-data_tests.TAIL :]))
    note_tests_ran(sum(int(n) for _, out in results for n in RAN.findall(out)))
    failed = [t for t, (ok, _) in zip(tests, results, strict=True) if not ok]
    if failed:
        print(f"changed tests: {len(failed)} of {len(tests)} failed: {' '.join(failed)}")
        return 1
    print(f"changed tests: {len(tests)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
