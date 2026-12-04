#!/usr/bin/env python3
"""Changed-only unit tests for make static TESTS=changed: docs/pipeline-map/checks-and-remote.md."""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools" / "ci"), str(ROOT / "tools" / "audit")]
import changed_kind  # noqa: E402
import data_tests  # noqa: E402
from portal_inputs import ChangedFilesError, changed_files, git_lines  # noqa: E402

CODE = (".py", ".sh", ".js")
LIMIT = 40
EXIT_TOO_MANY = 3
REMOTE = 'make remote CMD="./tools/check.sh"'


def workers() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def names(path: str) -> re.Pattern[str]:
    base = re.escape(Path(path).name)
    stem = re.escape(Path(path).stem)
    form = rf"(?<![\w.-]){base}(?![\w-])"
    if path.endswith(".py"):
        form += rf"|\b(?:import|from)\s+{stem}\b"
    return re.compile(form)


def tests_for_code(code: list[str], test_files: list[str], root: Path,
                   read: Callable[[Path], str] = lambda p: p.read_text("utf-8")) -> list[str]:
    patterns = [names(p) for p in code]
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
    return [t for t in tracked + new if not t.startswith(data_tests.LEFT_OUT)]


def select(paths: Iterable[str], root: Path = ROOT,
           graph: Callable[[Path], dict] = data_tests.load_graph) -> tuple[list[str], list[str]]:
    paths = [p for p in paths if not p.startswith(data_tests.LEFT_OUT) and (root / p).is_file()]
    code = [p for p in paths if p.endswith(CODE)]
    all_tests = test_files(root, paths)
    found = tests_for_code(code, all_tests, root) if code else []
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
        print(f"changed tests: {len(tests)} test files over the local limit of {args.limit}; not run on the Mac. "
              f"Run the suites on Windows: {REMOTE} (or --limit N)")
        return EXIT_TOO_MANY
    main_root = data_tests.main_checkout(root) if any(t.startswith(data_tests.OPS) for t in tests) else None
    with ThreadPoolExecutor(workers()) as pool:
        results = list(pool.map(lambda t: run(t, root, main=main_root), tests))
    for rel, (ok, output) in zip(tests, results):
        print(f"{'ok' if ok else 'FAILED'} {rel}")
        if not ok:
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-data_tests.TAIL:]))
    failed = [t for t, (ok, _) in zip(tests, results) if not ok]
    if failed:
        print(f"changed tests: {len(failed)} of {len(tests)} failed: {' '.join(failed)}")
        return 1
    print(f"changed tests: {len(tests)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
