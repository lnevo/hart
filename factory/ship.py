#!/usr/bin/env hart-python
"""make wt, make ready, make sync-main and make land: the small ship script."""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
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
from ship_locks import HART_LOCK, LEFTOVER, MIRRORS, WAS  # noqa: E402
from worktree_mirrors import checked_out, git_dir, submodule_lock, unfinished  # noqa: E402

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
FOOTER_MARKER = "<!-- ready-footer -->"
DIFFS_SHOWN = 20  # why: a change to a shared page part differs on every page
DRAFT_NOTE = (
    "GitHub's check is the gate: `make ready` ran no `make remote` (any check step that reads private files "
    "ran on the Mac first) and opened this PR as a draft; `make land` marks it ready once `check` "
    "passed."
)
LANE_FIRST = re.compile(r"\s*Lane(?::|[ \t]+\S+\b)")
SESSION_ENV, ATTRIBUTION_ENV = "CLAUDE_CODE_BRIDGE_SESSION_ID", "HART_READY_ATTRIBUTION"
SESSION_ID = re.compile(r"session_[A-Za-z0-9]+")
TRAILER = re.compile(r"([A-Za-z][A-Za-z-]*):\s")
AGENT_LOCK = "claude agent"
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
    started = git_dir(path) / "modules" / rel
    try:
        if started.is_dir() and not (started / "index").exists():  # why: a stopped checkout, which git takes as done
            shutil.rmtree(started)
            shutil.rmtree(path / rel)
            (path / rel).mkdir()
        run(path, "git", "submodule", "update", "--init", "-q", *ref, "--", rel, env=env, timeout=90)
        alternates = Path(run(path / rel, "git", "rev-parse", "--absolute-git-dir")) / "objects/info/alternates"
        if alternates.exists():
            run(path / rel, "git", "repack", "-a", "-d", "-q", timeout=90)
            alternates.unlink()
    except (ShipError, OSError) as exc:
        print(f"warning: {rel} is not checked out ({str(exc).splitlines()[0]})", file=sys.stderr)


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
    if not unfinished(path):
        return
    with submodule_lock(path).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)  # why: waits for a checkout the worktree hook started; a killed one frees it
        for rel in unfinished(path):
            init_submodule(path, main, rel)


def make_worktree(topic: str) -> Path:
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
    git(main, "worktree", "add", "-q", "-b", f"agent/claude/{topic}", str(path), "origin/main")
    link_and_init(path, main)
    return path


def read_text_file(repo: Path, name: str, what: str) -> str:
    given = Path(name).expanduser()
    places = [given] if given.is_absolute() else [repo / given, main_checkout(repo) / given]
    found = next((p.resolve() for p in places if p.is_file()), None)
    if found is None:
        raise ShipError(f"{what} {name}: no such file; write it first")
    if found.name in FORBIDDEN_NAMES:
        raise ShipError(f"{what} {name}: a private file")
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
    return head


def credential_like(repo: Path, name: str) -> bool:
    # why: a tracked file with such a name (check_token_contrast.py) is the repo's own; only a new file is suspect
    if not CREDENTIAL_LIKE.search(name):
        return False
    return not paths(repo, "ls-files", "--", name) and not paths(repo, "ls-tree", "--name-only", "HEAD", "--", name)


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
    staged = set(paths(repo, "diff", "--cached", "--name-only"))
    if pre := staged - {os.path.normpath(f) for f in files}:
        raise ShipError(f"already staged but not in FILES: {' '.join(sorted(pre))}; name or unstage them")
    bad, links = [], ship_tidy.gitlinks(repo)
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
        elif (repo / norm).is_dir() and norm not in links:
            bad.append(f"{f}: a directory; name its files")
    if bad:
        raise ShipError("FILES:\n  " + "\n  ".join(bad))
    changed = [f for f in files if git(repo, "status", "--ignore-submodules=dirty", "--porcelain", "--", f)]
    if not changed:
        return
    if not msg.strip():
        raise ShipError(f'MSG is needed to commit {" ".join(changed)}: add MSG="<what changed>" or a TITLE')
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    indexed = set(paths(repo, "ls-files", "--cached", "--", *changed))
    pins = staged & links.keys()  # why: a staged pin was chosen; git add would put the checkout's commit in its place
    for f in sorted(pins & set(paths(repo, "diff", "--name-only", "--ignore-submodules=dirty"))):
        say(f"{f}: ships the staged pin {links[f][:12]}, not the commit its checkout stands at")
    named = [f for f in changed if os.path.normpath(f) not in pins]
    if add := [f for f in named if (repo / f).exists() or os.path.normpath(f) in indexed]:
        run(repo, "git", "add", "--", *add, env=env)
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


