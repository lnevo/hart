#!/usr/bin/env hart-python
"""Seeded mutants on chosen lines and the tests that kill each: wiki/projects/repo-trim.md (T0)."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import tokenize
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import data_tests
import random_order
from unit_env import unit_env

OUT = Path.home() / ".cache/hart/trim/t0"
PENDING = "mutant_pending.json"
SWAPS = {
    "==": "!=",
    "!=": "==",
    "<": ">=",
    ">=": "<",
    ">": "<=",
    "<=": ">",
    "+": "-",
    "-": "+",
    "and": "or",
    "or": "and",
    "True": "False",
    "False": "True",
    "break": "continue",
    "continue": "break",
}
# why: about 30 minutes on the Windows box at a few seconds per test process
COUNT = 150
MAX_TESTS = 4
MINUTES = 30.0
TEST_TIMEOUT = 120.0


class MutantError(Exception):
    pass


@dataclass(frozen=True)
class Mutation:
    path: str
    line: int
    col: int
    before: str
    after: str

    @property
    def id(self) -> str:
        return f"{self.path}:{self.line}:{self.col}:{self.before} to {self.after}"

    def apply(self, text: str) -> str:
        lines = text.splitlines(keepends=True)
        row = lines[self.line - 1]
        if row[self.col : self.col + len(self.before)] != self.before:
            raise MutantError(f"{self.id}: the line no longer holds {self.before!r}")
        lines[self.line - 1] = row[: self.col] + self.after + row[self.col + len(self.before) :]
        return "".join(lines)


@dataclass
class Result:
    id: str
    path: str
    line: int
    before: str
    after: str
    tests: list[str]
    status: str = "not run"
    killed_by: list[str] = field(default_factory=list)
    timed_out: list[str] = field(default_factory=list)


def is_test(path: str) -> bool:
    parts = path.split("/")
    return "tests" in parts[:-1] or parts[-1].startswith("test_")


def candidates(path: str, text: str, line: int) -> list[Mutation]:
    out = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    for tok in tokens:
        if tok.start[0] != line or tok.end[0] != line:
            continue
        if tok.type in (tokenize.OP, tokenize.NAME) and tok.string in SWAPS:
            out.append(Mutation(path, line, tok.start[1], tok.string, SWAPS[tok.string]))
        elif tok.type == tokenize.NUMBER and tok.string.isdigit():
            out.append(Mutation(path, line, tok.start[1], tok.string, str(int(tok.string) + 1)))
    return out


def compiles(text: str) -> bool:
    try:
        compile(text, "<mutant>", "exec")
    except (SyntaxError, ValueError):
        return False
    return True


def lines_from_coverage(data: dict, only_tests: set[str] | None) -> dict[tuple[str, int], list[str]]:
    out: dict[tuple[str, int], list[str]] = {}
    for path, fd in sorted(data.get("files", {}).items()):
        if is_test(path) or not path.endswith(".py"):
            continue
        for ln, ctxs in (fd.get("contexts") or {}).items():
            tests = sorted({c for c in ctxs if c})
            if tests and (only_tests is None or only_tests & set(tests)):
                out[(path, int(ln))] = tests
    return out


def lines_from_list(text: str) -> dict[tuple[str, int], list[str]]:
    out: dict[tuple[str, int], list[str]] = {}
    for row in text.splitlines():
        words = row.split()
        if not words or words[0].startswith("#"):
            continue
        path, _, ln = words[0].rpartition(":")
        if not path or not ln.isdigit() or len(words) < 2:
            raise MutantError(f"want 'path:line test_id ...', got {row!r}")
        out[(path, int(ln))] = sorted(set(words[1:]))
    return out


def redundant_tests(path: Path) -> set[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        return {row["test_id"] for row in csv.DictReader(fh)}


def suite_of(test_id: str, root: Path, suites: Sequence[str]) -> str | None:
    parts = test_id.split(".")
    for folder in suites:
        for k in range(len(parts) - 1, 0, -1):
            if (root / folder / Path(*parts[:k])).with_suffix(".py").is_file():
                return folder
    return None


def draw(
    lines: dict[tuple[str, int], list[str]], root: Path, count: int, seed: int, max_tests: int
) -> list[tuple[Mutation, list[str]]]:
    texts: dict[str, str] = {}
    pool: list[tuple[Mutation, list[str]]] = []
    for (path, ln), tests in sorted(lines.items()):
        if path not in texts:
            try:
                texts[path] = (root / path).read_text(encoding="utf-8")
            except OSError:
                texts[path] = ""
        pool += [(m, tests) for m in candidates(path, texts[path], ln)]
    rng = random.Random(seed)
    rng.shuffle(pool)
    picked: list[tuple[Mutation, list[str]]] = []
    for mutation, tests in pool:
        if len(picked) >= count:
            break
        if compiles(mutation.apply(texts[mutation.path])):
            chosen = sorted(tests) if len(tests) <= max_tests else sorted(rng.sample(sorted(tests), max_tests))
            picked.append((mutation, chosen))
    return picked


def from_replay(data: dict) -> list[tuple[Mutation, list[str]]]:
    out = []
    for m in data.get("mutants", []):
        path, line, col, swap = m["id"].rsplit(":", 3)
        before, after = swap.split(" to ", 1)
        out.append((Mutation(path, int(line), int(col), before, after), list(m["tests"])))
    return out


Runner = Callable[[str, str], str]


@dataclass(frozen=True)
class Workspace:
    root: Path
    out: Path
    suites: Sequence[str]
    runner: Runner


def run_test(root: Path, folder: str, test_id: str, timeout: float = TEST_TIMEOUT) -> str:
    py = random_order.interpreter(folder, root)
    if py is None:
        return "error"
    env = unit_env(os.environ)
    env["JMRI_LAYOUT"] = "hart"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory() as cache:
        # why: a mutant the same size as its line within one second would reuse the cached original's bytecode
        env["PYTHONPYCACHEPREFIX"] = cache
        try:
            done = subprocess.run(
                [py, "-m", "unittest", "-q", test_id],
                cwd=root / folder,
                env=env,
                capture_output=True,
                timeout=timeout,
                check=False,  # why: the exit code is the verdict
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        except OSError:
            return "error"
    return "pass" if done.returncode == 0 else "fail"


def is_clean(root: Path, path: str) -> bool:
    try:
        done = subprocess.run(
            ["git", "status", "--porcelain", "--", path], cwd=root, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return done.stdout.strip() == "" and (root / path).is_file()


def head(root: Path) -> str:
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    return done.stdout.strip()


def restore(out: Path, root: Path) -> str:
    note = out / PENDING
    if not note.is_file():
        return "nothing to restore"
    rec = json.loads(note.read_text(encoding="utf-8"))
    target = root / rec["path"]
    now = target.read_text(encoding="utf-8")
    if now == rec["mutant"]:
        target.write_text(rec["original"], encoding="utf-8")
    elif now != rec["original"]:
        raise MutantError(f"{rec['path']} matches neither the mutant nor the original; left as it is, see {note}")
    note.unlink()
    return f"restored {rec['path']}"


def run_mutant(ws: Workspace, mutation: Mutation, tests: list[tuple[str, str]], res: Result) -> None:
    target = ws.root / mutation.path
    original = target.read_text(encoding="utf-8")
    mutant = mutation.apply(original)
    note = ws.out / PENDING
    note.write_text(json.dumps({"path": mutation.path, "original": original, "mutant": mutant}), encoding="utf-8")
    try:
        target.write_text(mutant, encoding="utf-8")
        for folder, test_id in tests:
            verdict = ws.runner(folder, test_id)
            if verdict == "fail":
                res.killed_by.append(test_id)
            elif verdict == "timeout":
                res.timed_out.append(test_id)
    finally:
        target.write_text(original, encoding="utf-8")
        note.unlink(missing_ok=True)
    res.status = "killed" if res.killed_by or res.timed_out else "survived"


def sample(picked: list[tuple[Mutation, list[str]]], ws: Workspace, minutes: float) -> tuple[list[Result], list[str]]:
    if (ws.out / PENDING).is_file():
        raise MutantError(f"{ws.out / PENDING} is left from a stopped run: run with --restore first")
    for path in sorted({m.path for m, _ in picked}):
        if not is_clean(ws.root, path):
            raise MutantError(f"{path}: not a clean tracked file here (uncommitted changes or untracked); refused")
    baseline: dict[str, str] = {}
    unusable: list[str] = []
    for test_id in sorted({t for _, ts in picked for t in ts}):
        folder = suite_of(test_id, ws.root, ws.suites)
        if folder is None or ws.runner(folder, test_id) != "pass":
            unusable.append(test_id)
        else:
            baseline[test_id] = folder
    start = time.monotonic()
    results = []
    for mutation, tests in picked:
        usable = [(baseline[t], t) for t in tests if t in baseline]
        res = Result(mutation.id, mutation.path, mutation.line, mutation.before, mutation.after, [t for _, t in usable])
        results.append(res)
        if not usable:
            res.status = "no tests"
        elif time.monotonic() - start < minutes * 60:
            run_mutant(ws, mutation, usable, res)
    return results, unusable


def summary(results: Iterable[Result]) -> str:
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    return ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "no mutants"


def _stop(signum: int, frame: object) -> None:
    raise KeyboardInterrupt(f"signal {signum}")


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--coverage-json", type=Path, help="coverage json --show-contexts output")
    src.add_argument("--lines", type=Path, help='a file of "path:line test_id ..." rows')
    src.add_argument("--replay", type=Path, help="an earlier result: the same mutants and tests again")
    src.add_argument("--restore", action="store_true", help="put back a file a stopped run left mutated")
    ap.add_argument("--redundant", type=Path, help="redundant.csv: only lines its tests cover")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--count", type=int, default=COUNT, help=f"mutants to draw (default {COUNT})")
    ap.add_argument("--max-tests", type=int, default=MAX_TESTS, help=f"tests run per mutant (default {MAX_TESTS})")
    ap.add_argument("--minutes", type=float, default=MINUTES, help="no new mutant starts after this")
    ap.add_argument("--suite", action="append", default=[], help="a test folder (default: random_order's suites)")
    ap.add_argument("--out", type=Path, default=OUT, help=f"result folder (default {OUT})")
    args = ap.parse_args(argv)
    if root == ROOT and sys.platform == "darwin" and data_tests.main_checkout(root) == root.resolve():
        ap.error("the Mac's main checkout is shared and read-only: run in a worktree or with make remote")
    out = args.out.expanduser().resolve()
    if out == root.resolve() or root.resolve() in out.parents:
        ap.error(f"--out {out} is inside the repo; results go outside it")
    out.mkdir(parents=True, exist_ok=True)
    suites = args.suite or list(random_order.SUITES)
    signal.signal(signal.SIGTERM, _stop)
    try:
        if args.restore:
            print(restore(out, root))
            return 0
        if args.replay:
            picked = from_replay(json.loads(args.replay.read_text(encoding="utf-8")))
        else:
            if args.coverage_json:
                only = redundant_tests(args.redundant) if args.redundant else None
                lines = lines_from_coverage(json.loads(args.coverage_json.read_text(encoding="utf-8")), only)
            else:
                lines = lines_from_list(args.lines.read_text(encoding="utf-8"))
            picked = draw(lines, root, args.count, args.seed, args.max_tests)
        ws = Workspace(root, out, suites, lambda folder, t: run_test(root, folder, t))
        results, unusable = sample(picked, ws, args.minutes)
    except (MutantError, OSError, ValueError, KeyError) as e:
        print(f"mutant_sample: {e}", file=sys.stderr)
        return 1
    dest = out / f"mutants-{args.seed}.json"
    record = {
        "commit": head(root),
        "seed": args.seed,
        "count": args.count,
        "tests_not_passing_before": unusable,
        "mutants": [asdict(r) for r in results],
    }
    dest.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(f"{len(results)} mutants: {summary(results)}; {len(unusable)} tests skipped (not passing unmutated)")
    print(f"wrote {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
