#!/usr/bin/env hart-python
"""Archive the progress files of lanes that are done, from the main checkout's .claude/progress/ (gitignored).

  progress_prune.py [--dry-run]   move each done lane's file to .claude/progress/archive/<date>/ (its last change)

A progress file is any file or folder (no link, not archive/) in .claude/progress/ not named ".*"; its topic is a
folder's name, or a file's without .dash.jsonl or else its last extension. A folder's last change is the newest of
it and all inside it; it never goes early (TOUCHED). One untouched for WEEK goes whatever uses its topic. Another
goes when untouched for STALE (LONG_STALE for a dashboard, .dash.jsonl, or a name holding one of LONG_WORDS, which a
later session reads back) and no name in use matches its topic. The names in use are each worktree's folder name and
branch (last part after /), each open PR's head branch (last part), each page in wiki/projects/ whose Status is
active (the main checkout's and every worktree's copy) and the branch of each Claimed line on one. A name matches a
topic when they are equal, or one is the other followed by "-" and more (active data-masters keeps data-masters-L3).

An active page keeps a lane's file (its topic is the page's name, "-" and the lane, such as data-masters-L3) only
until that lane merged: a merged PR's head branch ends in the topic (agent/claude/data-masters-l3, any case), or a
row of a table on the page that starts with the lane (`| L3 Wiring inputs | ...`) gives a merged PR as the lane's
own (lane_prs: after "Done", or in a PR column). The merged PRs are read only when such a file is otherwise done;
when GitHub cannot list them the page keeps the file.
A file untouched for TOUCHED goes early when a read-only agent wrote it, its topic is [<agent>-]<head>[-more] of a
recent merged or closed PR and no name in use matches (merged_topic), or it names a removed worktree (gone_workflow).

Files are moved, never deleted or replaced: the move keeps the file's time, a taken archive name gives
<topic>-2<suffix> (-3 and on), archive/ is never pruned, and a file that cannot be moved stays ("left"). When GitHub
cannot list the open PRs only the WEEK-old files are archived. Prints one line per file. Runs from the session-start
hook (.claude/hooks/worktree_sweep.py), and after each land and hourly from factory/agent/housekeeping.py.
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
from collections.abc import Callable, Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from worktrees import GitCommandError, Worktree, worktrees  # on sys.path when the script runs; the tests add it

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PAGES = ROOT / "factory/repo/orient_pages.py"  # reads a project page's Status and Claimed lines
PROGRESS = Path(".claude/progress")
ARCHIVE = "archive"
DASH = ".dash.jsonl"
STALE = timedelta(days=1)
WEEK = timedelta(days=7)
LONG_STALE = timedelta(days=2)  # dashboards and hand-off, coordinator and steward files
LONG_WORDS = ("handoff", "coordinator", "steward")
GH_TIMEOUT = 20
MERGED_LIMIT = 1000
RECENT_MERGED = 100
TOUCHED = timedelta(hours=1)  # a file changed this recently is in use, whatever merged
READ_ONLY = ("explore", "plan")  # why: built-in agents, with no .claude/agents/ file to read
WORKFLOW = re.compile(r"\bwf_[0-9a-z]+-[0-9a-z]+-\d+\b")
PR_REF = re.compile(r"#(\d+)\b")
DONE_PR = re.compile(r"\bDone\b[^#]*?#(\d+)\b")


class PruneError(RuntimeError):
    """The names in use cannot be read (git or gh failed), so only the WEEK-old files (`archived`) were archived."""

    archived: list[str] = []


@dataclass(frozen=True)
class ProgressFile:
    path: Path
    topic: str
    changed: datetime  # the file's last change (a folder's: the newest of it and anything inside it), UTC
    folder: bool = False


def progress_files(folder: Path) -> list[ProgressFile]:
    """The progress files and folders directly in `folder`, sorted by name; links and ARCHIVE are left alone."""
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.iterdir()):
        if path.name.startswith(".") or path.is_symlink():
            continue
        if path.is_file():
            changed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
            found.append(ProgressFile(path, split_name(path.name)[0], changed))
        elif path.is_dir() and path.name != ARCHIVE:
            newest = newest_change(path)
            if newest is not None:
                found.append(ProgressFile(path, path.name, datetime.fromtimestamp(newest, timezone.utc), True))
    return found


def newest_change(folder: Path) -> float | None:
    # why: a folder is in use while anything inside it changes; None (a part cannot be read) keeps the folder
    errors: list[OSError] = []
    try:
        newest = folder.lstat().st_mtime
        for top, dirs, names in os.walk(folder, onerror=errors.append):
            for name in dirs + names:
                newest = max(newest, os.lstat(os.path.join(top, name)).st_mtime)
    except OSError:
        return None
    return None if errors else newest


def split_name(name: str) -> tuple[str, str]:
    suffix = DASH if name.endswith(DASH) and name != DASH else Path(name).suffix
    return name[: len(name) - len(suffix)], suffix


def matches(name: str, topic: str) -> bool:
    name, topic = name.lower(), topic.lower()
    return bool(name) and (name == topic or topic.startswith(name + "-") or name.startswith(topic + "-"))


def done(files: list[ProgressFile], names: set[str], now: datetime) -> list[ProgressFile]:
    """The files untouched for stale_after whose topic no name in `names` matches."""
    return [f for f in files if now - f.changed >= stale_after(f) and not any(matches(n, f.topic) for n in names)]


def stale_after(f: ProgressFile) -> timedelta:
    """How long a file must sit untouched: LONG_STALE for a dashboard or a hand-off, coordinator or steward file."""
    name = f.path.name.lower()
    return LONG_STALE if name.endswith(".dash.jsonl") or any(w in name for w in LONG_WORDS) else STALE


def last_part(branch: str) -> str:
    return branch.rsplit("/", 1)[-1]


def load_orient_pages(path: Path = PAGES) -> ModuleType:
    spec = importlib.util.spec_from_file_location("hart_orient_pages", path)
    if spec is None or spec.loader is None:
        raise PruneError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class Merged:
    heads: frozenset[str]  # last part of each merged PR's head branch, lower case
    numbers: frozenset[int]


@dataclass
class Pages:
    texts: dict[str, list[str]]  # each active page's name -> its text in every checkout that has it active
    claims: set[str]  # the branch (last part) of each claim on an active page


def active_pages(checkouts: list[Path], pages: ModuleType) -> Pages:
    """The active project pages and their claims, from every checkout's wiki/projects/."""
    found = Pages({}, set())
    for checkout in checkouts:
        folder = checkout / "wiki/projects"
        for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            try:
                text = path.read_text(encoding="utf-8")
                page = pages.parse_page(path.name, text)
            except (OSError, UnicodeDecodeError):
                continue  # a page being written or removed by another session; the others still count
            if page.status == "active":
                found.texts.setdefault(path.stem, []).append(text)
                found.claims.update(last_part(c.branch) for c in page.claims)
    return found


