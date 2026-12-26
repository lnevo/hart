from __future__ import annotations

import csv
import os
import re
import shlex
import signal
import subprocess
import threading
import time
from pathlib import Path, PurePosixPath

from ship_base import MAKE_VARS, PY, ShipError, paths, say

FOLDERS = "factory/ci/unit_folders.csv"
SOLO = "factory/ci/unit_solo.txt"
GENERIC = frozenset({"README.md", "__init__.py", "index.html"})
TIMEOUT = 900
FAILED = re.compile(r"^--- (.+) FAILED \(", re.M)
HEAVY = ("factory/agent/capacity.py", "heavy", "--")
TAKEN = "named tests: heavy slot taken"
GRACE = 30


def is_test(name: str) -> bool:
    p = PurePosixPath(name)
    return "tests" in p.parts[:-1] and p.name.startswith("test_") and p.suffix == ".py"


def needles(touched: list[str], tracked: list[str]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    shared = {PurePosixPath(name).name for name in set(tracked) - set(touched)}
    text: dict[str, set[str]] = {}
    word: dict[str, set[str]] = {}
    for f in touched:
        text.setdefault(f, set()).add(f)
        p = PurePosixPath(f)
        if p.name in GENERIC or p.name in shared:
            continue
        text.setdefault(p.name, set()).add(f)
        if p.suffix == ".py":
            word.setdefault(p.stem, set()).add(f)
    return text, word


def grep(repo: Path, rev: str, found: dict[str, set[str]], whole: bool) -> dict[str, set[str]]:
    if not found:
        return {}
    prefix = f"{rev}:" if rev else ""
    argv = ["git", "grep", "-o", "-I", "-F", "--no-line-number", "--no-column", *(["-w"] if whole else [])]
    argv += [a for n in found for a in ("-e", n)] + ([rev] if rev else []) + ["--", ":(glob)**/tests/**/test_*.py"]
    done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, timeout=300)
    if done.returncode not in (0, 1):
        raise ShipError(f"named tests: git grep failed ({done.returncode}): {done.stderr.strip()[-400:]}")
    hits: dict[str, set[str]] = {}
    for line in done.stdout.splitlines():
        name, _, match = line.removeprefix(prefix).partition(":")
        if is_test(name) and match in found:
            hits.setdefault(name, set()).update(found[match])
    return hits


def pick(repo: Path, base: str, rev: str = "") -> tuple[list[str], set[str], list[str]]:
    head = rev or "HEAD"
    touched = paths(repo, "diff", "--name-only", "--no-renames", base, head)
    tracked = paths(repo, "ls-tree", "-r", "--name-only", head)
    text, word = needles(touched, tracked)
    hits = grep(repo, rev, text, False)
    for name, files in grep(repo, rev, word, True).items():
        hits.setdefault(name, set()).update(files)
    alive = set(tracked)
    own = {f for f in touched if is_test(f) and f in alive}
    named = set().union(*hits.values()) if hits else set()
    return sorted(own | set(hits)), named | own, touched


def folder_jobs(repo: Path) -> dict[str, str]:
    try:
        with (repo / FOLDERS).open(newline="", encoding="utf-8") as handle:
            rows = {r["folder"]: r["job"] for r in csv.DictReader(handle)}
    except (OSError, KeyError, csv.Error) as exc:
        raise ShipError(f"named tests: cannot read {FOLDERS}: {exc}") from exc
    if not rows:
        raise ShipError(f"named tests: {FOLDERS} lists no folder")
    return rows


def solo_jobs(repo: Path) -> frozenset[str]:
    try:
        lines = (repo / SOLO).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return frozenset()
    except OSError as exc:
        raise ShipError(f"named tests: cannot read {SOLO}: {exc}") from exc
    return frozenset(line for line in lines if line and not line.startswith("#"))


def ere(text: str) -> str:
    return re.sub(r"([][.*+?(){}|^$\\])", r"\\\1", text)


def only(tests: list[str], jobs: dict[str, str], solo: frozenset[str] = frozenset()) -> tuple[str, list[str]]:
    by_job: dict[str, set[str]] = {}
    tiny: set[str] = set()
    lost = []
    for t in tests:
        p = PurePosixPath(t)
        if (job := jobs.get(str(p.parent))) is None:
            lost.append(t)
            continue
        by_job.setdefault(job, set()).add(p.stem)
        if f"{job} {p.stem}" not in solo:
            tiny.add(job)
    parts = []
    for j, stems in sorted(by_job.items()):
        alts = [f" (.*[ (])?({'|'.join(ere(s) for s in sorted(stems))})([ .)].*)?"]
        alts += [" tiny"] if j in tiny else []
        parts.append(f"^{ere(j)}({'|'.join([*alts, ' skipped \\(.*\\)'])})?$")
    return "|".join(parts), lost


def run_tests(repo: Path, base: str) -> None:
    began = time.monotonic()
    tests, named, touched = pick(repo, base)
    if not tests:
        say(f"named tests: no test file names any of the {len(touched)} changed file(s)")
        return
    regex, lost = only(tests, folder_jobs(repo), solo_jobs(repo))
    if lost:
        say(f"named tests: no CI job runs {' '.join(lost)}")
    if not regex:
        say(f"named tests: {len(tests)} test file(s) name {len(named)} changed file(s); none is in a CI job")
        return
    replay = f"CHECK_GUARDS=elsewhere CHECK_ONLY={shlex.quote(regex)} ./factory/check.sh"
    env = {k: v for k, v in os.environ.items() if k not in MAKE_VARS} | {
        "PY": PY,
        "CHECK_GUARDS": "elsewhere",
        "CHECK_ONLY": regex,
    }
    out, code = run_check(repo, env)
    seconds = time.monotonic() - began
    say(f"named tests: {len(tests)} test file(s) name {len(named)} changed file(s); {seconds:.0f} s")
    if code != 0:
        failed = FAILED.findall(out) or ["(no job named; the output's end is below)"]
        raise ShipError(
            f"named tests failed, so nothing was pushed; failed: {', '.join(dict.fromkeys(failed))}\n"
            f"replay: {replay}\n(the same command on a main checkout shows whether main fails too)\n"
            f"{out.strip()[-3000:]}"
        )


def stop(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        end = time.monotonic() + GRACE
        while time.monotonic() < end:
            proc.poll()
            os.killpg(proc.pid, 0)
            time.sleep(0.2)
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def run_check(repo: Path, env: dict[str, str]) -> tuple[str, int]:
    argv = [PY, *HEAVY, "sh", "-c", f'echo "{TAKEN}"; exec ./factory/check.sh']
    proc = subprocess.Popen(
        argv, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
    )
    lines: list[str] = []
    taken = threading.Event()

    def read() -> None:
        for line in proc.stdout or ():
            lines.append(line)
            if line.startswith(TAKEN):
                taken.set()
            elif line.startswith("capacity:") and not taken.is_set():
                say(f"named tests: {line.strip()}")

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        end = time.monotonic() + TIMEOUT
        while not taken.is_set() and proc.poll() is None and time.monotonic() < end:
            time.sleep(0.2)
        if not taken.is_set() and proc.poll() is None:
            stop(proc)
            raise ShipError(f"named tests: no heavy slot within {TIMEOUT} s, so nothing was pushed (make capacity)")
        try:
            code = proc.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            stop(proc)
            code = -1
            lines.append(f"\ncheck.sh did not finish in {TIMEOUT} s\n")
    except KeyboardInterrupt:
        stop(proc)
        raise
    reader.join(10)
    return "".join(lines), code
