#!/usr/bin/env hart-python
"""Who is working on what: one screen to read at the start of a session, so two agents do not work on top of each other.

    python3 factory/repo/orient.py              the full view (make orient): worktrees in progress, the operating flag,
                                             open PRs, a red main no PR fixes, files changed in two places or more
                                             (orient_overlap.py), what each layout host last got, and what a host
                                             holds that is waiting to come into the repo
    python3 factory/repo/orient.py --short      worktrees in progress and one Overlap line, no network (the
                                             session-start hook)

The projects' Lead lines are read from the main checkout's pages and those of live worktrees only (queue_trees); they
and the Overlap list leave out a worktree outside .claude/worktrees/ unless a running session holds it (at_home), so
a stale copy in an old or another session's worktree gives no warning.

A worktree is in progress when its commit has commits not on origin/main, or a running Claude Code session holds
its lock (factory/agent/worktree_list.py reads the lock). The full view fetches origin/main first (a failed fetch says so
and the counts use the local ref); --short never fetches. A clone without origin/main (a fresh or CI one) says so
in one line and lists every worktree but the main checkout, with commits ahead unknown. A part that cannot be read (gh, a host, the flag) prints
one line saying so; only a failure to read the worktrees themselves stops the run (exit 2).

"Waiting to ingest" (full view only) is one line per source, each naming the command that brings it in. It asks the
checks the pulls and the deploy gate already make, read-only: tools/hosts/deploy/pi_unpulled.sh (the gate's Pi check:
a Store, Operations Pro files, the DecoderPro roster) and jmri/scripts/pull_tables.sh --status (the Mac's Store). The
live STS is not checked: its database keeps no change marker, so only a dump (make sts-pull) shows a change; the
line gives the last dump's time. A Pi that does not answer is one line per source ("Pi unreachable, not checked").
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo", "factory/agent")
from orient_overlap import OverlapError, ahead_counts, full_lines, overlap_report, parse_prs  # noqa: E402
from orient_overlap import short_line, statuses_cached, worktree_status  # noqa: E402
from orient_pages import Coordinator, closed_pages, queue_holders  # noqa: E402
import orient_deploy  # noqa: E402
from orient_deploy import BASE, GIT_TIMEOUT, first_line, summarize_deploy  # noqa: E402
import events  # noqa: E402
import git_cmd  # noqa: E402
import owner_notify  # noqa: E402
import tab_title  # noqa: E402
import orient_desk  # noqa: E402
from decisions import orient_lines as answer_lines  # noqa: E402
import housekeeping  # noqa: E402
from housekeeping import failed_steps, main_state  # noqa: E402
from quiet_log import log_path, quiet_report  # noqa: E402
from progress_keep import notes as progress_notes  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PROJECTS = Path("wiki/projects")
WORKTREES = Path(".claude/worktrees")  # under the main checkout: where make wt and Claude Code put worktrees
HOUSEKEEPING_LAST = housekeeping.LOG_DIR / housekeeping.LAST
FETCH_TIMEOUT = 20
NET_TIMEOUT = 40  # gh, the deploy stamps and the ingest checks (their ssh ConnectTimeout is 10 s per host)
SHORT_LIMIT = 10  # lines per section in --short, then "and N more"
if TYPE_CHECKING:
    from factory.agent.worktree_list import Worktree


class OrientError(Exception):
    pass


def same_path(a: str, b: str) -> bool:
    return os.path.realpath(os.path.normpath(a)) == os.path.realpath(os.path.normpath(b))


@dataclass
class Tree:
    path: str
    branch: str | None
    head: str
    lock: str  # "", "session running", "session ended", or "locked: <reason>" for a lock with no session pid
    ahead: int | None = 0  # None when origin/main is not in the repo, so the count is unknown
    last: datetime | None = None


def _said(f: git_cmd.GitFailure) -> str | BaseException:
    # why: orient's timeout text, as before git_cmd
    if isinstance(f.cause, subprocess.TimeoutExpired):
        return f"{f.command} took over {f.cause.timeout:g} s (in {f.cwd})"
    said: str | BaseException = git_cmd.said(f)
    return said


# why: git's output in cwd; an OrientError naming the command when it fails or hangs
git = functools.partial(git_cmd.git, error=OrientError, say=_said, timeout=GIT_TIMEOUT)


def load_worktrees_module() -> ModuleType:
    path = ROOT / "factory/agent/worktree_list.py"
    if not path.is_file():
        raise OrientError(f"{path} is missing; orient reads worktree locks with it")
    spec = importlib.util.spec_from_file_location("hart_agent_worktree_list", path)
    if spec is None or spec.loader is None:
        raise OrientError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclass looks the module up by name
    spec.loader.exec_module(module)
    return module


def lock_state(wt: ModuleType, tree: Worktree) -> str:
    if not tree.locked:
        return ""
    if not wt.LOCK_PID.search(tree.lock_reason):
        return f"locked: {tree.lock_reason or 'no reason given'}"
    return "session ended" if wt.lock_session_gone(tree.lock_reason) else "session running"


def read_trees(wt: ModuleType) -> list[Tree]:
    """Every worktree with its lock state, commits ahead of origin/main and last commit time."""
    try:
        raw = wt.worktrees(ROOT)
    except wt.GitCommandError as err:
        raise OrientError(str(err)) from err
    if not raw:  # a repo always has its main checkout
        raise OrientError("git worktree list printed no worktree")
    known = base_exists()
    trees = [Tree(t.path, t.branch, t.head, lock_state(wt, t)) for t in raw]
    heads = sorted({t.head for t in trees if t.head and t.head.strip("0")})  # all zeros: no commit yet
    times = {
        sha: datetime.fromtimestamp(int(stamp))
        for sha, stamp in (
            line.split() for line in git("log", "--no-walk=unsorted", "--format=%H %ct", *heads, cwd=ROOT).splitlines()
        )
    }
    ahead = ahead_counts(heads, functools.partial(git, cwd=ROOT), BASE) if known else {}
    for t in trees:
        if t.head and t.head.strip("0") and t.head not in times:
            raise OrientError(f"git log gave no time for {t.head} ({t.path})")
        t.ahead, t.last = (ahead.get(t.head, 0) if known else None), times.get(t.head)
    return trees


def base_exists() -> bool:
    """Whether origin/main is in the repo. A fresh or CI clone may lack it: that is a stated case (commits ahead
    unknown), not an error; any other git failure is."""
    try:
        done = git_cmd.git_proc("rev-parse", "--verify", "--quiet", f"{BASE}^{{commit}}", cwd=ROOT, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise OrientError(f"git rev-parse {BASE} took over {GIT_TIMEOUT} s") from None
    except OSError as err:
        raise OrientError(f"cannot run git: {err}") from err
    if done.returncode == 0:
        return True
    if done.returncode == 1 and not done.stderr.strip():
        return False
    raise OrientError(f"git rev-parse {BASE} failed in {ROOT}: {done.stderr.strip() or f'exit {done.returncode}'}")


BASE_MISSING = f"{BASE} not found; commits ahead unknown, so every worktree but the main checkout is listed"


def in_progress(trees: list[Tree]) -> list[Tree]:
    """Worktrees with commits not on origin/main or a running session's lock; when the count is unknown (no
    origin/main), every worktree but the main checkout, since none can be ruled out."""
    if any(t.ahead is None for t in trees):
        busy = trees[1:]
    else:
        busy = [t for t in trees if (t.ahead is not None and t.ahead > 0) or t.lock == "session running"]
    return sorted(busy, key=lambda t: t.last or datetime.min, reverse=True)


def missing_lines(trees: list[Tree], wt: ModuleType) -> list[str]:
    gone = [t.path for t in trees if not os.path.isdir(t.path)]
    # why: the session-start sweep may remove one while orient reads, so git is asked again
    listed = listed_worktrees(wt) if gone else set()
    return [
        f"Worktree {path} is missing on disk (git worktree prune)" for path in gone if os.path.realpath(path) in listed
    ]


def unread_lines(trees: list[Tree]) -> list[str]:
    """One line per project page that cannot be read, however many worktrees hold the same copy."""
    found: dict[tuple[str, str], list[str]] = {}
    for t in trees:
        for page in sorted((Path(t.path) / PROJECTS).glob("*.md")):
            try:
                page.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as err:
                found.setdefault((page.name, str(err)), []).append(f"{page}: cannot read ({err})")
    return [p[0] + (f" (and {len(p) - 1} more copies)" if len(p) > 1 else "") for p in found.values()]


def listed_worktrees(wt: ModuleType) -> set[str]:
    try:
        return {os.path.realpath(w.path) for w in wt.worktrees(ROOT)}
    except wt.GitCommandError as err:
        raise OrientError(str(err)) from err


LEADS_NONE = "Leads: none named"


def at_home(t: Tree) -> bool:
    """Whether a worktree counts for the leads and the overlap list: any under the main checkout's WORKTREES; one
    elsewhere only with a running session's lock, commits not on origin/main (or an unknown count) or changes."""
    home = os.path.realpath(ROOT_MAIN / WORKTREES)
    if os.path.realpath(t.path).startswith(home + os.sep) or t.lock == "session running":
        return True
    return t.ahead is None or t.ahead > 0 or pages_changed(t, everywhere=True)


