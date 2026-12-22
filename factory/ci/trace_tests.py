#!/usr/bin/env hart-python
"""Each unit test module run under the trace_open.c shim: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit", "factory/agent")
import changed_tests
import random_order
from unit_env import unit_env

SHIM = Path(__file__).with_name("trace_open.c")
SCRIPT_SUFFIXES = (".py", ".sh", ".js", ".bash")
TIMEOUT = 1200.0


@dataclass
class Image:
    argv: list[str]
    cwd: str


@dataclass
class Proc:
    ppid: int = 0
    images: list[Image] = field(default_factory=list)
    opens: list[tuple[str, str, int]] = field(default_factory=list)  # why: (O file or D folder, path, image index)


@dataclass
class Repo:
    root: str  # why: real path, as the shim's paths resolve
    tracked: frozenset[str]
    gitlinks: tuple[str, ...]
    dirs: frozenset[str]

    @classmethod
    def at(cls, root: Path) -> Repo:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z"], capture_output=True, check=True).stdout
        entries = [e.decode("utf-8", "surrogateescape").split("\t", 1) for e in out.split(b"\0") if e]
        files = frozenset(path for _, path in entries)
        links = tuple(path for meta, path in entries if meta.startswith("160000"))
        dirs = frozenset(str(parent) for f in files for parent in Path(f).parents if str(parent) != ".")
        return cls(os.path.realpath(root), files, links, dirs)

    def rel(self, path: str, kind: str = "O") -> str | None:
        real = os.path.realpath(path)
        if not real.startswith(self.root + "/"):
            return None
        rel = real[len(self.root) + 1 :]
        if kind == "D":
            return rel if rel in self.dirs else None
        parts = rel.split("/")
        if len(parts) >= 2 and parts[-2] == "__pycache__" and parts[-1].endswith(".pyc"):
            rel = "/".join([*parts[:-2], parts[-1].split(".", 1)[0] + ".py"])
        if rel in self.tracked:
            return rel
        return next((g for g in self.gitlinks if rel.startswith(g + "/")), None)


def parse_logs(folder: Path) -> dict[int, Proc]:
    procs: dict[int, Proc] = {}
    for log in folder.glob("*.log"):
        proc = procs.setdefault(int(log.stem), Proc())
        for line in log.read_text("utf-8", errors="surrogateescape").splitlines():
            kind, _, rest = line.partition("\t")
            if kind == "P":
                proc.ppid = proc.ppid or int(rest)
            elif kind == "E":
                cwd, _, argv = rest.partition("\t")
                proc.images.append(Image(argv.split("\x1f"), cwd))
            elif kind in ("O", "D"):
                proc.opens.append((kind, rest, max(0, len(proc.images) - 1)))
    return procs


def scripts(image: Image, repo: Repo) -> list[str]:
    found = []
    for arg in image.argv:
        if "/" in arg or arg.endswith(SCRIPT_SUFFIXES):
            rel = repo.rel(os.path.join(image.cwd, arg))
            if rel and rel not in found:
                found.append(rel)
    return found


def chains(procs: Mapping[int, Proc], root_pid: int, repo: Repo) -> dict[tuple[int, int], list[str]]:
    # why: (pid, image) -> the repo scripts run between the test process and that image, outermost first
    memo: dict[tuple[int, int], list[str]] = {}

    def of(pid: int, image: int, seen: frozenset[int] = frozenset()) -> list[str]:
        if (pid, image) in memo:
            return memo[(pid, image)]
        proc = procs.get(pid)
        if proc is None or pid == root_pid or pid in seen:
            return []
        parent = procs.get(proc.ppid)
        head = of(proc.ppid, max(0, len(parent.images) - 1), seen | {pid}) if parent else []
        out = list(head)
        for img in proc.images[: image + 1]:
            for s in scripts(img, repo):
                if not out or out[-1] != s:
                    out.append(s)
        memo[(pid, image)] = out
        return out

    for pid, proc in procs.items():
        for i in range(max(1, len(proc.images))):
            of(pid, i)
    return memo


def reads_of(procs: Mapping[int, Proc], root_pid: int, repo: Repo) -> tuple[dict[str, list[str]], list[str]]:
    # why: each tracked file read, with its shortest chain; and the tracked folders listed
    via = chains(procs, root_pid, repo)
    reads: dict[str, list[str]] = {}
    listed: set[str] = set()
    for pid, proc in procs.items():
        for kind, path, image in proc.opens:
            rel = repo.rel(path, kind)
            if rel is None:
                continue
            if kind == "D":
                listed.add(rel)
                continue
            chain = list(via.get((pid, image), []))
            while chain and chain[-1] == rel:
                chain.pop()
            if rel not in reads or len(chain) < len(reads[rel]):
                reads[rel] = chain
    return dict(sorted(reads.items())), sorted(listed)


def suite_of(test: str, suites: Iterable[str]) -> str | None:
    hits = [s for s in suites if test.startswith(s + "/")]
    return max(hits, key=len) if hits else None


def modules(root: Path) -> list[tuple[str, str]]:
    suites = [s for s in random_order.SUITES if s not in random_order.NOT_RUN]
    found = [(t, suite_of(t, suites)) for t in changed_tests.test_files(root)]
    return [(t, s) for t, s in found if s]


def compile_shim(folder: Path) -> Path:
    out = folder / "trace_open.so"
    subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-o", str(out), str(SHIM), "-ldl"], check=True)
    return out


def trace_one(test: str, suite: str, shim: Path, repo: Repo, timeout: float) -> dict:
    py = random_order.interpreter(suite, ROOT)
    if py is None:
        return {"suite": suite, "ok": None, "seconds": 0.0, "reads": {}, "listed": []}
    with tempfile.TemporaryDirectory(prefix="trace-") as logs:
        env = unit_env(os.environ)
        env.update(JMRI_LAYOUT="hart", LD_PRELOAD=str(shim), HART_TRACE_DIR=logs)
        cmd = [py, "-m", "unittest", "discover", "-b", "-q", "-s", suite, "-p", Path(test).name]
        start = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            code: int | None = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            code = None
        seconds = round(time.monotonic() - start, 1)
        reads, listed = reads_of(parse_logs(Path(logs)), proc.pid, repo)
    return {"suite": suite, "ok": code == 0, "seconds": seconds, "reads": reads, "listed": listed}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("tests", nargs="*", help="test files (default: every module of every unit suite)")
    ap.add_argument("--out", type=Path, required=True, help="write {commit, modules: {test: ...}} here as JSON")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2, help="modules side by side")
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help="seconds one module may run")
    args = ap.parse_args(argv)
    if sys.platform != "linux":
        ap.error('the shim is Linux-only: make remote CMD="./factory/ci/trace_tests.py --out ..."')
    todo = modules(ROOT)
    if args.tests:
        todo = [(t, s) for t, s in todo if t in set(args.tests)]
    repo = Repo.at(ROOT)
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout
    result: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max(1, args.jobs)) as pool:
        shim = compile_shim(Path(tmp))
        futures = {pool.submit(trace_one, t, s, shim, repo, args.timeout): t for t, s in todo}
        for n, future in enumerate(as_completed(futures), 1):
            test = futures[future]
            result[test] = future.result()
            r = result[test]
            print(f"trace {n}/{len(todo)} {test}: {len(r['reads'])} reads, ok={r['ok']}, {r['seconds']}s", flush=True)
    data = {"commit": commit.strip(), "modules": dict(sorted(result.items()))}
    args.out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    bad = sorted(t for t, r in result.items() if r["ok"] is not True)
    print(f"traced {len(result)} modules; {len(bad)} did not pass: {' '.join(bad)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