def lane_prs(text: str, lane: str) -> set[int]:
    """The PRs that a table row of `text` whose first cell starts with the word `lane` (any case) gives as the lane's
    own: the first #N after "Done" in a cell (`**Done** 2026-11-25 (#1145)`), and any #N in a column headed "PR".
    Other PRs a row cites (one it waits for, an earlier fix) do not count."""
    numbers: set[int] = set()
    pr_column: int | None = None
    for line in text.splitlines():
        cells = line.strip().split("|")
        if len(cells) <= 2 or cells[0].strip():  # not a table row: a later table has its own header
            pr_column = None
            continue
        names = [c.strip().lower() for c in cells]
        if "pr" in names and not any(PR_REF.search(c) for c in cells):
            pr_column = names.index("pr")  # a header row
            continue
        words = cells[1].split()
        if not words or words[0].lower() != lane.lower():
            continue
        for i, cell in enumerate(cells):
            if i == pr_column:
                numbers.update(int(n) for n in PR_REF.findall(cell))
            done = DONE_PR.search(cell)
            if done:
                numbers.add(int(done.group(1)))
    return numbers


def lane_of(page: str, topic: str) -> str | None:
    """The lane part of `topic` when it is `page` followed by "-" and more; None otherwise."""
    prefix = page.lower() + "-"
    return topic[len(prefix) :] if topic.lower().startswith(prefix) and len(topic) > len(prefix) else None


