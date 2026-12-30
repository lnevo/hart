#!/usr/bin/env hart-python
"""make wt, make ready, make sync-main and make land: the small ship script."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from typing import NamedTuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(p / "tools/hartlib/src") for p in HERE.parents if (p / "tools/hartlib/src").is_dir()][
    :1
] or sys.exit(f"no tools/hartlib/src above {__file__}")
sys.path[:0] = [str(HERE / "repo"), str(HERE / "pipeline")]
sys.path.insert(0, str(HERE))
from hartlib.core.paths import main_checkout  # noqa: E402
import job_record  # noqa: E402
import ship_merge  # noqa: E402
import ship_plan  # noqa: E402
import ship_report  # noqa: E402
import ship_rows  # noqa: E402
import ship_tests  # noqa: E402
import ship_tidy  # noqa: E402
from ship_base import PY, ShipError, clean_env, gh, git, paths, run, say  # noqa: E402
from ship_locks import HART_LOCK, MIRRORS, WAS  # noqa: E402
from ship_tidy import SUBMODULES  # noqa: E402

HOPS_PY = "ops/hart-ops/.venv/bin/python"  # check.sh's {python}: pypdf for the PDFs is in this venv only
BRANCH = re.compile(r"agent/claude/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
ISOLATION = re.compile(r"worktree-(agent-|wf_)[A-Za-z0-9_-]+")  # why: lane.js builders start on worktree-wf_<run>-<n>
SUBAGENT = re.compile(r"(agent/claude/|worktree-)agent-a[0-9a-f]{16}")
SUBAGENT_FOLDER = re.compile(r"agent-a[0-9a-f]{16}")
TOPIC = re.compile(r"[a-z0-9]+([-_][a-z0-9]+)*")
NAME_CHECK = "ops/hart-ops/card_pipeline/private_name.py"
FORBIDDEN_NAMES = {".env.local", "credentials.json", "settings.local.json"}
FORBIDDEN_PREFIX = "tools/cats/src-repo"
CREDENTIAL_LIKE = re.compile(
    r"(^|/)(\.env[^/]*|[^/]*credential[^/]*|[^/]*secret[^/]*|id_(rsa|dsa|ecdsa|ed25519)[^/]*"
    r"|[^/]*\.(pem|key|p12|pfx|keystore)|\.netrc|\.npmrc|\.pypirc|[^/]*token[^/]*|settings\.local\.json)$",
    re.I,
)
BODY_SUFFIXES = (".md", ".txt")
FOOTER_MARKER = "<!-- ready-footer -->"
DRAFT_NOTE = (
    "GitHub's check is the gate: `make ready` ran no `make remote` (any check step that reads private files "
    "ran on the Mac first) and opened this PR as a draft; `make land` marks it ready once `check` "
    "passed."
)
PROCESS_DIRS = ("factory/repo/", "factory/agent/", "factory/audit/", ".claude/hooks/")
LANE_FIRST = re.compile(r"\s*Lane(?::|[ \t]+\S+\b)")
SESSION_ENV, ATTRIBUTION_ENV = "CLAUDE_CODE_BRIDGE_SESSION_ID", "HART_READY_ATTRIBUTION"
SESSION_ID = re.compile(r"session_[A-Za-z0-9]+")
TRAILER = re.compile(r"([A-Za-z][A-Za-z-]*):\s")
AGENT_LOCK = "claude agent"
GOLDEN_GATE = (
    PY,
    "factory/agent/capacity.py",
    "heavy",
    "--pool",
    "golden",
    "--",
    PY,
    "factory/pipeline/snapshot_golden.py",
    "--base",
)
MARKERS = re.compile(r"^(<{7}|>{7})( |$)|^\|{7} \S", re.M)


step = ship_rows.step


def init_submodule(path: Path, main: Path, rel: str) -> None:
    n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes",
        "GIT_CONFIG_COUNT": str(n + 1),
        f"GIT_CONFIG_KEY_{n}": "url.https://github.com/.insteadOf",
        f"GIT_CONFIG_VALUE_{n}": "git@github.com:",
    }
    ref = ["--reference", str(main / rel)] if (main / rel / ".git").exists() else []
    try:
        run(path, "git", "submodule", "update", "--init", "-q", *ref, "--", rel, env=env, timeout=90)
        alternates = Path(run(path / rel, "git", "rev-parse", "--absolute-git-dir")) / "objects/info/alternates"
        if alternates.exists():
            run(path / rel, "git", "repack", "-a", "-d", "-q", timeout=90)
            alternates.unlink()
    except ShipError as exc:
        print(
            f"warning: {rel} is not checked out ({str(exc).splitlines()[0]}); run make wt-submodules", file=sys.stderr
        )


def link_and_init(path: Path, main: Path) -> None:
    exclude = Path(git(main, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info/exclude"
    have = exclude.read_text().splitlines() if exclude.exists() else []
    if new := [f"/{r}" for r in MIRRORS if f"/{r}" not in have]:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a") as f:
            f.write("".join(f"{line}\n" for line in new))
    for rel in (r for r in MIRRORS if (main / r).exists() and not os.path.lexists(path / r)):
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).symlink_to(main / rel)
    for rel in SUBMODULES:
        if (path / rel).is_dir() and not (path / rel / ".git").exists():
            init_submodule(path, main, rel)


def make_worktree(topic: str, agent: str) -> Path:
    here = Path.cwd()
    top = Path(git(here, "rev-parse", "--show-toplevel")).resolve()
    main = Path(git(here, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve().parent
    branch_here = git(here, "branch", "--show-current")
    if top != main and top.is_relative_to(main / ".claude" / "worktrees"):
        own = top.parent == main / ".claude" / "worktrees" and SUBAGENT_FOLDER.fullmatch(top.name)
        if own or SUBAGENT.fullmatch(branch_here):
            raise ShipError(
                f"refused: {top} is a subagent's own worktree (branch {branch_here or 'detached HEAD'}); work in it"
            )
    if not TOPIC.fullmatch(topic):
        raise ShipError(f"topic must be lower-case letters and digits, words joined by - or _: {topic!r}")
    path = main / ".claude" / "worktrees" / topic
    if path.exists():
        raise ShipError(f"{path} already exists")
    fetched = subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=main, capture_output=True, text=True)
    if fetched.returncode != 0:
        print(
            f"warning: {fetched.stderr.strip()}; the worktree starts from origin/main as last fetched", file=sys.stderr
        )
    git(main, "worktree", "add", "-q", "-b", f"agent/{agent}/{topic}", str(path), "origin/main")
    link_and_init(path, main)
    return path


def read_text_file(repo: Path, name: str, what: str) -> str:
    given = Path(name).expanduser()
    places = [given] if given.is_absolute() else [repo / given, main_checkout(repo) / given]
    found = next((p.resolve() for p in places if p.is_file()), None)
    if found is None:
        raise ShipError(f"{what} {name}: no such file; write it first")
    temps = {Path(t).resolve() for t in (tempfile.gettempdir(), "/tmp", "/private/tmp")}
    cache = (Path.home() / ".cache/hart").resolve()
    roots = [repo.resolve(), (main_checkout(repo) / ".claude/progress").resolve(), cache, *temps]
    in_temp = any(found.is_relative_to(t) for t in temps)  # why: a mktemp file has no .md or .txt suffix
    if (
        (found.suffix not in BODY_SUFFIXES and not in_temp)
        or found.name in FORBIDDEN_NAMES
        or not any(found.is_relative_to(r) for r in roots)
    ):
        raise ShipError(
            f"{what} {name}: a .md or .txt file in the worktree, .claude/progress/ or ~/.cache/hart/, or any text file in a temp folder, never a private one"
        )
    try:
        return found.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ShipError(f"{what} {name}: not UTF-8 text") from exc


def name_check(repo: Path):
    try:
        spec = importlib.util.spec_from_file_location("hart_private_name_ship", repo / NAME_CHECK)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module.contains_private_name
    except (OSError, AttributeError, ImportError, SyntaxError) as exc:
        raise ShipError(f"the private-name check could not load ({NAME_CHECK})") from exc


def attribution(repo: Path) -> tuple[list[str], list[str]]:
    named, session = os.environ.get(ATTRIBUTION_ENV, "").strip(), os.environ.get(SESSION_ENV, "")
    if not named and not SESSION_ID.fullmatch(session):
        say(f"attribution: none ({SESSION_ENV} and {ATTRIBUTION_ENV} are not set)")
        return [], []
    path = Path(named) if named else main_checkout(repo) / ".claude/ready-attribution.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        commit, pr = list(data["commit"]), list(data["pr"])
        assert commit and pr and all(isinstance(x, str) for x in commit + pr)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
        raise ShipError(f'no attribution lines: {path} is missing or not {{"commit": [...], "pr": [...]}}') from exc
    if not named:
        commit, pr = ([SESSION_ID.sub(session, x) for x in lines] for lines in (commit, pr))
    return commit, pr


def place(repo: Path, pr: int) -> str:
    if git(repo, "rev-parse", "--path-format=absolute", "--git-dir") == git(
        repo, "rev-parse", "--path-format=absolute", "--git-common-dir"
    ):
        raise ShipError("this is the main checkout; run this in your agent worktree")
    top = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if top != repo.resolve():
        raise ShipError(f"run this at the top of the worktree ({top}), not in a subfolder")
    common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    if top.parent != (common.parent / ".claude/worktrees").resolve():
        raise ShipError(f"{top} is not an agent worktree under {common.parent}/.claude/worktrees")
    branch = git(repo, "branch", "--show-current")
    if pr:
        return branch
    if ISOLATION.fullmatch(branch):
        target = f"agent/claude/{top.name}"
        if git(repo, "branch", "--list", target) or git(repo, "ls-remote", "--heads", "origin", target):
            raise ShipError(f"branch {target} already exists here or on origin")
        git(repo, "branch", "-m", target)
        branch = target
    if branch == "main" or not BRANCH.fullmatch(branch):
        raise ShipError(
            f"branch {branch or '(detached)'} is not agent/claude/*; make ready ships agent/claude/* branches only"
        )
    return branch


def pr_of(repo: Path, which: str) -> dict:
    done = gh(
        repo, "pr", "view", which, "--json", "number,url,state,headRefName,isDraft,body,isCrossRepository", check=False
    )
    return json.loads(done.stdout) if done.returncode == 0 else {}


def continue_pr(repo: Path, number: int) -> str:
    view = pr_of(repo, str(number))
    head = view.get("headRefName", "")
    if view.get("state") != "OPEN" or view.get("isCrossRepository") or not BRANCH.fullmatch(head):
        raise ShipError(
            f"PR #{number} is {view.get('state', 'not found')}, head {head}: only an open agent/claude/* PR here"
        )
    git(repo, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
    ours = {"origin/main", f"origin/{head}", "origin/HEAD"}
    # why: only a commit another remote branch holds is another PR's; this run's own earlier commit (a rerun) is not
    other = [
        c
        for c in git(repo, "rev-list", "--no-merges", "HEAD", "^origin/main", f"^origin/{head}").split()
        if {b.strip().split(" ")[0] for b in git(repo, "branch", "-r", "--contains", c).splitlines()} - ours
    ]
    if other:
        raise ShipError(
            f"this branch holds {len(other)} commit(s) on neither main nor PR #{number} (first {other[0][:12]}); use a worktree that holds only PR #{number}'s work"
        )
    return head


def credential_like(repo: Path, name: str) -> bool:
    # why: a tracked file with such a name (check_token_contrast.py) is the repo's own; only a new file is suspect
    return bool(CREDENTIAL_LIKE.search(name)) and not paths(repo, "ls-files", "--", name)


@contextlib.contextmanager
def temp_text(text: str, suffix: str) -> Iterator[str]:
    with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8") as f:
        f.write(text)
    try:
        yield f.name
    finally:
        os.unlink(f.name)


def without_trailers(msg: str, trailers: list[str]) -> str:
    keys = {m.group(1).lower() for t in trailers if (m := TRAILER.match(t))}
    return "\n".join(x for x in msg.splitlines() if not ((m := TRAILER.match(x)) and m.group(1).lower() in keys))


def stage(repo: Path, files: list[str], msg: str, trailers: list[str]) -> None:
    pre = set(paths(repo, "diff", "--cached", "--name-only")) - {os.path.normpath(f) for f in files}
    if pre:
        raise ShipError(f"already staged but not in FILES: {' '.join(sorted(pre))}; name or unstage them")
    bad = []
    for f in files:
        norm = os.path.normpath(f)
        if os.path.isabs(f) or norm.startswith("../") or norm == "..":
            bad.append(f"{f}: outside the worktree")
        elif (
            os.path.basename(norm) in FORBIDDEN_NAMES
            or norm == FORBIDDEN_PREFIX
            or norm.startswith(FORBIDDEN_PREFIX + "/")
        ):
            bad.append(f"{f}: a private file is never committed")
        elif credential_like(repo, norm):
            bad.append(f"{f}: looks like a credential")
        elif (repo / norm).is_dir():
            bad.append(f"{f}: a directory; name its files")
    if bad:
        raise ShipError("FILES:\n  " + "\n  ".join(bad))
    changed = [f for f in files if git(repo, "status", "--porcelain", "--", f)]
    if not changed:
        return
    if not msg.strip():
        raise ShipError(f'MSG is needed to commit {" ".join(changed)}: add MSG="<what changed>" or a TITLE')
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    indexed = set(paths(repo, "ls-files", "--cached", "--", *changed))
    run(repo, "git", "add", "--", *[f for f in changed if (repo / f).exists() or f in indexed], env=env)
    text = without_trailers(msg, trailers).rstrip() + ("\n\n" + "\n".join(trailers) if trailers else "") + "\n"
    with temp_text(text, ".txt") as name:
        git(repo, "commit", "-q", "-F", name)


def merge(repo: Path, ref: str) -> None:
    done = subprocess.run(["git", "merge", "--no-edit", ref], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        files = paths(repo, "diff", "--name-only", "--diff-filter=U")
        subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
        text = f"merging {ref} failed and was aborted; conflicts in: {' '.join(files) or done.stdout + done.stderr}"
        raise ShipError(text)


def behind(repo: Path, ref: str) -> bool:
    return (
        subprocess.run(["git", "merge-base", "--is-ancestor", ref, "HEAD"], cwd=repo, capture_output=True).returncode
        != 0
    )


def merge_up(repo: Path, branch: str) -> None:
    git(repo, "fetch", "-q", "origin", "main")
    if tip := next(iter(git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{branch}").split()), ""):
        git(repo, "fetch", "-q", "origin", f"refs/heads/{branch}")
        if behind(repo, tip):
            say(f"origin/{branch} has commits this worktree lacks: merging them first")
            merge(repo, tip)
    if behind(repo, "origin/main"):
        say("merging origin/main (the branch is behind it)")
        with ship_rows.sub("merge-main"):
            merge(repo, "origin/main")


def private_hosts(repo: Path) -> None:
    argv = [PY, "-m", "unittest", "discover", "-b", "-v", "-s", "tools/hosts/tests", "-p", "test_load_env.py"]
    argv += ["-k", "test_no_private_host_values"]
    try:
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=clean_env(), timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ShipError(f"private host values: the test did not finish: {exc}") from exc
    if done.returncode != 0:
        raise ShipError(f"private host values: failed, so nothing was pushed:\n{done.stderr.strip()[-2000:]}")
    skipped = "... skipped " in done.stderr
    say("private host values: " + ("skipped, no tools/env/hart.env settings here" if skipped else "passed"))


def checks(repo: Path, touched: set[str]) -> None:
    with ship_rows.sub("private-hosts"):
        private_hosts(repo)
    if any(p.startswith("www/") for p in touched):
        with ship_rows.sub("ux-changed-pages"):
            ux = subprocess.run([PY, "factory/audit/ux_changed.py"], cwd=repo, capture_output=True, text=True)
        say(
            (ux.stdout.strip() or "ux changed pages: done")
            if ux.returncode == 0
            else f"warning: ux changed pages failed:\n{(ux.stdout + ux.stderr).strip()[-2000:]}"
        )
    if (repo / HOPS_PY).is_file():
        with ship_rows.sub("public-text"):
            say("public text: " + (run(repo, HOPS_PY, "factory/audit/check_public_text.py") or "passed"))
    else:
        say(f"public text: skipped, {HOPS_PY} is missing here")


def gate(repo: Path, base: str, touched: set[str]) -> tuple[str, bool]:
    # why: returns (pr kind, draft); a change that feeds a private-reads check runs the plan checks first
    if (repo / "factory/pipeline/snapshot_golden.py").is_file():
        with ship_rows.sub("golden"):
            say(run(repo, *GOLDEN_GATE, base) or "golden contract: ok")
    kind = run(repo, "make", "-s", "pr-kind")
    process = [p for p in touched if p.startswith(PROCESS_DIRS) and not p.endswith((".md", ".txt"))]
    if kind.startswith("docs") and not process:
        return kind, False
    try:
        verdict = run(repo, PY, "factory/ci/changed_kind.py", "--git", "--private")
    except ShipError as exc:
        verdict = f"remote: changed_kind.py --private failed ({str(exc).splitlines()[0]})"
    if not verdict.startswith("github:"):
        say(f"this change feeds a check that reads private files ({verdict})")
        ship_plan.plan_checks(repo, lambda: link_and_init(repo, main_checkout()))
    return kind, True


def lock(repo: Path, branch: str) -> None:
    top, gitdir = git(repo, "rev-parse", "--show-toplevel", "--absolute-git-dir").splitlines()
    lock_file = Path(gitdir) / "locked"
    held = lock_file.read_text().strip() if lock_file.exists() else None
    claude = held is not None and held.startswith(AGENT_LOCK) and re.search(r"\bpid \d+", held) is not None
    if not re.fullmatch(r"wf_[0-9a-f]{8}-[0-9a-f]{3}-\d+|agent-a[0-9a-f]{16,17}", Path(top).name) or (
        held is not None and not claude
    ):
        return
    ours = f"{HART_LOCK} lane branch {branch}" + (f"{WAS}{held}" if held else "")
    try:
        if held:
            git(repo, "worktree", "unlock", top)
        git(repo, "worktree", "lock", "--reason", ours, top)
    except ShipError as exc:
        say(f"warning: worktree not locked: {exc}")
        if held:  # why: put Claude Code's lock back; failing to is a warning, the PR still opens
            try:
                git(repo, "worktree", "lock", "--reason", held, top)
            except ShipError as again:
                say(f"warning: Claude Code's lock not restored: {again}")


def pr_body(body: str, draft: bool, pr_lines: list[str], before: str = "") -> str:
    out = before + body.rstrip() + "\n\n" + FOOTER_MARKER + "\n"
    out += f"\n{DRAFT_NOTE}\n" if draft else ""
    return out + "\n" + "\n".join(pr_lines) + "\n"


def kept_description(old: str) -> str:
    text = old.replace("\r\n", "\n")
    return text[: text.rindex(FOOTER_MARKER)].strip() if FOOTER_MARKER in text else text.strip()


def body_edit(repo: Path, number: int, body: str) -> None:
    with temp_text(body, ".md") as name:
        gh(repo, "pr", "edit", str(number), "--body-file", name)


class Text(NamedTuple):
    title: str
    body: str
    draft: bool
    pr_lines: list[str]
    replace: bool
    check: Callable[[str], bool]


class Start(NamedTuple):
    target: str
    view: dict
    text: Text
    msg: str
    commit_lines: list[str]


def own_commit_message(repo: Path) -> str:
    return git(repo, "log", "-1", "--first-parent", "--no-merges", "--format=%B", "origin/main..HEAD")


def begin(repo: Path, args: argparse.Namespace) -> Start:
    if args.msg and args.msg_file:
        raise ShipError("give MSG or MSG_FILE, not both")
    msg = read_text_file(repo, args.msg_file, "MSG_FILE") if args.msg_file else args.msg
    body = read_text_file(repo, args.body_file, "BODY_FILE") if args.body_file else ""
    branch = place(repo, args.pr)
    target = continue_pr(repo, args.pr) if args.pr else branch
    view = pr_of(repo, str(args.pr) if args.pr else branch)
    if view.get("state") in ("MERGED", "CLOSED"):
        raise ShipError(
            f"PR #{view['number']} for this branch is {view['state'].lower()}; start new work with make wt TOPIC=<topic>"
        )
    if view and view.get("headRefName") != target:
        raise ShipError(f"gh found PR #{view['number']} for {view.get('headRefName')}, not {target}")
    commit_lines, pr_lines = attribution(repo)
    said = without_trailers(msg, commit_lines).strip()
    if not view and not said:  # why: a new PR with no message given takes the branch's own latest commit's
        said = without_trailers(own_commit_message(repo), commit_lines).strip()
    subject, _, rest = said.partition("\n")
    title = args.title.strip() or subject.strip()
    if not view and not args.body_file:
        body = rest.strip() or subject  # why: a Lane line must open the body, so the subject stays out of it
    if not title or (not body.strip() and not view):
        raise ShipError('TITLE="..." is needed, and BODY_FILE=path or MSG="..." to open the PR')
    msg = msg.strip() or title
    check = name_check(repo)
    if any(check(t) for t in (msg, title, body)):
        raise ShipError("the title, message or body holds the private name")
    return Start(target, view, Text(title, body, False, pr_lines, args.replace_body, check), msg, commit_lines)


def change_files(repo: Path, args: argparse.Namespace) -> list[str]:
    notes = {os.path.normpath(n) for n in (args.body_file, args.msg_file) if n}  # why: the PR text is not a change
    files = args.files.split() or [
        e[3:]
        for e in paths(repo, "status", "--no-renames", "--untracked-files=all", "--porcelain")
        if not (repo / e[3:]).is_dir() and os.path.normpath(e[3:]) not in notes
    ]
    if risky := [f for f in files if credential_like(repo, f)]:
        raise ShipError(f"these look like credentials: {' '.join(risky)}; name the files to commit in FILES")
    return files


def format_python(repo: Path, files: list[str]) -> None:
    # why: ruff format on the CPython .py files about to be committed; ruff missing or another version prints a line
    names = [str(repo / f) for f in files if f.endswith(".py")]
    if not names:
        return
    sys.path.insert(0, str(HERE / "audit"))
    import check_ruff  # noqa: PLC0415

    try:
        for name in check_ruff.format_files(repo, names):
            say(f"ruff format rewrote {name}")
    except (check_ruff.RuffSetupError, check_ruff.RuffError) as exc:
        say(f"ruff format skipped: {' '.join(str(exc).splitlines()[:2])}")


def push(repo: Path, target: str) -> None:
    # why: the plain push to the branch's own name; never forced
    try:
        git(repo, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{target}")
    except ShipError as exc:
        hint = "; run make ready again" if re.search(r"non-fast-forward|fetch first|rejected", str(exc)) else ""
        raise ShipError(f"push refused{hint}: {exc}") from exc
    lock(repo, target)


def drop_body_file(repo: Path, name: str) -> None:
    file = (repo / name).resolve()
    # why: the PR holds its text; an untracked copy in the worktree is clutter
    if name and file.is_file() and file.is_relative_to(repo.resolve()) and not paths(repo, "ls-files", "--", name):
        file.unlink()
        say(f"BODY_FILE {name} removed: untracked, and the PR holds its text")


def ready(repo: Path, args: argparse.Namespace) -> None:
    ship_rows.begin_run()
    try:
        ship_steps(repo, args)
    except Exception as exc:
        ship_rows.ready_event(repo, exc)
        raise
    else:
        ship_rows.ready_event(repo, None)
    finally:
        ship_rows.end_run()


def ship_steps(repo: Path, args: argparse.Namespace) -> None:
    with step("start"):
        begun = begin(repo, args)
    with step("commit"):
        files = change_files(repo, args)
        format_python(repo, files)
        stage(repo, files, begun.msg, begun.commit_lines)
    with step("merge"):
        merge_up(repo, begun.target)
        base = git(repo, "merge-base", "HEAD", "origin/main")
        touched = set(paths(repo, "diff", "--name-only", base, "HEAD"))
        if not touched:
            raise ShipError("the branch has no change against origin/main; nothing to ship")
    with step("checks"):
        checks(repo, touched)
    with step("tests"):
        with ship_rows.sub("unit-tests"):
            ship_tests.unit_tests(repo, base, lambda: link_and_init(repo, main_checkout(repo)))
        _, draft = gate(repo, base, touched)
    head = git(repo, "rev-parse", "HEAD")
    with step("push"):
        push(repo, begun.target)
    with step("pr"):
        number, url = open_or_update(repo, begun.view, begun.target, head, begun.text._replace(draft=draft))
        ship_rows.pr_row(number, repo.name)
    drop_body_file(repo, args.body_file)
    say(f"PR #{number} {url}{' (draft)' if draft else ''}")
    say(f"head {head}")
    say(f"ready #{number} {head}")
    bodies = (begun.text.body, begun.view.get("body", ""))
    lane_text = next((t for t in bodies if all(job_record.pr_lane({"body": t}))), "")
    job_record.ready(repo, job_record.Shipped(number, begun.target, begun.text.title, lane_text, base, touched))


def open_or_update(repo: Path, view: dict, branch: str, head: str, t: Text) -> tuple[int, str]:
    title, body, draft, pr_lines, replace, check = t
    if view:
        if body.strip():
            kept = "" if replace else kept_description(view.get("body", ""))
            if check(kept):
                raise ShipError(
                    f"the description of open PR #{view['number']} holds the private name; REPLACE_BODY=1 replaces it"
                )
            before = f"{kept}\n\n## Update {time.strftime('%Y-%m-%d %H:%M')} ({head[:12]})\n\n" if kept else ""
            body_edit(repo, view["number"], pr_body(body, view.get("isDraft", False), pr_lines, before))
            say(f"PR #{view['number']}: description {'added to' if kept else 'replaced'} with BODY_FILE")
        return view["number"], view["url"]
    text = pr_body(body, draft, pr_lines)
    if check(text):
        raise ShipError("the PR body holds the private name")
    with temp_text(text, ".md") as name:
        gh(
            repo,
            "pr",
            "create",
            "--base",
            "main",
            "--head",
            branch,
            "--title",
            title,
            "--body-file",
            name,
            *(["--draft"] if draft else []),
        )
    made = pr_of(repo, branch)
    if not made:
        raise ShipError("the PR was created but gh pr view cannot find it")
    if not LANE_FIRST.match(text):  # why: lanes.py reads a lane only from a Lane line that opens the body
        body_edit(repo, made["number"], f"Lane: U-{made['number']} of unowned\n\n{text}")
    return made["number"], made["url"]


def digests(repo: Path, files: list[str]) -> dict[str, str | None]:
    return {f: hashlib.sha256((repo / f).read_bytes()).hexdigest() if (repo / f).is_file() else None for f in files}


def unresolved(repo: Path, found: list[str], keep: tuple[str, ...], record: Path) -> list[str]:
    try:
        before = json.loads(record.read_text())
    except (OSError, ValueError):
        before = {}
    now = digests(repo, found)
    marked = [f for f in found if (repo / f).is_file() and MARKERS.search((repo / f).read_text(errors="replace"))]
    same = [f for f in found if f not in marked and f not in keep and (f not in before or before[f] == now[f])]
    return [f"{f}: conflict markers are still in it" for f in marked] + [
        f"{f}: unchanged since the merge stopped; edit or delete it, or pass KEEP={f} once it is right as it is"
        for f in same
    ]


def sync_main(repo: Path, pr: int, resume: bool, abort: bool, keep: tuple[str, ...] = ()) -> int:
    branch = place(repo, 1)
    if not branch or branch == "main":
        raise ShipError("the branch is main or HEAD is detached; sync-main merges into a lane's branch only")
    merging = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=repo, capture_output=True)
    if (resume or abort) and merging.returncode:
        raise ShipError("no merge in progress")
    if abort:
        git(repo, "merge", "--abort")
        say(f"merge aborted; {branch} is back at {git(repo, 'rev-parse', 'HEAD')}")
        return 0
    record = Path(git(repo, "rev-parse", "--absolute-git-dir")) / "hart-sync-main2.json"
    if resume:
        return continue_merge(repo, branch, keep, record)
    if not merging.returncode:
        raise ShipError("a merge is in progress; run make sync-main CONTINUE=1 or ABORT=1")
    return start_merge(repo, pr, branch, record)


def continue_merge(repo: Path, branch: str, keep: tuple[str, ...], record: Path) -> int:
    found = paths(repo, "diff", "--name-only", "--diff-filter=U")
    if left := unresolved(repo, found, keep, record):
        say("not resolved, so nothing was staged:\n  " + "\n  ".join(left))
        return 1
    for f in found:
        git(repo, *(("add", "--", f) if (repo / f).exists() else ("rm", "-q", "--cached", "--", f)))
    git(repo, "commit", "--no-edit", "-q")
    say(f"merge committed on {branch}: {git(repo, 'rev-parse', 'HEAD')}")
    return 0


def start_merge(repo: Path, pr: int, branch: str, record: Path) -> int:
    if dirty := git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise ShipError(f"uncommitted changes would be at risk in a merge; commit them first:\n{dirty[:400]}")
    upstream = f"origin/{continue_pr(repo, pr)}" if pr else "origin/main"
    git(repo, "fetch", "-q", "origin", "main")
    done = subprocess.run(["git", "merge", "--no-edit", upstream], cwd=repo, capture_output=True, text=True)
    if done.returncode == 0:
        say(f"merged {upstream} into {branch}: {git(repo, 'rev-parse', 'HEAD')}")
        return 0
    if found := paths(repo, "diff", "--name-only", "--diff-filter=U"):
        record.write_text(json.dumps(digests(repo, found)))
        say(f"merge of {upstream} stopped on {len(found)} conflicted file(s):\n  " + "\n  ".join(found))
        say("edit them, then run make sync-main CONTINUE=1 (or ABORT=1 to give up the merge)")
        return 1
    subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
    raise ShipError(f"git merge {upstream} failed:\n{(done.stdout + done.stderr).strip()}")


def merge_parsers(sub) -> None:
    sm = sub.add_parser("sync-main", usage="make sync-main [PR=N] [CONTINUE=1|ABORT=1]")
    sm.add_argument("--pr", type=int, default=0)
    sm.add_argument("--continue", dest="resume", action="store_true")
    sm.add_argument("--abort", action="store_true")
    sm.add_argument("--keep", action="append", default=[])
    for name in ("land", "land-wait"):
        sub.add_parser(name, usage=f"make {name} PR=N").add_argument("--pr", type=int, required=True)
    sub.add_parser("risky", usage="factory/ship.py risky --pr N").add_argument("--pr", type=int, required=True)


def merge_command(args: argparse.Namespace) -> int:
    if args.cmd == "sync-main":
        return sync_main(Path.cwd(), args.pr, args.resume, args.abort, tuple(args.keep))
    if args.cmd == "risky":
        return ship_merge.print_risky(Path.cwd(), args.pr)
    wait = args.cmd.endswith("-wait")
    return (ship_merge.land_wait if wait else ship_merge.land)(Path.cwd(), args.pr)


def tidy(args: argparse.Namespace) -> None:
    here = Path.cwd()
    if args.cmd == "rm":
        say(ship_tidy.rm(here, args.target))
    elif args.cmd == "sweep":
        report: list[dict] = []
        found, end = {"lines": [], "entries": report, "complete": False}, time.monotonic() + args.budget
        try:
            lines = ship_tidy.sweep(here, budget=args.budget, report=report if args.json else None, dry=args.dry_run)
            found |= {"lines": lines, "complete": time.monotonic() <= end and ship_report.complete(report)}
        finally:  # why: the caller gets valid JSON from a sweep that fails too
            ship_tidy.say_all([json.dumps(found)] if args.json else found["lines"])
    else:
        link_and_init(Path(git(here, "rev-parse", "--show-toplevel")), main_checkout(here))


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = top.add_subparsers(dest="cmd", required=True)
    wt = sub.add_parser(
        "wt",
        aliases=["wt2"],
        usage="make wt TOPIC=<topic> [AGENT=claude] [PROJECT=<slug> LANE=<id> WHAT=...] [JOB=<id>]",
    )
    wt.set_defaults(cmd="wt")  # why: tools/hosts/deploy/autopull.sh still calls wt2
    wt.add_argument("topic")
    wt.add_argument("--agent", default="claude")
    for name in ("project", "lane", "what", "job"):
        wt.add_argument(f"--{name}", default="")
    sub.add_parser("rm", usage="make wt-rm WT=<path or folder>").add_argument("target")
    sw = sub.add_parser("sweep", usage="make wt-sweep")
    sw.add_argument("--budget", type=float, default=ship_tidy.BUDGET)
    sw.add_argument("--json", action="store_true", help="print the lines, the entries and complete as JSON")
    sw.add_argument("--dry-run", action="store_true", help="say what it would do; change nothing")
    sub.add_parser("submodules", usage="make wt-submodules")
    rd = sub.add_parser(
        "ready", usage="make ready TITLE=... BODY_FILE=... [FILES=] [MSG=|MSG_FILE=] [PR=N] [REPLACE_BODY=1]"
    )
    for name in ("files", "msg", "msg-file", "title", "body-file"):
        rd.add_argument("--" + name, default="")
    rd.add_argument("--pr", type=int, default=0)
    rd.add_argument("--replace-body", action="store_true")
    rd.add_argument("--escaped", action="store_true")
    merge_parsers(sub)
    args = top.parse_args(argv)
    if args.cmd == "ready" and args.escaped:  # why: the Makefile writes each backslash twice and each newline as \\n
        for k, v in vars(args).items():
            if isinstance(v, str):
                setattr(args, k, re.sub(r"\\([\\n])", lambda m: "\n" if m.group(1) == "n" else "\\", v))
    try:
        if args.cmd == "wt":
            lane = job_record.plain_lane(args.project, args.lane)
            if args.job:
                job_record.known(args.job)
            with ship_rows.wt_row(args.topic):
                path = make_worktree(args.topic, args.agent)
            branch = f"agent/{args.agent}/{args.topic}"
            job_record.start(branch, lane, args.what or args.topic, job_named=args.job, new_tree=True)
            say(str(path))
        elif args.cmd in ("rm", "sweep", "submodules"):
            tidy(args)
        elif args.cmd == "ready":
            ready(Path.cwd(), args)
        else:
            return merge_command(args)
    except (ShipError, job_record.JobError) as exc:
        print(f"make {args.cmd}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
