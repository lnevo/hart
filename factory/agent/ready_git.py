from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
from ready_text import (  # noqa: E402,F401
    FORBIDDEN_NAMES,
    SESSION_ENV,
    SESSION_ID,
    Attribution,
    ReadyError,
    Request,
    with_session,
    without_trailers,
)
from ready_tools import (  # noqa: E402,F401
    git,
    git_paths,
    is_ancestor,
    lines,
    load,
    run,
)


ATTRIBUTION_ENV = "HART_READY_ATTRIBUTION"


ATTRIBUTION_FILE = ".claude/ready-attribution.json"


FORBIDDEN_PREFIX = "tools/cats/src-repo"


def main_checkout(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


NO_CHANGE = "no change to stage"


def branch_files(repo: Path) -> set[str]:
    # why: The files the branch's own commits change since its merge base with origin/main ({} when there is none).
    try:
        base = git(repo, "merge-base", "HEAD", "origin/main")
    except ReadyError:
        return set()
    return set(git_paths(repo, "diff", "--name-only", base, "HEAD"))


def file_problem(repo: Path, path: str) -> str:
    # why: '' when `path` may be staged by name, else why not.
    norm = os.path.normpath(path)
    if os.path.isabs(path) or norm == ".." or norm.startswith("../"):
        return "outside the worktree"
    if os.path.basename(norm) in FORBIDDEN_NAMES or norm == FORBIDDEN_PREFIX or norm.startswith(FORBIDDEN_PREFIX + "/"):
        return "a private file (.env.local, credentials, tools/cats/src-repo/) is never committed"
    if (repo / norm).is_dir():
        return "a directory; name its files"
    if not lines(git(repo, "status", "--porcelain", "--", norm)):
        return NO_CHANGE
    return ""


def load_attribution(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReadyError(
            f"no attribution lines: {path} is missing or not JSON; the main session writes it "
            f'({{"commit": [...], "pr": [...]}}) or sets {ATTRIBUTION_ENV}'
        ) from exc
    found: dict[str, tuple[str, ...]] = {}
    for key in ("commit", "pr"):
        value = data.get(key) if isinstance(data, dict) else None
        if not (isinstance(value, list) and value and all(isinstance(v, str) for v in value)):
            raise ReadyError(f"{path}: {key!r} must be a list of lines")
        found[key] = tuple(value)
    return found["commit"], found["pr"]


def read_attribution(repo: Path) -> Attribution:
    # why: D1214-9ab2: the checkout file is a Claude session's; a Cursor run must not copy those lines
    named = os.environ.get(ATTRIBUTION_ENV, "").strip()
    session = os.environ.get(SESSION_ENV, "")
    if named:
        path = Path(named)
        commit, pr = load_attribution(path)
        return Attribution(commit, pr, f"attribution: lines from {path} ({ATTRIBUTION_ENV}, no session swap)")
    if not SESSION_ID.fullmatch(session):
        return Attribution((), (), f"attribution: none ({SESSION_ENV} is not set and {ATTRIBUTION_ENV} is not set)")
    path = main_checkout(repo) / ATTRIBUTION_FILE
    commit, pr = load_attribution(path)
    return with_session(Attribution(commit, pr), path, session)


def commit(repo: Path, paths: Sequence[str], message: str, attribution: Attribution) -> None:
    # A path gone from both the worktree and the index is a deletion already staged (the old side of a move):
    # `git add` refuses it, and the commit takes it as staged.
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    indexed = set(git_paths(repo, "ls-files", "--cached", "--", *paths)) if paths else set()
    to_add = [p for p in paths if (repo / p).exists() or os.path.normpath(p) in indexed]
    if to_add:
        run(repo, "git", "add", "--", *to_add, env=env)
    text = without_trailers(message, attribution.commit)
    if attribution.commit:
        text += "\n\n" + "\n".join(attribution.commit)
    text += "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
    try:
        git(repo, "commit", "-q", "-F", f.name)
    finally:
        os.unlink(f.name)


def stage_and_commit(repo: Path, req: Request, attribution: Attribution) -> None:
    named = {os.path.normpath(p) for p in req.files}
    extra = sorted(set(git_paths(repo, "diff", "--cached", "--name-only")) - named)
    if extra:
        raise ReadyError(f"already staged but not in FILES: {' '.join(extra)}; name them or unstage them")
    problems = {p: why for p in req.files if (why := file_problem(repo, p))}
    committed = branch_files(repo)  # a rerun after a later step failed: the files went in on the first run
    problems = {p: why for p, why in problems.items() if not (why == NO_CHANGE and os.path.normpath(p) in committed)}
    if problems:
        raise ReadyError("FILES:\n  " + "\n  ".join(f"{p}: {why}" for p, why in problems.items()))
    named = {n for n in named if lines(git(repo, "status", "--porcelain", "--", n))}
    if not named:
        return
    if not req.msg.strip():
        raise ReadyError('MSG="..." is needed to commit FILES')
    commit(repo, sorted(named), req.msg, attribution)


def merge_main_if_needed(repo: Path, say: Callable[[str], None]) -> bool:
    # why: Merge origin/main when main and the branch change a shared path (style_merge.merge_if_needed); True when merged.
    try:
        return bool(
            load("style_merge.py").merge_if_needed(
                repo,
                "origin/main",
                say,
                lambda paths, msg: commit(repo, paths, msg, read_attribution(repo)),
                ReadyError,
            )
        )
    except ReadyError as e:
        if "conflicts in:" in str(e):
            conflict_friction(repo, "origin/main", str(e))
        raise


def conflict_friction(repo: Path, ref: str, text: str) -> None:
    try:
        import events

        branch = git(repo, "branch", "--show-current")
        events.friction("conflict", f"make ready: {text}", tool="ready", ref=ref, branch=branch)
    except (ImportError, OSError, ValueError, ReadyError) as exc:  # why: a record; the conflict's stop stays the error
        print(f"make ready: friction event not written: {exc}", file=sys.stderr)


def merge_or_stop(repo: Path, ref: str, name: str) -> None:
    done = subprocess.run(["git", "merge", "--no-edit", ref], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        conflicts = git_paths(repo, "diff", "--name-only", "--diff-filter=U")
        subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
        detail = f"; conflicts in: {' '.join(conflicts)}" if conflicts else f":\n{done.stdout}{done.stderr}"
        if conflicts:
            conflict_friction(repo, name, f"merging {name} failed and was aborted{detail}")
        raise ReadyError(f"merging {name} failed and was aborted" + detail)


def catch_up_own_branch(repo: Path, branch: str, say: Callable[[str], None]) -> None:
    if not (tip := next(iter(git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{branch}").split()), "")):
        return
    git(repo, "fetch", "-q", "origin", f"refs/heads/{branch}")
    if is_ancestor(repo, tip, "HEAD"):
        return
    say(f"origin/{branch} has commits this worktree lacks (gh pr update-branch): merging them first")
    merge_or_stop(repo, tip, f"origin/{branch}")


def added_files(repo: Path, paths: set[str]) -> tuple[str, ...]:
    on_main = (
        set(git_paths(repo, "ls-tree", "-r", "--name-only", "origin/main", "--", *sorted(paths))) if paths else set()
    )
    return tuple(sorted(p for p in paths if p not in on_main and (repo / p).is_file()))