def pages_changed(t: Tree, everywhere: bool = False) -> bool:
    """Uncommitted or untracked changes under wiki/projects/ (anywhere with `everywhere`); unreadable counts as yes."""
    try:
        paths = worktree_status(t.path)
    except OverlapError:
        return True
    return any(everywhere or p.startswith(f"{PROJECTS.as_posix()}/") for p in paths)


def queue_trees(trees: list[Tree]) -> list[Tree]:
    """The copies of wiki/projects/ the leads are read from: the main checkout's, and each at_home worktree's with a running
    session's lock, commits not on origin/main (or an unknown count) or changes under wiki/projects/."""
    rest = [t for t in trees[1:] if os.path.isdir(t.path) and at_home(t)]
    quick = {t.path for t in rest if t.lock == "session running" or t.ahead is None or t.ahead > 0}
    with ThreadPoolExecutor(max_workers=8) as pool:
        changed = dict(zip([t.path for t in rest], pool.map(lambda t: t.path in quick or pages_changed(t), rest)))
    return trees[:1] + [t for t in rest if changed[t.path]]


def read_queue(trees: list[Tree]) -> tuple[list[Coordinator], list[str]]:
    """The projects' leads, each once (not a worktree's copy of a page main has closed), and the warning lines."""
    main = [t for t in trees if same_path(t.path, str(ROOT_MAIN))]
    if not main:
        raise OrientError(f"the main checkout {ROOT_MAIN} is not in the worktree list")
    found: tuple[list[Coordinator], list[str]] = queue_holders(
        [(Path(t.path) / PROJECTS, short_path(t.path)) for t in main + [t for t in trees if t is not main[0]]],
        lambda names, main_status: closed_on_main(main[0].path, names, main_status),
    )
    return found


