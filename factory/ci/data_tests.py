#!/usr/bin/env hart-python
"""Run the unit tests that read the data files a change touches, so a count a test pins fails before a push.

    data_tests.py --git [--base origin/main] [--list]

The changed paths are this checkout's against its merge base with --base, plus uncommitted and untracked files
(portal_inputs.changed_files, as changed_kind.py --git reads them). A data file is a changed path whose box in
the pipeline map (derived at run time, load_graph) is `structured`. Its tests are the tracked tests/test_*.py files that name the
file (its file name in their text) and the test_<name>.py files of the scripts the map says read it. Each test file
runs as `python3 -m unittest discover -b -q -s <its folder> -p <its name>`, up to pool_size at once (the lesser of cores less two, the slots given and WORKERS), for up to
TIMEOUT seconds (a timeout fails). A test under ops/hart-ops/ runs with ops/hart-ops/.venv's Python instead (it has
numpy, python-docx and the other packages those tests import): this checkout's venv, else the main checkout's (an
isolation worktree has none of its own), else python3, and a failure then says no venv was found.

Prints one line per test file (`ok` or `FAILED`, with the last TAIL lines of a failure's output) and exits 1
naming the failed ones; --list prints the files only.
No data file changed, or none has a test: one line, exit 0. Git unable to say what changed: exit 2.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/ci")
from hartlib.core.paths import main_checkout
from portal_inputs import ChangedFilesError, changed_files, git_lines
from unit_env import unit_env

MAP = "factory/pipeline/map"  # the map's declarations; load_graph derives the map from them


def load_graph(root: Path = ROOT) -> dict:
    """The pipeline map, derived at run time (factory/repo/build_pipeline_map.py graph()). Only this checkout's."""
    if root.resolve() != ROOT:
        raise ValueError(f"the map is derived from {ROOT}, not {root}")
    spec = importlib.util.spec_from_file_location("build_pipeline_map", ROOT / "factory/repo/build_pipeline_map.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load factory/repo/build_pipeline_map.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    graph: dict = module.graph()
    return graph


WORKERS = 2  # why: the most test files at once, whatever the slots (pool_size)
TIMEOUT = 600  # seconds one test file may run
TAIL = 30  # output lines shown under a FAILED line
LEFT_OUT = ("archive/", "external/", "reference/")
OPS = "ops/hart-ops/"
OPS_PY = "ops/hart-ops/.venv/bin/python"


def data_files(paths: list[str], graph: dict) -> list[str]:
    """The paths whose pipeline-map box is structured data, and the folder box of structured data a path is under
    (factory/pipeline/map for a change to one of the map's declarations), once each."""
    structured = {n["path"].rstrip("/") for n in graph["nodes"] if n.get("kind") == "structured" and n.get("path")}
    found = [p for p in paths if p in structured]
    for p in paths:
        folder = max((s for s in structured if p.startswith(s + "/")), key=len, default=None)  # innermost
        if p not in structured and folder is not None and folder not in found:
            found.append(folder)
    return found


def tests_for(data: list[str], graph: dict, test_files: list[str], read=lambda p: p.read_text("utf-8")) -> list[str]:
    """The test files that name a data file, or are named test_<reader>.py for a script the map says reads one."""
    readers = {Path(e["to"]).stem for e in graph["edges"] if e["from"] in data and e["to"].endswith(".py")}
    names = {Path(d).name for d in data if Path(d).suffix}  # a folder box's name ("map") is no file name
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


def ops_python(root: Path, main: Path | None) -> str | None:
    """OPS_PY under `root`, else under `main`, as an absolute path (not resolved: a venv's Python finds its packages
    by the path it runs as); None when neither has one."""
    for top in (root, main):
        if top is not None and os.access(top / OPS_PY, os.X_OK):
            return str((top / OPS_PY).absolute())
    return None


def python_for(rel: str, root: Path, main: Path | None) -> tuple[str, str]:
    """The Python a test file runs with, and the note a failure carries ("" when none)."""
    if not rel.startswith(OPS):
        return sys.executable, ""
    venv = ops_python(root, main)
    if venv is None:
        return sys.executable, f"(no {OPS_PY} in this checkout or the main one: ran with {sys.executable})"
    return venv, ""


def unittest_command(python: str, root: Path) -> list[str]:
    # why: unit_timings.py is `python -m unittest` that also writes one row per test (HART_TEST_TIMINGS_LOG); -c keeps the working folder first on sys.path as -m does; a checkout without it runs plain
    timed = root / "factory/agent/unit_timings.py"
    if not timed.is_file():
        return [python, "-m", "unittest"]
    return [python, "-c", f"import runpy; runpy.run_path({str(timed)!r}, run_name='__main__')"]


def run_test(rel: str, root: Path = ROOT, timeout: float = TIMEOUT, main: Path | None = None) -> tuple[bool, str]:
    """(passed, its output); a run past `timeout` seconds fails. `main` is the main checkout, for python_for."""
    path = Path(rel)
    python, note = python_for(rel, root, main)
    try:
        done = subprocess.run(
            [*unittest_command(python, root), "discover", "-b", "-q", "-s", str(path.parent), "-p", path.name],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=unit_env(os.environ),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout:g} s" + (f"\n{note}" if note else "")
    output = done.stdout + done.stderr
    if done.returncode != 0 and note:
        output += "\n" + note
    return done.returncode == 0, output


def pool_size(slots: int | None = None, cores: int | None = None) -> int:
    default = max(1, (cores if cores is not None else os.cpu_count() or 2) - 2)
    return max(1, min(default, slots if slots else default, WORKERS))


def env_slots(env: dict[str, str] | os._Environ[str] = os.environ) -> int | None:
    value = env.get("CHECK_MAX_JOBS", "")
    return int(value) if value.isdigit() else None


def main(argv: list[str] | None = None, root: Path = ROOT, run=run_test) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--git", action="store_true", required=True, help="read this checkout's changes from git")
    parser.add_argument("--base", default="origin/main", help="the branch to diff against")
    parser.add_argument("--list", action="store_true", help="print the test files, run none")
    parser.add_argument("--slots", type=int, default=None, help="check slots to share (default: CHECK_MAX_JOBS)")
    args = parser.parse_args(argv)
    try:
        paths = changed_files(root, args.base)
    except ChangedFilesError as e:
        print(f"data tests: git cannot say what changed ({e})", file=sys.stderr)
        return 2
    graph = load_graph(root)
    data = data_files(paths, graph)
    all_tests = [t for t in git_lines(root, "ls-files", "*tests/test_*.py") if not t.startswith(LEFT_OUT)]
    tests = tests_for(data, graph, all_tests) if data else []
    if not tests:
        print(
            f"data tests: none ({len(data)} changed data file(s) and no test reads them)"
            if data
            else "data tests: no changed data file"
        )
        return 0
    if args.list:
        print("\n".join(tests))
        return 0
    main_root = main_checkout(root) if any(t.startswith(OPS) for t in tests) else None
    with ThreadPoolExecutor(pool_size(args.slots or env_slots())) as pool:
        passed = list(pool.map(lambda t: run(t, root, main=main_root), tests))
    for rel, (ok, output) in zip(tests, passed, strict=True):
        print(f"{'ok' if ok else 'FAILED'} {rel}")
        if not ok:
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-TAIL:]))
    failed = [t for t, (ok, _) in zip(tests, passed, strict=True) if not ok]
    if failed:
        print(f"data tests: {len(failed)} of {len(tests)} failed, reading {', '.join(data)}: {' '.join(failed)}")
        return 1
    print(f"data tests: {len(tests)} passed for {', '.join(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