def checks(repo: Path, base: str, touched: set[str]) -> None:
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
            env = clean_env(HART_PUBLIC_TEXT_BASE=base)
            say("public text: " + (run(repo, HOPS_PY, "factory/audit/check_public_text.py", env=env) or "passed"))
    else:
        say(f"public text: skipped, {HOPS_PY} is missing here")


def golden(repo: Path, base: str) -> list[str]:
    sys.path.insert(0, str(HERE / "agent"))
    import capacity  # noqa: PLC0415

    with temp_text("", ".txt") as report:
        argv = [PY, "factory/pipeline/snapshot_golden.py", "--base", base, "--report", report]
        try:  # why: the time limit is the check's own; the wait for a slot comes before it and prints its lines
            code = capacity.run_heavy(argv, say, pool="golden", cwd=repo, env=clean_env(), timeout=900)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ShipError(f"golden check did not finish: {exc}") from exc
        if code:
            raise ShipError(f"golden check: a build failed ({code}), so nothing was pushed; its output is above")
        return Path(report).read_text().splitlines()


def gate(repo: Path, base: str) -> tuple[bool, list[str]]:
    # why: whether the PR opens as a draft, and the outputs that differ; a change that feeds a private-reads check runs the plan checks first
    diffs: list[str] = []
    if (repo / "factory/pipeline/snapshot_golden.py").is_file():
        with ship_rows.sub("golden"):
            diffs = golden(repo, base)
    if run(repo, "make", "-s", "pr-kind").startswith("docs"):
        return False, diffs
    try:
        verdict = run(repo, PY, "factory/ci/changed_kind.py", "--git", "--private")
    except ShipError as exc:
        verdict = f"remote: changed_kind.py --private failed ({str(exc).splitlines()[0]})"
    if not verdict.startswith("github:"):
        say(f"this change feeds a check that reads private files ({verdict})")
        ship_plan.plan_checks(repo, lambda: link_and_init(repo, main_checkout()))
    return True, diffs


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


def pr_body(body: str, draft: bool, pr_lines: list[str]) -> str:
    # why: a body copied from GitHub holds the last footer; only that goes, whatever session its attribution names
    made = {SESSION_ID.sub("", x) for x in (FOOTER_MARKER, DRAFT_NOTE, *pr_lines) if x}
    kept = "\n".join(x for x in body.splitlines() if SESSION_ID.sub("", x) not in made)
    out = kept.rstrip() + "\n\n" + FOOTER_MARKER + "\n"
    out += f"\n{DRAFT_NOTE}\n" if draft else ""
    return out + "\n" + "\n".join(pr_lines) + "\n"


def with_diffs(body: str, diffs: list[str]) -> str:
    body = re.sub(r"\n*<!-- golden -->.*?<!-- /golden -->", "", body, flags=re.DOTALL)
    if not diffs:
        return body
    shown = [f"- `{line}`" for line in diffs[:DIFFS_SHOWN]]
    if len(diffs) > DIFFS_SHOWN:
        shown.append(f"- and {len(diffs) - DIFFS_SHOWN} more")
    head = f"Built outputs that differ from main ({len(diffs)}):"
    block = "\n".join(["<!-- golden -->", head, "", *shown, "<!-- /golden -->"])
    text, mark, footer = body.partition(FOOTER_MARKER)
    return f"{text.rstrip()}\n\n{block}\n\n{mark}{footer}"


def with_lane(body: str, number: int, old: str = "") -> str:
    # why: lanes.py reads a lane only from a Lane line that opens the body
    if LANE_FIRST.match(body):
        return body
    lane = old.lstrip().splitlines()[0] if LANE_FIRST.match(old) else f"Lane: U-{number} of unowned"
    return f"{lane}\n\n{body}"


def body_edit(repo: Path, number: int, body: str) -> None:
    with temp_text(body, ".md") as name:
        gh(repo, "pr", "edit", str(number), "--body-file", name)


class Text(NamedTuple):
    title: str
    body: str
    draft: bool
    pr_lines: list[str]
    retitle: str
    check: Callable[[str], bool]
    diffs: list[str]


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
    return Start(target, view, Text(title, body, False, pr_lines, args.title.strip(), check, []), msg, commit_lines)


def new_pin(repo: Path, entry: str) -> bool:
    name = entry[3:]
    pin = ship_tidy.gitlinks(repo).get(name)
    if pin and not checked_out(repo, name):  # why: until the checkout ends it stands at the clone's default branch
        return False
    # why: after a merge that moves the pin the checkout stands at the old commit; shipping that would undo the merge
    if pin and entry[0] == " " and behind(repo / name, pin):
        say(f"{name}: left out, its checkout lacks the pinned commit {pin[:12]}; FILES={name} ships it as it stands")
        return False
    return pin is not None


