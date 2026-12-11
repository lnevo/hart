#!/usr/bin/env hart-python
"""Per-line coverage records for a test trim, read by factory/audit/tests_held.py: wiki/projects/repo-trim.md (T1)."""

from __future__ import annotations

import argparse
import difflib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/audit")
import check_habits
import domains
import ratchet_base
import tests_held

TRIM_ENV = "HART_TRIM_DIR"
RECORD = "coverage.json"
# why: gitignored or submodule trees some suites need; git archive leaves them out, so the copy links the checkout's
LINKS = ("ops/hart-ops/.venv", "external/model-railroad-skills")
SKIPPED = re.compile(r"^(\S+) skipped: ", re.M)
SHOWN = 8
State = Literal["held", "fell", "unknown"]
Arc = tuple[int, int]


class TrimError(Exception):
    pass


class FileCov(NamedTuple):
    statements: int
    lines: frozenset[int]
    branch_total: int
    branches: frozenset[Arc]


class Record(NamedTuple):
    sha: str
    suites: tuple[str, ...]
    skipped: tuple[str, ...]
    branch: bool
    files: dict[str, FileCov]


class Verdict(NamedTuple):
    state: State
    lines: list[str]


def trim_dir() -> Path:
    named = os.environ.get(TRIM_ENV, "").strip()
    return Path(named) if named else Path.home() / ".cache/hart/trim"


def record_path(sha: str, folder: Path | None = None) -> Path:
    return (folder or trim_dir()) / sha / RECORD


def _file(entry: dict) -> FileCov:
    arcs = frozenset((int(a), int(b)) for a, b in entry["branches"])
    return FileCov(int(entry["statements"]), frozenset(map(int, entry["lines"])), int(entry["branch_total"]), arcs)


def load_record(path: Path) -> Record:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        files = {str(p): _file(e) for p, e in data["files"].items() if not check_habits.is_test(str(p))}
        return Record(str(data["sha"]), tuple(data["suites"]), tuple(data["skipped"]), bool(data["branch"]), files)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise TrimError(f"cannot read the coverage record {path}: {err}") from err


def line_map(was: str, now: str) -> dict[int, int]:
    matcher = difflib.SequenceMatcher(None, was.splitlines(), now.splitlines(), autojunk=False)
    return {a + i + 1: b + i + 1 for a, b, n in matcher.get_matching_blocks() for i in range(n)}


def _moved_arc(arc: Arc, moved: dict[int, int]) -> Arc | None:
    # why: coverage.py writes an exit arc's end as minus the code object's first line
    ends = [moved.get(abs(n)) for n in arc]
    if ends[0] is None or ends[1] is None:
        return None
    return (ends[0] * (1 if arc[0] > 0 else -1), ends[1] * (1 if arc[1] > 0 else -1))


def ranges(numbers: Iterable[int]) -> str:
    runs: list[list[int]] = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    shown = [f"{a}-{b}" if b > a else str(a) for a, b in runs[:SHOWN]]
    return ", ".join(shown) + (f" and {len(runs) - SHOWN} more" if len(runs) > SHOWN else "")


def lost(
    base: Record,
    head: Record,
    owner: Callable[[str], str],
    in_head: Callable[[str], bool],
    moved: Callable[[str], dict[int, int] | None],
) -> list[str]:
    out = []
    for path, was in sorted(base.files.items()):
        now = head.files.get(path)
        if now is None and not in_head(path):
            continue
        now = now or FileCov(0, frozenset(), 0, frozenset())
        shift = moved(path)
        if shift is None:
            gone_lines = set(was.lines - now.lines)
            gone_arcs = set(was.branches - now.branches)
        else:
            gone_lines = {n for n in was.lines if n in shift and shift[n] not in now.lines}
            arcs = {a: _moved_arc(a, shift) for a in was.branches}
            gone_arcs = {a for a, m in arcs.items() if m is not None and m not in now.branches}
        if gone_lines:
            out.append(f"{owner(path)}: {path}: line(s) {ranges(gone_lines)} ran at the base and run in no test now")
        if gone_arcs and base.branch and head.branch:
            shown = ", ".join(f"{a}->{b}" for a, b in sorted(gone_arcs)[:SHOWN])
            out.append(f"{owner(path)}: {path}: {len(gone_arcs)} branch(es) ({shown}) ran at the base and not now")
    return out


