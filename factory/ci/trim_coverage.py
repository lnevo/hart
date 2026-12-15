#!/usr/bin/env hart-python
"""Per-line coverage records for a test trim, read by factory/audit/tests_held.py: wiki/projects/repo-trim.md (T1)."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/audit", "factory/agent")
import check_habits
import domains
from git_cmd import git_proc
import ratchet_base
import tests_held

TRIM_ENV = "HART_TRIM_DIR"
RECORD = "coverage.json"
# why: a gitignored tree the ops suite runs on; the measured checkout links the checkout's
LINKS = ("ops/hart-ops/.venv",)
# why: the submodules some suites read; the measured checkout clones each from this checkout's copy
SUBMODULES = ("external/model-railroad-skills",)
OPS_PY = "ops/hart-ops/.venv/bin/python"
# why: branch coverage on Python 3.13 uses coverage's slower core: factory/audit/tests ran past random_order.py's 1200 s
SUITE_TIMEOUT = 3600
SKIPPED = re.compile(r"^(\S+) skipped: ", re.M)
# why: random_order.py heads each failed suite's output "--- <suite> (<n>s) FAILED (...)"
FAILED = re.compile(r"^--- (\S+) \(\d+s\) FAILED", re.M)
SHOWN = 8
# why: what the suites read besides .py files; a change to one of them changes the content key
CONFIG = frozenset({"pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", ".coveragerc", ".python-version"})
REQUIREMENTS = re.compile(r"^requirements[\w.-]*\.txt$")
KEY_PREFIX = "tree-"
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


def record_path(name: str, folder: Path | None = None) -> Path:
    return (folder or trim_dir()) / name / RECORD


def _keyed(path: str, mode: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return mode == "160000" or path.endswith(".py") or name in CONFIG or bool(REQUIREMENTS.match(name))


def content_key(root: Path, sha: str) -> str:
    # why: make ready merges main and make land updates the branch; both move HEAD but a record measured the same
    # why: .py files, test config and submodule pins measures the same coverage, so it is found by that content
    done = git_proc("ls-tree", "-r", "-z", "--full-tree", sha, cwd=root, timeout=None, binary=True)
    if done.returncode != 0:
        raise TrimError(f"git ls-tree {sha[:12]} failed: {done.stderr.decode(errors='replace').strip()}")
    digest = hashlib.sha256()
    for entry in done.stdout.decode("utf-8", "replace").split("\0"):
        meta, _, path = entry.partition("\t")
        if path and _keyed(path, meta.split(" ", 1)[0]):
            digest.update(f"{meta}\t{path}\0".encode())
    return KEY_PREFIX + digest.hexdigest()[:40]


def find_record(root: Path, sha: str, folder: Path | None = None) -> Path:
    # why: a record written before content keys sits under its commit; the content key's path is where a new one goes
    keyed = record_path(content_key(root, sha), folder)
    old = record_path(sha, folder)
    return old if not keyed.is_file() and old.is_file() else keyed


def failed_log(sha: str, folder: Path | None = None) -> Path:
    return record_path(sha, folder).with_name("failed.log")


def no_record(sha: str, side: str, path: Path, folder: Path | None = None) -> str:
    # why: CI downloads trim-measure's artifacts into one folder; a failed measure left only its failed.log there
    log = failed_log(sha, folder)
    if log.is_file():
        return (
            f"the {side} measure of {sha[:12]} failed, so it wrote no coverage record ({path}); why: {log} "
            f"(CI: the trim-measure ({side}) job's summary and its trim-records-{side} artifact)"
        )
    return f"no coverage record of the {side} {sha[:12]}'s content ({path})"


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


def _show(root: Path, sha: str, path: str) -> str:
    done = git_proc("show", f"{sha}:{path}", cwd=root, timeout=None, binary=True)
    if done.returncode != 0:
        raise TrimError(f"git show {sha[:12]}:{path} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def _compare(root: Path, was: Record, now: Record, owner: Callable[[str], str]) -> list[str]:
    base, head = was.sha, now.sha
    diff = git_proc("diff", "--name-only", "--no-renames", "-z", base, head, cwd=root, timeout=None, binary=True)
    if diff.returncode != 0:
        raise TrimError(f"git diff {base[:12]} {head[:12]} failed: {diff.stderr.decode(errors='replace').strip()}")
    changed = set(diff.stdout.decode("utf-8", "replace").split("\0")) - {""}

    def in_head(path: str) -> bool:
        return git_proc("cat-file", "-e", f"{head}:{path}", cwd=root, timeout=None, binary=True).returncode == 0

    def moved(path: str) -> dict[int, int] | None:
        return line_map(_show(root, base, path), _show(root, head, path)) if path in changed else None

    return lost(was, now, owner, in_head, moved)


def held(root: Path, base: str, folder: Path | None = None, owner: Callable[[str], str] | None = None) -> Verdict:
    head = git_proc("rev-parse", "--verify", "HEAD", cwd=root, timeout=None, binary=True).stdout.decode().strip()
    if not head:
        return Verdict("unknown", ["git cannot name HEAD"])
    if git_proc("diff", "--quiet", "HEAD", "--", "*.py", cwd=root, timeout=None, binary=True).returncode != 0:
        return Verdict(
            "unknown", [f"the working tree's .py files differ from HEAD {head[:12]}; a record names a commit's content"]
        )
    try:
        records = {}
        for sha, side in ((base, "base"), (head, "head")):
            path = find_record(root, sha, folder)
            if not path.is_file():
                return Verdict(
                    "unknown",
                    [
                        f"{no_record(sha, side, path, folder)}; make one with `python3 factory/ci/trim_coverage.py "
                        f"{base[:12]} {head[:12]}` (every unit suite under coverage at each commit, heavy: "
                        f"`make capacity CAN=heavy`)"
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
    tests_held.fewer_tests(texts, was, source.values(), probe, lambda: tests_held.named_files(root, base))
    return bool(asked)


def _must(done: subprocess.CompletedProcess[bytes], what: str) -> str:
    if done.returncode != 0:
        raise TrimError(f"{what} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode(errors="replace").strip()


def _submodule_source(root: Path, rel: str) -> Path | None:
    own = root / rel
    top = git_proc("rev-parse", "--show-toplevel", cwd=own, timeout=None, binary=True) if own.is_dir() else None
    if top and top.returncode == 0 and Path(top.stdout.decode().strip()).resolve() == own.resolve():
        return own
    common = (
        git_proc("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root, timeout=None, binary=True)
        .stdout.decode()
        .strip()
    )
    kept = Path(common) / "modules" / rel if common else None
    return kept if kept and kept.is_dir() else None


def _checkout(root: Path, sha: str, into: Path) -> None:
    # why: many suites run git on the checkout (status, show, worktree list, clone); a plain copy has no repository
    # why: a run killed before _drop leaves a worktree entry whose folder is gone; prune clears such entries
    git_proc("worktree", "prune", cwd=root, timeout=None, binary=True)
    _must(
        git_proc("worktree", "add", "-q", "--detach", str(into), sha, cwd=root, timeout=None, binary=True),
        f"git worktree add {sha[:12]}",
    )
    for rel in SUBMODULES:
        pin = (
            git_proc("rev-parse", "--verify", "--quiet", f"HEAD:{rel}", cwd=into, timeout=None, binary=True)
            .stdout.decode()
            .strip()
        )
        src = _submodule_source(root, rel)
        if not pin or src is None:
            continue
        # why: a local clone at the commit's pin needs no network; git status reads it as the checked-out submodule
        _must(
            git_proc("clone", "-q", "--shared", "--no-checkout", str(src), rel, cwd=into, timeout=None, binary=True),
            f"git clone {rel}",
        )
        _must(
            git_proc("checkout", "-q", "--detach", pin, cwd=into / rel, timeout=None, binary=True),
            f"git checkout {rel} {pin[:12]}",
        )
    for rel in LINKS:
        src, dst = root / rel, into / rel
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(src.resolve(), target_is_directory=True)


def _drop(root: Path, tree: Path) -> None:
    git_proc("worktree", "remove", "--force", str(tree), cwd=root, timeout=None, binary=True)
    shutil.rmtree(tree, ignore_errors=True)


def _ops_coverage(root: Path, folder: Path | None) -> str | None:
    # why: ops/hart-ops/.venv runs its suite and may lack coverage; pip adds the pin to a folder of its own, not the venv
    ops = root / OPS_PY
    has = (
        subprocess.run([str(ops), "-c", "import coverage"], capture_output=True, check=False) if ops.is_file() else None
    )
    if has is None or has.returncode == 0:
        return None
    pin = re.search(r"^coverage==(\S+)", (root / "requirements.txt").read_text(encoding="utf-8"), re.M)
    if pin is None:
        raise TrimError("requirements.txt pins no coverage version")
    into = (folder or trim_dir()) / f"ops-coverage-{pin[1]}"
    if not (into / "coverage").is_dir():
        # why: the venv may have no pip of its own; --python picks the wheel built for the venv's Python version
        argv = [sys.executable, "-m", "pip", "--python", str(ops), "install", "-q", "--no-deps", "--target", str(into)]
        argv.append(f"coverage=={pin[1]}")
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise TrimError(f"{OPS_PY} has no coverage and pip could not add it to {into}: {done.stderr.strip()}")
    return str(into)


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
    if git_proc("cat-file", "-e", f"{sha}^{{commit}}", cwd=root, timeout=None, binary=True).returncode != 0:
        raise TrimError(f"{sha} is not a commit in this clone")
    if subprocess.run([py, "-c", "import coverage"], capture_output=True, check=False).returncode != 0:
        raise TrimError(f"no coverage module for {py}; install the coverage line of requirements.txt")
    work = Path(tempfile.mkdtemp(prefix="hart-trim-"))
    # why: the coverage data stays outside the checkout, where an untracked folder would change git status for tests
    tree, data, report = work / "tree", work / "coverage", work / "coverage.json"
    env = dict(os.environ)
    # why: the measured tree is a detached worktree, where CI's shallow clone has no merge base with origin/main; ratchet checks (ratchet_base.py) then stop with "no base commit". The commit itself as base measures the suites, not a diff.
    # why: only then: a base commit's own suites may predate tests that drop an inherited CHECK_BASE
    if (
        "CHECK_BASE" not in env
        and git_proc("merge-base", sha, "origin/main", cwd=root, timeout=None, binary=True).returncode
    ):
        env["CHECK_BASE"] = sha
    key = content_key(root, sha)
    out = record_path(key, folder)
    # why: the failure log stays under the commit, where a reader of one run looks for it
    log = failed_log(sha, folder)
    log.unlink(missing_ok=True)
    try:
        extra = _ops_coverage(root, folder)
        if extra:
            env["PYTHONPATH"] = os.pathsep.join(p for p in (extra, env.get("PYTHONPATH", "")) if p)
        _checkout(root, sha, tree)
        runner = tree / "factory/ci/random_order.py"
        text = runner.read_text(encoding="utf-8")
        branch = "--branch" in text
        argv = [py, str(runner), "--seed", "0", "--coverage", str(data), *(["--branch"] if branch else [])]
        argv += [*(["--timeout", str(SUITE_TIMEOUT)] if "--timeout" in text else []), *suites]
        done = subprocess.run(argv, cwd=tree, env=env, capture_output=True, text=True, check=False)
        skipped = sorted(SKIPPED.findall(done.stdout))
        if done.returncode != 0 or skipped:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(done.stdout + done.stderr, encoding="utf-8")
            tail = "\n".join(done.stdout.splitlines()[-15:])
            failed = ", ".join(FAILED.findall(done.stdout)) or "no suite named; the log has the output"
            why = (
                f"the unit suites failed ({failed})"
                if done.returncode
                else f"suites were skipped ({', '.join(skipped)})"
            )
            raise TrimError(f"{why} at {sha[:12]}, so no record (the whole log: {log}):\n{tail}")
        rc = f"--rcfile={data / 'coveragerc'}"
        # why: a subprocess run from a subfolder records paths relative to it (relative_files); json finds no source
        for step in (["combine", rc], ["json", rc, "--ignore-errors", "-o", str(report)]):
            ran = subprocess.run([py, "-m", "coverage", *step], cwd=tree, capture_output=True, text=True, check=False)
            if ran.returncode != 0:
                raise TrimError(f"coverage {step[0]} failed at {sha[:12]}: {ran.stderr.strip() or ran.stdout.strip()}")
        files = _files(json.loads(report.read_text(encoding="utf-8")), tree)
        out.parent.mkdir(parents=True, exist_ok=True)
        record = {"sha": sha, "key": key, "suites": list(suites), "skipped": skipped, "branch": branch, "files": files}
        out.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        return out
    finally:
        _drop(root, tree)
        shutil.rmtree(work, ignore_errors=True)


def _sha(root: Path, rev: str) -> str:
    sha = (
        git_proc("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", cwd=root, timeout=None, binary=True)
        .stdout.decode()
        .strip()
    )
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
            records = []
            for rev, side in zip(args.table, ("base", "head"), strict=True):
                sha = _sha(root, rev)
                path = find_record(root, sha)
                if not path.is_file():
                    raise TrimError(no_record(sha, side, path, trim_dir()))
                records.append(load_record(path))
            print(table(records[0], records[1], domain_owner(root)))
            return 0
        for rev in args.revs:
            sha = _sha(root, rev)
            path = find_record(root, sha)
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