def kept_by_page(topic: str, pages: Pages, merged: Callable[[], Merged | None]) -> bool:
    """Whether an active page keeps `topic`: it matches the page and is not a lane that merged (`merged` is asked
    only for a lane; None keeps it)."""
    for page, texts in pages.texts.items():
        if not matches(page, topic):
            continue
        lane = lane_of(page, topic)
        found = merged() if lane is not None else None
        if found is None:
            return True
        if topic.lower() in found.heads:
            continue
        if not any(n in found.numbers for text in texts for n in lane_prs(text, lane or "")):
            return True
    return False


def merged_prs(main: str, limit: int = MERGED_LIMIT, state: str = "merged") -> Merged | None:
    """The newest `limit` merged (or closed, with merged) PRs' numbers and head branches; None when gh cannot say."""
    try:
        listed = subprocess.run(
            ["gh", "pr", "list", "--state", state, "--limit", str(limit), "--json", "number,headRefName"],
            cwd=main,
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT * 3,
        )
        prs = json.loads(listed.stdout or "[]") if listed.returncode == 0 else None
        if not isinstance(prs, list):
            return None
        return Merged(
            frozenset(last_part(str(p["headRefName"])).lower() for p in prs), frozenset(int(p["number"]) for p in prs)
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def open_pr_branches(main: str) -> set[str]:
    """The head branch of each open PR, last part only. PruneError when gh cannot say."""
    try:
        listed = subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "headRefName"],
            cwd=main,
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise PruneError(f"gh pr list did not run: {err}") from err
    if listed.returncode != 0:
        raise PruneError(f"gh pr list failed: {listed.stderr.strip() or f'exit {listed.returncode}'}")
    try:
        return {last_part(pr["headRefName"]) for pr in json.loads(listed.stdout or "[]")}
    except (ValueError, KeyError, TypeError) as err:
        raise PruneError(f"gh pr list gave unreadable output: {err}") from err


def names_in_use(main: str, checkouts: list[Path], branches: list[str], pages: Pages) -> set[str]:
    """Every name that keeps a matching file, the active pages' own names left out (kept_by_page judges those)."""
    names = {p.name for p in checkouts[1:]} | {last_part(b) for b in branches}
    return names | pages.claims | open_pr_branches(main)


def archive(files: list[ProgressFile], folder: Path, dry_run: bool) -> list[str]:
    """Move each file to folder/ARCHIVE/<date of its last change>/; one line per file."""
    lines = []
    given: set[Path] = set()  # names the dry run already gave out, so two files never show the same target
    for f in files:
        day = folder / ARCHIVE / f.changed.astimezone().strftime("%Y-%m-%d")
        if dry_run:
            since = f"{f.changed.astimezone():%Y-%m-%d %H:%M}"
            try:
                target = free_name(day, f.path.name, taken=given)
            except OSError as err:
                lines.append(f"left {f.path}: {err}")
                continue
            given.add(target)
            lines.append(f"would archive {f.path} as {target} (untouched since {since})")
            continue
        try:
            day.mkdir(parents=True, exist_ok=True)
            target = move(f.path, day)
        except OSError as err:
            lines.append(f"left {f.path}: {err}")
            continue
        lines.append(f"archived {f.path} to {target}")
    return lines