def by_domain(files: dict[str, FileCov], owner: Callable[[str], str]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for path, f in files.items():
        sums = out.setdefault(owner(path), [0, 0, 0, 0])
        for i, n in enumerate((f.statements, len(f.lines), f.branch_total, len(f.branches))):
            sums[i] += n
    return out


def pct(covered: int, total: int) -> str:
    return f"{100 * covered / total:.2f}% ({covered}/{total})" if total else "no lines"


def table(base: Record, head: Record, owner: Callable[[str], str]) -> str:
    was, now = by_domain(base.files, owner), by_domain(head.files, owner)
    rows = ["| domain | line before | line after | branch before | branch after |", "|---|---|---|---|---|"]
    for d in sorted(set(was) | set(now)):
        b, h = was.get(d, [0, 0, 0, 0]), now.get(d, [0, 0, 0, 0])
        br = (pct(b[3], b[2]), pct(h[3], h[2])) if base.branch and head.branch else ("not recorded",) * 2
        rows.append(f"| {d} | {pct(b[1], b[0])} | {pct(h[1], h[0])} | {br[0]} | {br[1]} |")
    return "\n".join(rows)


def domain_owner(root: Path = ROOT) -> Callable[[str], str]:
    manifest = domains.load(root / "factory/pipeline/map/domains.toml")
    return lambda path: manifest.owner(path) or domains.NO_DOMAIN


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)