def closed_on_main(main: str, names: set[str], main_status: dict[str, str | None]) -> tuple[set[str], str]:
    try:
        return closed_pages(
            names,
            main_status,
            lambda: git(
                "ls-tree",
                "--name-only",
                BASE,
                f"{PROJECTS.as_posix()}/",
                f"archive/history/{PROJECTS.as_posix()}/",
                cwd=main,
            ),
            lambda path: git("show", f"{BASE}:{path}", cwd=main),
        ), ""
    except OrientError as err:
        return set(), f"  warning: worktree Lead lines counted unchecked: {err}"


def queue_lines(trees: list[Tree]) -> list[str]:
    """ "Leads: <project> <name>, since <time>; ...", or LEADS_NONE, then the warnings."""
    holders, warnings = read_queue(trees)
    if not holders:
        return [LEADS_NONE, *warnings]
    live = tab_title.live_records()  # why: D1214-7363; the title the owner reads, with the [ref] the desk addresses
    shown = [f"{Path(c.page).stem} {tab_title.label(c.name, True, live)}, since {c.since}" for c in holders]
    return ["Leads: " + "; ".join(shown), *warnings]


def short_path(path: str) -> str:
    """A path under the main checkout relative to it ("the main checkout" for itself); any other path as it is."""
    try:
        rel = str(Path(path).relative_to(ROOT_MAIN))
        return "the main checkout" if rel == "." else rel
    except ValueError:
        return path