def given_notes(repo: Path, args: argparse.Namespace) -> set[str]:
    # why: the PR text is not a change; a file given in an earlier run stays out until FILES names it
    record = Path(git(repo, "rev-parse", "--absolute-git-dir")) / "hart-ready-notes"
    known = set(record.read_text().splitlines()) if record.is_file() else set()
    now = {str((repo / n).resolve()) for n in (args.body_file, args.msg_file) if n}
    if now - known:
        record.write_text("".join(f"{n}\n" for n in sorted(known | now)))
    return known | now


def change_files(repo: Path, args: argparse.Namespace) -> list[str]:
    notes = given_notes(repo, args)
    files = args.files.split() or [
        e[3:]
        for e in paths(
            repo, "status", "--no-renames", "--untracked-files=all", "--ignore-submodules=dirty", "--porcelain"
        )
        if not LEFTOVER.fullmatch(e)
        and not (e.startswith("??") and str((repo / e[3:]).resolve()) in notes)
        and (not (repo / e[3:]).is_dir() or new_pin(repo, e))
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
        checks(repo, base, touched)
    with step("tests"):
        with ship_rows.sub("unit-tests"):
            ship_tests.unit_tests(repo, base, lambda: link_and_init(repo, main_checkout(repo)))
        draft, diffs = gate(repo, base)
    head = git(repo, "rev-parse", "HEAD")
    with step("push"):
        push(repo, begun.target)
    with step("pr"):
        number, url = open_or_update(repo, begun.view, begun.target, begun.text._replace(draft=draft, diffs=diffs))
        ship_rows.pr_row(number, repo.name)
    say(f"PR #{number} {url}{' (draft)' if draft else ''}")
    say(f"head {head}")
    say(f"ready #{number} {head}")
    bodies = (begun.text.body, begun.view.get("body", ""))
    lane_text = next((t for t in bodies if all(job_record.pr_lane({"body": t}))), "")
    job_record.ready(repo, job_record.Shipped(number, begun.target, begun.text.title, lane_text, base, touched))


def open_or_update(repo: Path, view: dict, branch: str, t: Text) -> tuple[int, str]:
    title, body, draft, pr_lines, retitle, check, diffs = t
    if view:
        number, old = view["number"], view.get("body", "")
        text = pr_body(with_lane(body, number, old), view.get("isDraft", False), pr_lines) if body.strip() else old
        text = with_diffs(text, diffs)
        if text != old and check(text):
            raise ShipError("the PR body holds the private name")
        if retitle:
            gh(repo, "pr", "edit", str(number), "--title", retitle)
        if text != old:
            body_edit(repo, number, text)
            say(
                f"PR #{number}: description {'replaced with BODY_FILE' if body.strip() else 'lists the changed outputs'}"
            )
        return number, view["url"]
    text = with_diffs(pr_body(body, draft, pr_lines), diffs)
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
    if (laned := with_lane(text, made["number"])) != text:
        body_edit(repo, made["number"], laned)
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
    head = continue_pr(repo, pr) if pr else "main"
    upstream = f"origin/{head}"
    git(repo, "fetch", "-q", "origin", f"+refs/heads/{head}:refs/remotes/{upstream}")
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
        usage="make wt TOPIC=<topic> [PROJECT=<slug> LANE=<id> WHAT=...] [JOB=<id>]",
    )
    wt.set_defaults(cmd="wt")  # why: tools/hosts/deploy/autopull.sh still calls wt2
    wt.add_argument("topic")
    for name in ("project", "lane", "what", "job"):
        wt.add_argument(f"--{name}", default="")
    sub.add_parser("rm", usage="make wt-rm WT=<path or folder>").add_argument("target")
    sw = sub.add_parser("sweep", usage="make wt-sweep")
    sw.add_argument("--budget", type=float, default=ship_tidy.BUDGET)
    sw.add_argument("--json", action="store_true", help="print the lines, the entries and complete as JSON")
    sw.add_argument("--dry-run", action="store_true", help="say what it would do; change nothing")
    sub.add_parser("submodules", usage="make wt-submodules")
    rd = sub.add_parser("ready", usage="make ready TITLE=... BODY_FILE=... [FILES=] [MSG=|MSG_FILE=] [PR=N]")
    for name in ("files", "msg", "msg-file", "title", "body-file"):
        rd.add_argument("--" + name, default="")
    rd.add_argument("--pr", type=int, default=0)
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
                path = make_worktree(args.topic)
            branch = f"agent/claude/{args.topic}"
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