def _show(root: Path, sha: str, path: str) -> str:
    done = _git(root, "show", f"{sha}:{path}")
    if done.returncode != 0:
        raise TrimError(f"git show {sha[:12]}:{path} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def _compare(root: Path, was: Record, now: Record, owner: Callable[[str], str]) -> list[str]:
    base, head = was.sha, now.sha
    diff = _git(root, "diff", "--name-only", "--no-renames", "-z", base, head)
    if diff.returncode != 0:
        raise TrimError(f"git diff {base[:12]} {head[:12]} failed: {diff.stderr.decode(errors='replace').strip()}")
    changed = set(diff.stdout.decode("utf-8", "replace").split("\0")) - {""}

    def in_head(path: str) -> bool:
        return _git(root, "cat-file", "-e", f"{head}:{path}").returncode == 0

    def moved(path: str) -> dict[int, int] | None:
        return line_map(_show(root, base, path), _show(root, head, path)) if path in changed else None

    return lost(was, now, owner, in_head, moved)


def held(root: Path, base: str, folder: Path | None = None, owner: Callable[[str], str] | None = None) -> Verdict:
    head = _git(root, "rev-parse", "--verify", "HEAD").stdout.decode().strip()
    if not head:
        return Verdict("unknown", ["git cannot name HEAD"])
    if _git(root, "diff", "--quiet", "HEAD", "--", "*.py").returncode != 0:
        return Verdict(
            "unknown", [f"the working tree's .py files differ from HEAD {head[:12]}; a record names a commit"]
        )
    try:
        records = {}
        for sha in (base, head):
            path = record_path(sha, folder)
            if not path.is_file():
                return Verdict(
                    "unknown",
                    [
                        f"no coverage record {path}; make one with `python3 factory/ci/trim_coverage.py {base[:12]} "
                        f"{head[:12]}` (every unit suite under coverage at each commit, heavy: `make capacity CAN=heavy`)"
                    ],
                )
            records[sha] = load_record(path)
        owner = owner or domain_owner(root)
        was, now = records[base], records[head]
        if (was.suites, was.skipped) != (now.suites, now.skipped):
            return Verdict(
                "unknown",
                [
                    f"the records ran different suites (base {list(was.suites) or 'all'}, skipped "
                    f"{list(was.skipped)}; head {list(now.suites) or 'all'}, skipped {list(now.skipped)}); "
                    f"measure both the same way"
                ],
            )
        fell = _compare(root, was._replace(sha=base), now._replace(sha=head), owner)
    except (TrimError, domains.DomainsError) as err:
        return Verdict("unknown", [str(err)])
    if fell:
        return Verdict("fell", fell)
    kinds = "line and branch" if was.branch and now.branch else "line (no branch data in a record)"
    return Verdict("held", [f"every {kinds} a test ran at {base[:12]} still runs, in every domain"])


def fewer(root: Path, base: str) -> bool:
    texts = check_habits.head_texts(root)
    was, changed = check_habits.base_texts(root, base, texts)
    source = ratchet_base.sources(root, base) if changed else {}
    asked: list[str] = []

    def probe() -> tuple[str, list[str]]:
        asked.append(base)
        return "held", []

    # why: check_habits.py asks for a coverage verdict exactly when this call does, so CI measures only then
    tests_held.fewer_tests(texts, was, source.values(), probe)
    return bool(asked)


def _extract(root: Path, sha: str, into: Path) -> None:
    done = _git(root, "archive", "--format=tar", sha)
    if done.returncode != 0:
        raise TrimError(f"git archive {sha[:12]} failed: {done.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
        tar.extractall(into, filter="data")
    for rel in LINKS:
        src, dst = root / rel, into / rel
        if not src.exists():
            continue
        if dst.is_dir() and not any(dst.iterdir()):
            dst.rmdir()
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(src.resolve(), target_is_directory=True)


def _files(report: dict, tree: Path) -> dict[str, dict]:
    out = {}
    for path, entry in report.get("files", {}).items():
        rel = os.path.relpath(path, tree) if os.path.isabs(path) else path
        if check_habits.is_test(rel):
            continue
        s = entry["summary"]
        out[rel] = {
            "statements": s["num_statements"],
            "lines": sorted(entry.get("executed_lines", [])),
            "branch_total": s.get("num_branches", 0),
            "branches": sorted(entry.get("executed_branches", [])),
        }
    return out


def measure(root: Path, sha: str, suites: Sequence[str] = (), folder: Path | None = None) -> Path:
    py = sys.executable
    if _git(root, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        raise TrimError(f"{sha} is not a commit in this clone")
    if subprocess.run([py, "-c", "import coverage"], capture_output=True, check=False).returncode != 0:
        raise TrimError(f"no coverage module for {py}; install the coverage line of requirements.txt")
    tree = Path(tempfile.mkdtemp(prefix="hart-trim-"))
    try:
        _extract(root, sha, tree)
        runner = tree / "factory/ci/random_order.py"
        branch = "--branch" in runner.read_text(encoding="utf-8")
        data = tree / ".trim-coverage"
        argv = [py, str(runner), "--seed", "0", "--coverage", str(data), *(["--branch"] if branch else []), *suites]
        done = subprocess.run(argv, cwd=tree, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            tail = "\n".join(done.stdout.splitlines()[-15:])
            raise TrimError(f"the unit suites failed at {sha[:12]}, so no record:\n{tail}\n{done.stderr[-2000:]}")
        rc = f"--rcfile={data / 'coveragerc'}"
        report = tree / "coverage.json"
        for step in (["combine", rc], ["json", rc, "-o", str(report)]):
            ran = subprocess.run([py, "-m", "coverage", *step], cwd=tree, capture_output=True, text=True, check=False)
            if ran.returncode != 0:
                raise TrimError(f"coverage {step[0]} failed at {sha[:12]}: {ran.stderr.strip() or ran.stdout.strip()}")
        files = _files(json.loads(report.read_text(encoding="utf-8")), tree)
        out = record_path(sha, folder)
        out.parent.mkdir(parents=True, exist_ok=True)
        skipped = sorted(SKIPPED.findall(done.stdout))
        record = {"sha": sha, "suites": list(suites), "skipped": skipped, "branch": branch, "files": files}
        out.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        return out
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _sha(root: Path, rev: str) -> str:
    sha = _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}").stdout.decode().strip()
    if not sha:
        raise TrimError(f"{rev} is not a commit in this clone")
    return sha


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("revs", nargs="*", metavar="REV", help="commits to measure")
    ap.add_argument("--suites", nargs="+", default=[], metavar="S", help="only these suite folders (default: all)")
    ap.add_argument("--force", action="store_true", help="measure again when a record exists")
    ap.add_argument("--table", nargs=2, metavar=("BASE", "HEAD"), help="print two records' per-domain coverage")
    ap.add_argument(
        "--fewer",
        metavar="BASE",
        help="print fell=true when check_habits.py would ask for coverage against BASE, else fell=false (CI's gate)",
    )
    args = ap.parse_args(argv)
    if not args.revs and not args.table and not args.fewer:
        ap.error("name a REV to measure, --table BASE HEAD or --fewer BASE")
    if args.fewer:
        try:
            fell = fewer(root, _sha(root, args.fewer))
        except (TrimError, check_habits.HabitsError, ratchet_base.BaseError) as err:
            print(
                f"trim_coverage: no test count against {args.fewer}: {err}; check_habits.py reports it", file=sys.stderr
            )
            fell = False
        print(f"fell={'true' if fell else 'false'}")
        return 0
    try:
        if args.table:
            base, head = (load_record(record_path(_sha(root, r))) for r in args.table)
            print(table(base, head, domain_owner(root)))
            return 0
        for rev in args.revs:
            sha = _sha(root, rev)
            path = record_path(sha)
            if path.is_file() and not args.force:
                print(f"{sha[:12]}: kept {path} (--force measures again)")
                continue
            print(f"{sha[:12]}: running the unit suites under coverage", flush=True)
            print(f"{sha[:12]}: wrote {measure(root, sha, args.suites)}")
    except (TrimError, domains.DomainsError) as err:
        print(f"trim_coverage: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
