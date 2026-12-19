#!/usr/bin/env hart-python
"""Changed-only unit tests for make static TESTS=changed: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit")
import changed_kind
import data_tests
from hartlib.core.paths import main_checkout
from portal_inputs import ChangedFilesError, changed_files, git_lines

CODE = (".py", ".sh", ".js")
LIMIT = 40
EXIT_TOO_MANY = 3
REMOTE = 'make remote CMD="./factory/check.sh"'
GENERIC = frozenset({"__init__", "main", "util", "utils", "common", "helpers"})


RAN = re.compile(r"^Ran (\d+) tests?", re.M)


def note_tests_ran(count: int) -> None:
    # why: make ready's tests row says how many tests ran; run_progress.extras reads this file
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
        mod = mod[:-1] if p.stem == "__init__" else mod
        if len(mod) >= 2:
            parent, leaf = re.escape(mod[-2]), re.escape(mod[-1])
            forms += [rf"(?<!\w){parent}\.{leaf}\b", rf"\bfrom\s+[\w.]*\b{parent}\s+import\s+[^\n]*\b{leaf}\b"]
    if p.stem not in GENERIC and p.name not in shared:
        forms.append(rf"(?<![\w.-]){re.escape(p.name)}(?![\w-])")
        if path.endswith(".py"):
            forms.append(rf"\b(?:import|from)\s+{re.escape(p.stem)}\b")
    return re.compile("|".join(forms))


def shared_names(root: Path) -> set[str]:
    seen = Counter(Path(f).name for f in git_lines(root, "ls-files", *(f"*{s}" for s in CODE)))
    return {name for name, count in seen.items() if count > 1}


def tests_for_code(
    code: list[str],
    test_files: list[str],
    root: Path,
    read: Callable[[Path], str] = lambda p: p.read_text("utf-8"),
    shared: Collection[str] = (),
) -> list[str]:
    patterns = [names(p, shared) for p in code]
    wanted = set(code)
    found = []
    for rel in test_files:
        if rel in wanted or wanted & changed_kind.import_closure(rel, root):
            found.append(rel)
            continue
        try:
            text = read(root / rel)
        except (OSError, UnicodeDecodeError):
            continue
        if any(p.search(text) for p in patterns):
            found.append(rel)
    return found


def test_files(root: Path, changed: Iterable[str] = ()) -> list[str]:
    tracked = git_lines(root, "ls-files", "*tests/test_*.py")
    new = [p for p in changed if re.search(r"tests/test_[^/]*\.py$", p) and p not in tracked]
    return [t for t in tracked + new if not t.startswith(data_tests.LEFT_OUT) and (root / t).is_file()]


def select(
    paths: Iterable[str], root: Path = ROOT, graph: Callable[[Path], dict] = data_tests.load_graph
) -> tuple[list[str], list[str]]:
    paths = [p for p in paths if not p.startswith(data_tests.LEFT_OUT) and not (root / p).is_dir()]
    code = [p for p in paths if p.endswith(CODE)]
    all_tests = test_files(root, paths)
    found = tests_for_code(code, all_tests, root, shared=shared_names(root)) if code else []
    data = [p for p in paths if p not in code]
    if data:
        g = graph(root)
        found += [t for t in data_tests.tests_for(data_tests.data_files(data, g), g, all_tests) if t not in found]
    return sorted(found), code + data


def main(argv: list[str] | None = None, root: Path = ROOT, run=data_tests.run_test) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", nargs="*", help="the changed paths (default: this checkout's against --base)")
    parser.add_argument("--base", default="origin/main", help="the branch to diff against")
    parser.add_argument("--list", action="store_true", help="print the test files, run none")
    parser.add_argument("--limit", type=int, default=int(os.environ.get("HART_LOCAL_TESTS_MAX") or LIMIT))
    parser.add_argument(
        "--over-limit-ok",
        action="store_true",
        help="more tests than --limit exit 0 with the line (make ready: its heavy run or CI runs the suites)",
    )
    parser.add_argument("--quiet", action="store_true", help="print the failures and the last line only")
    args = parser.parse_args(argv)
    try:
        paths = args.paths or changed_files(root, args.base)
    except ChangedFilesError as e:
        print(f"changed tests: git cannot say what changed ({e})", file=sys.stderr)
        return 2
    tests, read = select(paths, root)
    if not tests:
        print(f"changed tests: none ({len(read)} changed file(s), no test file imports or names them)")
        return 0
    if args.list:
        print("\n".join(tests))
        return 0
    if len(tests) > args.limit:
        print(
            f"changed tests: {len(tests)} test files over the local limit of {args.limit}; not run on the Mac. "
            f"Run the suites on Windows: {REMOTE} (or --limit N)"
        )
        return 0 if args.over_limit_ok else EXIT_TOO_MANY
    main_root = main_checkout(root) if any(t.startswith(data_tests.OPS) for t in tests) else None
    with ThreadPoolExecutor(workers()) as pool:
        results = list(pool.map(lambda t: run(t, root, main=main_root), tests))
    for rel, (ok, output) in zip(tests, results, strict=True):
        if not ok or not args.quiet:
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