def free_name(day: Path, name: str, start: int = 1, taken: AbstractSet[Path] = frozenset()) -> Path:
    topic, suffix = split_name(name)
    for n in range(start, start + 1000):
        target = day / (name if n == 1 else f"{topic}-{n}{suffix}")
        if target not in taken and not os.path.lexists(target):
            return target
    raise FileExistsError(f"no free archive name for {name} in {day}")


def move(path: Path, day: Path) -> Path:
    # why: link then unlink, since a link fails rather than replace a file another sweep wrote since free_name
    n = 1
    while True:
        target = free_name(day, path.name, n)
        try:
            if path.is_dir() and not path.is_symlink():
                # why: mkdir claims the name or fails; rename then replaces only the empty folder this call made
                os.mkdir(target)
                try:
                    os.rename(path, target)
                except OSError:
                    os.rmdir(target)
                    raise
                return target
            os.link(path, target)
        except FileExistsError:
            n += 1
            continue
        os.unlink(path)
        return target


def prune(dry_run: bool = False, now: datetime | None = None, repo: Path = ROOT) -> list[str]:
    """Archive the done progress files of `repo`'s main checkout; one line per file. PruneError when the names in
    use cannot be read."""
    try:
        trees = worktrees(repo)
    except GitCommandError as err:
        raise PruneError(str(err)) from err
    now = now or datetime.now(timezone.utc)
    files = progress_files(Path(trees[0].path) / PROGRESS)
    aged = archive([f for f in files if now - f.changed >= WEEK], Path(trees[0].path) / PROGRESS, dry_run)
    try:
        return aged + prune_recent([f for f in files if now - f.changed < WEEK], trees, now, dry_run)
    except PruneError as err:
        err.archived = aged
        raise


def prune_recent(files: list[ProgressFile], trees: list[Worktree], now: datetime, dry_run: bool) -> list[str]:
    main = trees[0].path
    folder = Path(main) / PROGRESS
    stale = done(files, set(), now)
    fresh = [
        f for f in files if f not in stale and stale_after(f) == STALE and not f.folder
    ]  # why: a folder waits STALE
    recent = merged_prs(main, limit=RECENT_MERGED, state="closed") if fresh else None
    heads = recent.heads if recent is not None else frozenset()
    agents = KnownAgents(agent_names(Path(main)), read_only_agents(Path(main)))
    fresh = [f for f in fresh if finished_early(f, heads, set(), now, agents)]
    if not stale and not fresh:
        return []
    checkouts = [Path(t.path) for t in trees if os.path.isdir(t.path)]
    pages = active_pages(checkouts, load_orient_pages())
    names = names_in_use(main, checkouts, [t.branch for t in trees if t.branch], pages)
    merged = functools.cache(lambda: merged_prs(main))
    finished = [f for f in done(stale, names, now) if not kept_by_page(f.topic, pages, merged)]
    finished += [
        f for f in fresh if finished_early(f, heads, names, now, agents) and not kept_by_page(f.topic, pages, merged)
    ]
    return archive(finished, folder, dry_run)


def agent_names(main: Path) -> frozenset[str]:
    # why: a lane agent's progress file is <name>-<topic>, <name> from .claude/agents/<name>.md
    return frozenset(p.stem.lower() for p in (main / ".claude/agents").glob("*.md"))


def merged_topic(
    f: ProgressFile, heads: frozenset[str], names: set[str], now: datetime, agents: frozenset[str] | None = None
) -> bool:
    if now - f.changed < TOUCHED:
        return False
    topic = f.topic.lower()
    agents = agent_names(ROOT) if agents is None else agents
    # why: the head starts the topic or follows <agent>-; a bare suffix test let a merged "fix" take x-fix.md
    agent = next((a for a in sorted(agents, key=len, reverse=True) if topic.startswith(a + "-")), "")
    rest = topic[len(agent) + 1 :] if agent else topic
    found = [h for h in heads if topic == h or rest == h or rest.startswith(h + "-")]
    return bool(found) and not in_use(topic, names) and not any(matches(n, h) for n in names for h in found)