ROOT_MAIN = ROOT  # the main checkout, set in main() once the worktree list is read


def run(cmd: list[str], timeout: int) -> tuple[int | None, str, str]:
    """(exit code, stdout, stderr) of cmd run in the repo; exit code None when it could not start or timed out, with
    the reason in stderr."""
    try:
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "", f"timed out after {timeout} s"
    except OSError as err:
        return None, "", str(err)
    return done.returncode, done.stdout, done.stderr


def fetch_base() -> str:
    code, _, err = run(["git", "fetch", "--quiet", "origin", "main"], FETCH_TIMEOUT)
    if code == 0:
        return f"{BASE} fetched"
    return f"{BASE} NOT fetched ({first_line(err)}); counts use the local ref"


def operating() -> str:
    code, out, err = run([str(ROOT / "tools/hosts/operating.sh"), "status"], 10)
    if code in (0, 1):
        return first_line(out) if code == 0 else "not operating"
    return f"cannot read the operating flag ({first_line(err or out)})"


PR_LIMIT = 200
PR_FIELDS = "number,title,headRefName,isDraft,updatedAt,files,body"


def gh_list(state: str, limit: int, fields: str) -> list[str]:
    return ["gh", "pr", "list", "--state", state, "--limit", str(limit), "--json", fields]


def pr_json(stdout: str) -> list[dict[str, Any]] | str:
    # why: gh pr list's JSON, or why it is not a PR list
    try:
        prs = json.loads(stdout or "[]")
    except ValueError:
        return "gh pr list printed something that is not JSON"
    if not isinstance(prs, list) or any(not isinstance(p, dict) or "number" not in p for p in prs):
        return "gh pr list printed an unexpected shape"
    return prs


def open_prs() -> list[dict] | str:
    code, out, err = run(gh_list("open", PR_LIMIT, PR_FIELDS), NET_TIMEOUT)
    return f"gh pr list failed ({first_line(err or out)})" if code != 0 else pr_json(out)


def deploy_summary() -> list[str]:
    """One line per host from tools/hosts/deploy_status.sh --pi --win, plus its NOTE, WARNING and comparison lines."""
    code, out, err = run([str(ROOT / "tools/hosts/deploy_status.sh"), "--pi", "--win"], NET_TIMEOUT)
    return [f"deploy status unavailable ({err})"] if code is None else summarize_deploy(out, code, err)


def site_deploy_lines() -> list[str]:
    return list(orient_deploy.site_deploy_lines(run, ROOT_MAIN, short_path))


PI_UNPULLED = "tools/hosts/deploy/pi_unpulled.sh"
MAC_TABLES = "jmri/scripts/pull_tables.sh"


def pi_unpulled() -> tuple[int | None, str, str]:
    return run([str(ROOT / PI_UNPULLED)], NET_TIMEOUT)


def mac_tables() -> tuple[int | None, str, str]:
    return run([str(ROOT / MAC_TABLES), "--status"], NET_TIMEOUT)


def ingest_base_note() -> str | None:
    note: str | None = orient_deploy.ingest_base_note(run)
    return note


