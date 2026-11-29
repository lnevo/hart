#!/usr/bin/env python3
"""Run the unit tests that read the data files a change touches, so a count a test pins fails before a push.

    data_tests.py --git [--base origin/main] [--list]

The changed paths are this checkout's against its merge base with --base, plus uncommitted and untracked files
(portal_inputs.changed_files, as changed_kind.py --git reads them). A data file is a changed path whose box in
docs/pipeline-map/pipeline_map.json is `structured`. Its tests are the tracked tests/test_*.py files that name the
file (its file name in their text) and the test_<name>.py files of the scripts the map says read it. Each test file
runs as `python3 -m unittest discover -b -q -s <its folder> -p <its name>`, up to WORKERS at once, for up to
TIMEOUT seconds (a timeout fails).

Prints one line per test file (`ok` or `FAILED`, with the last TAIL lines of a failure's output) and exits 1
naming the failed ones; --list prints the files only.
No data file changed, or none has a test: one line, exit 0. Git unable to say what changed: exit 2.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "audit"))
from portal_inputs import ChangedFilesError, changed_files, git_lines  # noqa: E402

MAP = "docs/pipeline-map/pipeline_map.json"
WORKERS = 8
TIMEOUT = 600         # seconds one test file may run
TAIL = 30             # output lines shown under a FAILED line
LEFT_OUT = ("external/", "reference/", "jmri/layouts/hart/parked/")


def data_files(paths: list[str], graph: dict) -> list[str]:
    """The paths whose pipeline-map box is structured data."""
    structured = {n["path"] for n in graph["nodes"] if n.get("kind") == "structured" and n.get("path")}
    return [p for p in paths if p in structured]


def tests_for(data: list[str], graph: dict, test_files: list[str], read=lambda p: p.read_text("utf-8")) -> list[str]:
    """The test files that name a data file, or are named test_<reader>.py for a script the map says reads one."""
    readers = {Path(e["to"]).stem for e in graph["edges"] if e["from"] in data and e["to"].endswith(".py")}
    names = {Path(d).name for d in data}
    found = []
    for rel in test_files:
        if Path(rel).stem.removeprefix("test_") in readers:
            found.append(rel)
            continue
        try:
            text = read(ROOT / rel)
        except (OSError, UnicodeDecodeError):
            continue
        if any(name in text for name in names):
            found.append(rel)
    return found


def run_test(rel: str, root: Path = ROOT, timeout: float = TIMEOUT) -> tuple[bool, str]:
    """(passed, its output); a run past `timeout` seconds fails."""
    path = Path(rel)
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-b", "-q", "-s", str(path.parent), "-p",
                               path.name], cwd=root, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout:g} s"
    return done.returncode == 0, done.stdout + done.stderr


def main(argv: list[str] | None = None, root: Path = ROOT, run=run_test) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--git", action="store_true", required=True, help="read this checkout's changes from git")
    parser.add_argument("--base", default="origin/main", help="the branch to diff against")
    parser.add_argument("--list", action="store_true", help="print the test files, run none")
    args = parser.parse_args(argv)
    try:
        paths = changed_files(root, args.base)
    except ChangedFilesError as e:
        print(f"data tests: git cannot say what changed ({e})", file=sys.stderr)
        return 2
    graph = json.loads((root / MAP).read_text(encoding="utf-8"))
    data = data_files(paths, graph)
    all_tests = [t for t in git_lines(root, "ls-files", "*tests/test_*.py") if not t.startswith(LEFT_OUT)]
    tests = tests_for(data, graph, all_tests) if data else []
    if not tests:
        print(f"data tests: none ({len(data)} changed data file(s) and no test reads them)" if data
              else "data tests: no changed data file")
        return 0
    if args.list:
        print("\n".join(tests))
        return 0
    with ThreadPoolExecutor(WORKERS) as pool:
        passed = list(pool.map(lambda t: run(t, root), tests))
    for rel, (ok, output) in zip(tests, passed):
        print(f"{'ok' if ok else 'FAILED'} {rel}")
        if not ok:
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-TAIL:]))
    failed = [t for t, (ok, _) in zip(tests, passed) if not ok]
    if failed:
        print(f"data tests: {len(failed)} of {len(tests)} failed, reading {', '.join(data)}: {' '.join(failed)}")
        return 1
    print(f"data tests: {len(tests)} passed for {', '.join(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