def in_use(topic: str, names: set[str]) -> bool:
    return any(matches(n, topic) or topic.endswith("-" + n.lower()) for n in names if n)


def gone_workflow(topic: str, names: set[str]) -> bool:
    found = WORKFLOW.search(topic.lower())
    if found is None or any(found.group() in n.lower() for n in names):
        return False
    rest = topic.lower()[: found.start()].rstrip("-")
    return not in_use(topic, names) and not (rest and in_use(rest, names))


def read_only_agents(main: Path) -> frozenset[str]:
    found = set(READ_ONLY)
    for path in (main / ".claude/agents").glob("*.md"):
        try:
            head = path.read_text(encoding="utf-8").split("\n---", 1)[0]
        except (OSError, UnicodeDecodeError):
            continue  # why: an agent file being written counts as one that can edit, so its files wait the day
        for line in head.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "disallowedTools" and {"Edit", "Write"} <= {t.strip() for t in value.split(",")}:
                found.add(path.stem.lower())
    return frozenset(found)


class KnownAgents(NamedTuple):
    every: frozenset[str]
    read_only: frozenset[str]


def finished_early(f: ProgressFile, heads: frozenset[str], names: set[str], now: datetime, agents: KnownAgents) -> bool:
    if now - f.changed < TOUCHED:
        return False
    topic = f.topic.lower()
    if any(topic.startswith(a + "-") for a in agents.read_only):
        # why: a lane topic such as plan-e-progress starts like a read-only agent; a name in use that starts it keeps it
        return not any(matches(n, topic) for n in names if n)
    return merged_topic(f, heads, names, now, agents.every) or gone_workflow(topic, names)


WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
REDIRECT = re.compile(r"(?:>>?|\btee(?:\s+-a)?)\s*['\"]?([^\s'\";|&<>]+)")
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?([^\n]*)\n.*?^\s*\1\s*$", re.M | re.S)


def written_paths(transcript: str) -> set[str]:
    # why: only the run's own tool calls; the brief, user turns and tool results name parallel runs' files too
    found: set[str] = set()
    for line in transcript.splitlines():
        try:
            entry = json.loads(line)
            content = entry["message"]["content"] if entry.get("type") == "assistant" else []
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # why: a row that cannot be read names no write, so it archives nothing
        for item in content if isinstance(content, list) else []:
            if not isinstance(item, dict) or item.get("type") != "tool_use" or not isinstance(item.get("input"), dict):
                continue
            given = item["input"]
            if item.get("name") in WRITE_TOOLS and isinstance(given.get("file_path"), str):
                found.add(given["file_path"])
            elif item.get("name") == "Bash" and isinstance(given.get("command"), str):
                # why: a heredoc body is text the run writes, not a target; a quoted "> path" in it is not a write
                found.update(REDIRECT.findall(HEREDOC.sub(r" \2", given["command"])))
    return found


def finished_run(agent: str, transcript: str, folders: list[Path], since: float | None) -> list[str]:
    if not folders or agent.lower() not in read_only_agents(folders[0]):
        return []
    mine = re.compile(rf"(?:^|/)\.claude/progress/({re.escape(agent)}-[\w-]+\.md)$", re.I)
    named = {m.group(1).lower() for p in written_paths(transcript) if (m := mine.search(p))}
    files = [
        f
        for folder in dict.fromkeys(folders)
        for f in progress_files(folder / PROGRESS)
        if not f.folder and f.path.name.lower() in named and (since is None or f.path.stat().st_mtime >= since)
    ]
    return archive(files, folders[0] / PROGRESS, dry_run=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="name the files, move nothing")
    args = parser.parse_args(argv)
    try:
        lines = prune(args.dry_run)
    except PruneError as err:
        print(*err.archived, sep="\n", end="\n" if err.archived else "")
        print(f"error: progress files not pruned: {err}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