def ingest_lines(pi: tuple[int | None, str, str], mac: tuple[int | None, str, str]) -> list[str]:
    return list(orient_deploy.ingest_lines(pi, mac, last_sts_pull()))


def last_sts_pull() -> str:
    return str(orient_deploy.last_sts_pull(ROOT_MAIN))


def tree_line(t: Tree, prs: dict[str, int], here: str) -> str:
    bits = [t.branch or "(detached)", "commits ahead unknown" if t.ahead is None else f"{t.ahead} ahead"]
    bits.append(f"last commit {t.last:%Y-%m-%d %H:%M}" if t.last else "no commit")
    bits += [f"progress note {note.name}" for note in progress_notes(t.path)]
    if t.lock:
        bits.append(t.lock if t.lock.startswith("locked") else f"locked, {t.lock}")
    if t.branch in prs:
        bits.append(f"PR #{prs[t.branch]}")
    bits.append(short_path(t.path) + (" (this session)" if same_path(t.path, here) else ""))
    return "  " + ", ".join(bits)


def capped(lines: list[str], limit: int | None) -> list[str]:
    if limit is None or len(lines) <= limit:
        return lines
    return lines[:limit] + [f"  and {len(lines) - limit} more: make orient"]


@statuses_cached  # why: the leads and the overlap list read the same git status of each worktree
def report(short: bool, here: str) -> list[str]:
    """The report's lines. The local parts come first, so a failure to read the worktrees stops the run before any
    network call starts; the full view then asks gh, the hosts and the flag side by side."""
    global ROOT_MAIN
    wt = load_worktrees_module()
    fetched = None if short else fetch_base()
    with ThreadPoolExecutor(max_workers=1) as side:  # why: the main checkout's git reads run beside the worktrees'
        main_job = side.submit(main_state, ROOT)
        trees = read_trees(wt)
        ROOT_MAIN = Path(trees[0].path)
        missing = missing_lines(trees, wt) + unread_lines(trees)
    busy = in_progress(trees)
    net = NO_NETWORK if short else ask_network()
    prs = net.prs
    limit = SHORT_LIMIT if short else None
    out = [] if short else [f"Orient {datetime.now():%Y-%m-%d %H:%M} ({fetched})", f"Operating flag: {net.flag}"]
    if any(t.ahead is None for t in trees):
        out.append(BASE_MISSING)
    out += [note] if (note := main_job.result()) else []
    out += failed_steps(HOUSEKEEPING_LAST)
    out += answer_lines(branch=next((t.branch or "" for t in trees if same_path(t.path, here)), ""), short=short)
    out += queue_lines(queue_trees(trees)) + orient_desk.desk_lines()
    out += capped(missing, limit)
    out += busy_section(trees, busy, prs, here, limit)
    pr_files = parse_prs(prs)
    overlap = overlap_report(ROOT_MAIN, trees[:1] + [t for t in trees[1:] if at_home(t)], pr_files)
    if short:
        out += short_line(overlap)  # why: Overlap is the last line
        return out
    out += open_pr_lines(prs) + main_red_lines(prs)
    out += full_lines(overlap, "no open PRs read" if isinstance(prs, str) else f"{len(prs)} open PRs")
    out.append("Last deploys (compared with this checkout):")
    out += ["  " + line for line in net.deploys]
    out += ["  " + line for line in site_deploy_lines()]
    out.append("Waiting to ingest (what a host holds that the repo lacks):")
    out += ["  " + line for line in net.ingest]
    return out


class Network(NamedTuple):
    prs: list[dict] | str
    deploys: list[str]
    flag: str
    ingest: list[str]


NO_NETWORK = Network([], [], "", [])


def ask_network() -> Network:
    with ThreadPoolExecutor(max_workers=5) as pool:
        prs_job, deploys_job, flag_job = pool.submit(open_prs), pool.submit(deploy_summary), pool.submit(operating)
        pi_job, mac_job = pool.submit(pi_unpulled), pool.submit(mac_tables)
        prs, deploys, flag = prs_job.result(), deploys_job.result(), flag_job.result()
        pi, mac = pi_job.result(), mac_job.result()
    ingest = ingest_lines(pi, mac)
    note = ingest_base_note()
    ingest += [note] if note else []
    return Network(prs, deploys, flag, ingest)


