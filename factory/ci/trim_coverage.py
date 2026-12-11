#!/usr/bin/env python3
"""Per-domain coverage records for a test trim, read by factory/audit/tests_held.py: wiki/projects/repo-trim.md (T1)."""

from __future__ import annotations

import argparse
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
hartlib.root.use("factory/pipeline")
import domains

TRIM_ENV = "HART_TRIM_DIR"
RECORD = "coverage.json"
# why: gitignored or submodule trees some suites need; git archive leaves them out, so the copy links the checkout's
LINKS = ("ops/hart-ops/.venv", "external/model-railroad-skills")
SKIPPED = re.compile(r"^(\S+) skipped: ", re.M)
State = Literal["held", "fell", "unknown"]


class TrimError(Exception):
    pass


class Record(NamedTuple):
    sha: str
    suites: tuple[str, ...]
    skipped: tuple[str, ...]
    branch: bool
    files: dict[str, tuple[int, int, int, int]]


class Verdict(NamedTuple):
    state: State
    lines: list[str]


def trim_dir() -> Path:
    named = os.environ.get(TRIM_ENV, "").strip()
    return Path(named) if named else Path.home() / ".cache/hart/trim"


def record_path(sha: str, folder: Path | None = None) -> Path:
    return (folder or trim_dir()) / sha / RECORD


def load_record(path: Path) -> Record:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        files = {str(p): (int(a), int(b), int(c), int(d)) for p, (a, b, c, d) in data["files"].items()}
        return Record(str(data["sha"]), tuple(data["suites"]), tuple(data["skipped"]), bool(data["branch"]), files)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise TrimError(f"cannot read the coverage record {path}: {err}") from err


def by_domain(files: dict[str, tuple[int, int, int, int]], owner: Callable[[str], str]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for path, counts in files.items():
        sums = out.setdefault(owner(path), [0, 0, 0, 0])
        for i, n in enumerate(counts):
            sums[i] += n
    return out


def pct(covered: int, total: int) -> str:
    return f"{100 * covered / total:.2f}% ({covered}/{total})" if total else "no lines"


def lost(base: Record, head: Record, touched: Iterable[str], owner: Callable[[str], str]) -> list[str]:
    was, now = by_domain(base.files, owner), by_domain(head.files, owner)
    out = []
    kinds = [("line", 0, 1)] + ([("branch", 2, 3)] if base.branch and head.branch else [])
    for d in sorted(set(touched)):
        b, h = was.get(d, [0, 0, 0, 0]), now.get(d, [0, 0, 0, 0])
        for kind, total, covered in kinds:
            # why: fractions compared by cross-multiplying, so no rounding lets a lost line through
            if b[total] and h[covered] * b[total] < b[covered] * h[total]:
                out.append(f"{d}: {kind} coverage fell from {pct(b[covered], b[total])} to {pct(h[covered], h[total])}")
    return out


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


def held(
    root: Path, base: str, changed: Iterable[str], folder: Path | None = None, owner: Callable[[str], str] | None = None
) -> Verdict:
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
    except (TrimError, domains.DomainsError) as err:
        return Verdict("unknown", [str(err)])
    was, now = records[base], records[head]
    if (was.suites, was.skipped) != (now.suites, now.skipped):
        return Verdict(
            "unknown",
            [
                f"the records ran different suites (base {list(was.suites) or 'all'}, skipped {list(was.skipped)}; head "
                f"{list(now.suites) or 'all'}, skipped {list(now.skipped)}); measure both the same way"
            ],
        )
    touched = {owner(p) for p in changed}
    fell = lost(was, now, touched, owner)
    if fell:
        return Verdict("fell", fell)
    kinds = "line and branch" if was.branch and now.branch else "line (no branch data in a record)"
    return Verdict("held", [f"{kinds} coverage of {', '.join(sorted(touched))} is not lower than at {base[:12]}"])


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


def _files(report: dict, tree: Path) -> dict[str, list[int]]:
    out = {}
    for path, entry in report.get("files", {}).items():
        rel = os.path.relpath(path, tree) if os.path.isabs(path) else path
        s = entry["summary"]
        out[rel] = [s["num_statements"], s["covered_lines"], s.get("num_branches", 0), s.get("covered_branches", 0)]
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
        out.write_text(json.dumps(record, indent=0, sort_keys=True) + "\n", encoding="utf-8")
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
    args = ap.parse_args(argv)
    if not args.revs and not args.table:
        ap.error("name a REV to measure, or --table BASE HEAD")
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