def busy_section(trees: list[Tree], busy: list[Tree], prs: list[dict] | str, here: str, limit: int | None) -> list[str]:
    by_branch = {p["headRefName"]: p["number"] for p in prs} if isinstance(prs, list) else {}
    rule = (
        f"{BASE} not found, so all but the main checkout"
        if any(t.ahead is None for t in trees)
        else f"commits not on {BASE}, or locked by a running session"
    )
    out = [f"Worktrees in progress ({len(busy)}; {rule})" + (":" if busy else ": none")]
    return out + capped([tree_line(t, by_branch, here) for t in busy], limit)


def open_pr_lines(prs: list[dict] | str) -> list[str]:
    if isinstance(prs, str):
        return [f"Open PRs: {prs}"]
    more = f", the first {PR_LIMIT} only" if len(prs) >= PR_LIMIT else ""
    out = [f"Open PRs ({len(prs)}{more})" + (":" if prs else ": none")]
    return out + [
        f"  #{p['number']}{' (draft)' if p.get('isDraft') else ''} {p.get('headRefName', '?')}: {p.get('title', '')}"
        for p in prs
    ]


FIX_LINE = re.compile(r"^[ \t]*Fixes main red:[ \t]*(.*?)[ \t]*$", re.M)
MAIN_RED_EXIT = 4  # why: the exit a land job logged when main stayed red after its merge
EVENTS_BACK = timedelta(days=2)


def main_red(evs: Iterable[Mapping[str, Any]]) -> str:
    state = ""
    for ev in sorted(evs, key=lambda e: str(e.get("at"))):
        if ev.get("kind") == "land" and ev.get("exit") in (0, MAIN_RED_EXIT):
            state = "" if ev.get("exit") == 0 else f"land of #{ev.get('pr')} at {str(ev.get('at'))[11:16]}"
        elif ev.get("kind") == "notice" and ev.get("trigger") == "main-red":
            state = f"{ev.get('text') or 'main-red notice'}"
    return state


def main_green(runs: Callable[[], list[dict[str, Any]]] = owner_notify.check_runs) -> bool:
    try:
        done = [r for r in runs() if r.get("status") == "completed" and r.get("event") in ("push", "schedule")]
    except (OSError, RuntimeError, ValueError):
        return False
    return bool(done) and done[0].get("conclusion") == "success"


def main_red_lines(
    prs: list[dict] | str,
    now: datetime | None = None,
    folder: Path | None = None,
    green: Callable[[], bool] = main_green,
) -> list[str]:
    if isinstance(prs, str) or any(FIX_LINE.search(str(p.get("body") or "")) for p in prs):
        return []
    try:
        evs = list(
            events.read(((now or datetime.now().astimezone()) - EVENTS_BACK).date(), folder, kinds=("land", "notice"))
        )
    except (OSError, ValueError):
        return []
    red = main_red(evs)
    # why: main can turn green with no land event (a re-run, a merge outside make land); gh is asked only then
    if not red or green():
        return []
    return [
        f"Main is red ({orient_desk.short(red, 80)}) and no open PR says so: fix it in a PR whose body has "
        "Fixes main red: <run URL>"
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--short", action="store_true", help="worktrees in progress and overlap only, no network")
    ap.add_argument("--verbose", action="store_true", help="the full report, every deploy and overlap line (VERBOSE=1)")
    args = ap.parse_args(argv)
    cwd = os.getcwd()
    try:
        lines = report(args.short, cwd)
        quiet = not (args.short or args.verbose)
        print("\n".join(quiet_report(lines, log_path("orient", Path(cwd).name)) if quiet else lines))
        return 0
    except OrientError as err:
        print(f"orient: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
