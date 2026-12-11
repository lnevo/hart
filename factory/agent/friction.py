#!/usr/bin/env hart-python
"""Count the friction agents met, per day, from the logs the tools already write. Read-only.

    friction.py [--since YYYY-MM-DD] [--json] [--agents] [--blocks FILE] [--land DIR] [--transcripts DIR ...]

--since takes the first day to count (default: the last DEFAULT_DAYS days, today included). Days are local dates.
The table has a row per day and a line per block rule; --agents adds a line per agent that stopped at its limit.

What each count reads:

- blocks: commands a guard hook refused (main_guard.py, edit_guard.py, subagent_guard.py), by hook and rule, from
  the hooks' block log (.claude/hooks/block_log.py: ~/.cache/hart/hooks/blocks.jsonl). The hooks write it only from
  the change that added it on; a day before that shows no blocks because nothing recorded them.
- land jobs that ended refused (exit 1), main red (land.MAIN_RED_EXIT) or unwatched (land.UNWATCHED_EXIT), and all
  land jobs that ended, from the result files the land jobs write (~/.cache/hart/land/*.result: exit code and
  time). Each PR keeps one result, which a later land of that PR replaces.
- turn limits: subagents that stopped at their turn limit, from the task notifications Claude Code queues for the
  session that started them ("queue-operation" lines in the transcripts under ~/.claude/projects/: the main
  checkout's folder and each <checkout>--claude-worktrees-* folder, transcript_folders; sub-agents' own transcripts
  included). One stop counts once (task id and time), however many transcript files hold
  a copy of it; an agent resumed after a stop that stops again counts twice.

Merge conflicts a coordinator resolved by hand are not counted: no tool logs them (make sync-main prints its
conflicts and logs nothing), so the output says so instead of a number.

--json prints {"since", "sources", "not_counted", "days": {date: counts}} for the dashboard skill (report cards). A line in a
source that cannot be read is counted under "unreadable" for that source, never dropped.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent", ".claude/hooks")  # block_log.py: the hooks folder is no package
from block_log import COMMAND_CHARS, redact  # noqa: E402
from block_log import log_path as block_log_path  # noqa: E402
from land import LOG_DIR, MAIN_RED_EXIT, UNWATCHED_EXIT  # noqa: E402

DEFAULT_DAYS = 7
REFUSED_EXIT = 1  # land.py: stopped before the merge, nothing merged
PROJECTS = Path.home() / ".claude" / "projects"
TURN_MARK = "-turn limit (partial"  # every turn-limit notification's summary holds it; a cheap test per line
TURN_LIMIT = re.compile(r'<summary>Agent "(?P<agent>.*?)" stopped at its (?P<limit>\d+)-turn limit')
TASK_ID = re.compile(r"<task-id>(?P<id>[^<]+)</task-id>")
NOT_COUNTED = {"hand-resolved merge conflicts": "no tool logs them; make sync-main prints its conflicts only"}
HOOK_REFUSAL = "PreToolUse:"
FOLLOW_CALLS = 10
FOLLOW_SECONDS = 900
MATCH_WINDOW = 120
EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
PARTS = re.compile(r"&&|\|\||[;|\n]")
QUOTES = "'\"()`$"
# why: these change no file and act on nothing, so a block that only drops them still ran its work
NO_WORK = frozenset({"cd", "echo", "true", "pwd", "date", "sleep", "printf", ":", "set", "export", "done", "fi", "for"})
LEADS = frozenset({"do", "then", "else", "!", "{", "(", "while", "if", "until", "time"})
ASSIGNMENT = re.compile(r"\w+=")
UNKNOWN_WORD = re.compile(r"[$`]|^\d*[<>&]")
UNKNOWN_WORDS = re.compile(r"\S*[$`]\S*")
RULE_ID = re.compile(r"BLOCKED \[([^\]]+)\]")


def main_checkout(root: Path = ROOT) -> Path:
    """The main checkout of `root`, which may be one of its worktrees under .claude/worktrees/."""
    return root.parents[2] if root.parent.name == "worktrees" and root.parents[1].name == ".claude" else root


def transcript_folders(projects: Path = PROJECTS, checkout: Path | None = None) -> list[Path]:
    """Claude Code's transcript folders of the checkout and of each worktree under it: a folder is named by the
    session's start folder with every character but a letter or digit made "-"."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(checkout or main_checkout()))
    return sorted([projects / slug, *projects.glob(slug + "--claude-worktrees-*")])


class FrictionError(Exception):
    """A source that cannot be read at all, or a bad argument."""


class Event(NamedTuple):
    day: str  # local date, YYYY-MM-DD
    kind: str  # "block", "land" or "turn limit"
    what: str  # the block's "hook: rule", the land's exit name, or the stopped agent's description
    key: str = ""  # what makes two copies of one event the same (turn limits); "" for none
    sort: str = ""


class Source(NamedTuple):
    events: list[Event]
    unreadable: int


class DayCounts(TypedDict):
    blocks: int
    blocks_real: int
    blocks_false: int
    lands: int
    refused: int
    main_red: int
    unwatched: int
    turn_limits: int
    blocks_by_rule: dict[str, int]
    lands_by_end: dict[str, int]
    stopped_agents: list[str]


def local_day(stamp: str | float) -> str:
    """The local date of an ISO time (with an offset or Z) or a Unix time."""
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
        return datetime.datetime.fromtimestamp(stamp).date().isoformat()
    text = str(stamp)
    when = datetime.datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    if when.tzinfo is None:
        raise ValueError(f"time with no offset: {stamp}")
    return when.astimezone().date().isoformat()


def read_blocks(path: Path, by_session: Mapping[str, list[Sorted]] | None = None) -> Source:
    """The block log's lines, each sorted by sort_block when `by_session` is given; a missing log has none."""
    if not path.exists():
        return Source([], 0)
    events, bad = [], 0
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    if not (isinstance(row["hook"], str) and isinstance(row["rule"], str)):
                        raise TypeError("hook and rule must be text")
                    kind = sort_block(row, by_session) if by_session is not None else ""
                    events.append(Event(local_day(row["at"]), "block", f"{row['hook']}: {row['rule']}", sort=kind))
                except (ValueError, KeyError, TypeError):
                    bad += 1
    except OSError as exc:
        raise FrictionError(f"the block log {path} cannot be read: {exc}") from exc
    return Source(events, bad)


LAND_ENDS = {0: "merged, main green", REFUSED_EXIT: "refused", MAIN_RED_EXIT: "main red", UNWATCHED_EXIT: "unwatched"}


def read_lands(folder: Path) -> Source:
    """One event per land result file in `folder`."""
    if not folder.is_dir():
        raise FrictionError(f"no land folder at {folder}")
    events, bad = [], 0
    for path in sorted(folder.glob("*.result")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            code = row["code"]
            if not isinstance(code, int) or isinstance(code, bool):
                raise TypeError(f"exit code {code!r}")
            events.append(Event(local_day(row["at"]), "land", LAND_ENDS.get(code, f"exit {code}")))
        except (OSError, ValueError, KeyError, TypeError):
            bad += 1
    return Source(events, bad)


def transcript_files(folder: Path, since: datetime.date) -> Iterator[Path]:
    """Every transcript under `folder` written on or after `since` (an older file holds no later line)."""
    start = datetime.datetime.combine(since, datetime.time()).timestamp()
    for path in folder.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime >= start:
                yield path
        except OSError:
            continue  # removed while the walk ran: nothing in it to count


def turn_limit(line: str) -> Event | None:
    """The turn-limit stop a transcript line queues, or None for any other line."""
    row = json.loads(line)
    if not isinstance(row, dict) or row.get("type") != "queue-operation" or row.get("operation") != "enqueue":
        return None
    content = row.get("content")
    if not isinstance(content, str):
        return None
    found = TURN_LIMIT.search(content)
    if found is None:
        return None
    task = TASK_ID.search(content)
    stamp = str(row["timestamp"])
    return Event(
        local_day(stamp),
        "turn limit",
        f"{found['agent']} ({found['limit']} turns)",
        key=f"{task['id'] if task else found['agent']} {stamp}",
    )


def read_turn_limits(folders: list[Path], since: datetime.date) -> Source:
    missing = [str(f) for f in folders if not f.is_dir()]
    if missing or not folders:
        raise FrictionError(f"no transcript folder at {', '.join(missing) or '(none given)'}")
    events, bad = [], 0
    for path in (p for folder in folders for p in transcript_files(folder, since)):
        try:
            with path.open(encoding="utf-8", errors="replace") as f:
                lines = [line for line in f if TURN_MARK in line]
        except OSError:
            bad += 1  # a transcript that went away or cannot be opened counts as one unreadable line
            continue
        for line in lines:
            try:
                event = turn_limit(line)
            except (ValueError, KeyError, TypeError):
                bad += 1
                continue
            if event is not None:
                events.append(event)
    return Source(events, bad)


class Call(NamedTuple):
    at: datetime.datetime
    session: str
    tool: Literal["bash", "edit"]
    text: str
    refused: str | None


class Sorted(NamedTuple):
    at: datetime.datetime
    session: str
    text: str
    rule: str
    kind: Literal["real", "false"]


def call_of(name: object, given: object) -> tuple[Literal["bash", "edit"], str] | None:
    if not isinstance(given, dict):
        return None
    if name == "Bash" and isinstance(given.get("command"), str):
        return "bash", given["command"]
    path = given.get("file_path") or given.get("notebook_path")
    return ("edit", f"edit {path}") if name in EDIT_TOOLS and isinstance(path, str) else None


def refusal(part: Mapping[str, object]) -> str | None:
    body = part.get("content")
    if isinstance(body, list):
        body = "".join(str(p.get("text", "")) for p in body if isinstance(p, dict))
    return body if part.get("is_error") and isinstance(body, str) and body.startswith(HOOK_REFUSAL) else None


def read_calls(path: Path) -> list[Call]:
    made: dict[str, tuple[datetime.datetime, str, Literal["bash", "edit"], str]] = {}
    ended: dict[str, str | None] = {}
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            # why: a live session may be writing its last line; an unfinished line is skipped, not the whole file
            if not line.endswith("\n") or ('"tool_use"' not in line and '"tool_result"' not in line):
                continue
            row = json.loads(line)
            # why: api-request rows repeat a message's tool calls with no time; the user and assistant rows hold them
            if not isinstance(row, dict) or row.get("type") not in ("user", "assistant"):
                continue
            message = row.get("message")
            parts = message.get("content") if isinstance(message, dict) else None
            for part in parts if isinstance(parts, list) else []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use" and (got := call_of(part.get("name"), part.get("input"))):
                    stamp = str(row["timestamp"])
                    at = datetime.datetime.fromisoformat(stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp)
                    made[str(part.get("id"))] = (at, str(row.get("sessionId") or ""), *got)
                elif part.get("type") == "tool_result":
                    ended[str(part.get("tool_use_id"))] = refusal(part)
    return [Call(*made[i], ended[i]) for i in made if i in ended]


def words(part: str) -> list[str]:
    found = [w.strip(QUOTES) for w in part.split() if not UNKNOWN_WORD.search(w)]
    while found and (found[0] in LEADS or ASSIGNMENT.match(found[0])):
        found.pop(0)
    return [w for w in found if w]


class Part(NamedTuple):
    words: frozenset[str]
    unknown: int


def parts_of(text: str) -> list[Part]:
    # why: a word with $ or ` has no value until the shell runs it; the rules that block expansions see those
    return [
        Part(frozenset(got), len(UNKNOWN_WORDS.findall(part)))
        for part in PARTS.split(text)
        if (got := words(part)) and got[0] not in NO_WORK
    ]


def same_part(blocked: Part, done: Part) -> bool:
    # why: a later part with more words than the unknown ones can fill is other work (a fetch without its refspec)
    return blocked.words <= done.words and len(done.words) <= len(blocked.words) + blocked.unknown


def ran_anyway(blocked: Call, later: Iterable[Call]) -> bool:
    # why: a block is false when every part of it ran in a later call the hooks let through: it stopped nothing
    later = [c for c in later if c.tool == blocked.tool]
    if blocked.tool == "edit":
        return any(c.text == blocked.text for c in later)
    wanted, done = parts_of(blocked.text), [p for c in later for p in parts_of(c.text)]
    return bool(wanted) and all(any(same_part(w, d) for d in done) for w in wanted)


def sort_calls(calls: list[Call]) -> list[Sorted]:
    out = []
    for i, call in enumerate(calls):
        if call.refused is None:
            continue
        end = call.at + datetime.timedelta(seconds=FOLLOW_SECONDS)
        later = [c for c in calls[i + 1 : i + 1 + FOLLOW_CALLS] if c.refused is None and c.at <= end]
        rule = RULE_ID.search(call.refused)
        kind: Literal["real", "false"] = "false" if ran_anyway(call, later) else "real"
        out.append(Sorted(call.at, call.session, call.text, rule[1] if rule else "", kind))
    return out


def read_sorted(folders: list[Path], since: datetime.date) -> tuple[dict[str, list[Sorted]], int]:
    by_session: dict[str, list[Sorted]] = {}
    bad = 0
    for path in (p for folder in folders if folder.is_dir() for p in transcript_files(folder, since)):
        try:
            with path.open("rb") as f:
                if HOOK_REFUSAL.encode() not in f.read():
                    continue
            found = sort_calls(read_calls(path))
        except (OSError, ValueError, KeyError, TypeError):
            bad += 1
            continue
        for s in found:
            by_session.setdefault(s.session, []).append(s)
    return by_session, bad


def sort_block(row: Mapping[str, object], by_session: Mapping[str, list[Sorted]]) -> str:
    # why: hooks log the time they ran and the transcript the call's; a command and rule that agree outrank time
    try:
        at = datetime.datetime.fromisoformat(str(row["at"]))
    except (KeyError, ValueError):
        return "unknown"
    command, rule = str(row.get("command") or ""), str(row.get("rule") or "")
    near = [s for s in by_session.get(str(row.get("session")), []) if abs((s.at - at).total_seconds()) <= MATCH_WINDOW]
    if not near:
        return "unknown"
    best = min(
        near,
        key=lambda s: (
            command not in redact(s.text)[:COMMAND_CHARS],
            bool(s.rule) and s.rule != rule,
            abs((s.at - at).total_seconds()),
        ),
    )
    return best.kind


def unique(events: Iterable[Event]) -> list[Event]:
    """Each event with a key once; events with no key all stay."""
    seen: set[str] = set()
    kept = []
    for e in events:
        if e.key and e.key in seen:
            continue
        if e.key:
            seen.add(e.key)
        kept.append(e)
    return kept


def tally(events: Iterable[Event], since: datetime.date, today: datetime.date) -> dict[str, DayCounts]:
    """Per day from `since` to `today` (or the last day an event names), a day with none included: blocks, lands by
    end, turn limits, and the blocks and stopped agents by name."""
    first = since.isoformat()
    days: dict[str, DayCounts] = {}
    by_day: dict[str, list[Event]] = {}
    for e in events:
        if e.day >= first:
            by_day.setdefault(e.day, []).append(e)
    last = max([today, *map(datetime.date.fromisoformat, by_day)])
    for n in range((last - since).days + 1):
        day = (since + datetime.timedelta(days=n)).isoformat()
        got = by_day.get(day, [])
        lands = Counter(e.what for e in got if e.kind == "land")
        blocks = Counter(e.what for e in got if e.kind == "block")
        stopped = sorted(e.what for e in got if e.kind == "turn limit")
        days[day] = DayCounts(
            blocks=sum(blocks.values()),
            blocks_real=sum(1 for e in got if e.kind == "block" and e.sort == "real"),
            blocks_false=sum(1 for e in got if e.kind == "block" and e.sort == "false"),
            lands=sum(lands.values()),
            refused=lands["refused"],
            main_red=lands["main red"],
            unwatched=lands["unwatched"],
            turn_limits=len(stopped),
            blocks_by_rule=dict(sorted(blocks.items())),
            lands_by_end=dict(sorted(lands.items())),
            stopped_agents=stopped,
        )
    return days


COLUMNS = ("day", "blocks", "lands", "refused", "main red", "unwatched", "turn limits")


def table(days: dict[str, DayCounts], unreadable: dict[str, int], agents: bool = False) -> str:
    rows = [list(COLUMNS)]
    rows += [
        [
            day,
            *(str(n) for n in (c["blocks"], c["lands"], c["refused"], c["main_red"], c["unwatched"], c["turn_limits"])),
        ]
        for day, c in days.items()
    ]
    widths = [max(len(r[i]) for r in rows) for i in range(len(COLUMNS))]
    out = ["  ".join(cell.rjust(w) if i else cell.ljust(w) for i, (cell, w) in enumerate(zip(r, widths))) for r in rows]
    for day, counts in days.items():
        if counts["blocks"]:
            out.append(f"{day} blocks sorted  {counts['blocks_real']} real, {counts['blocks_false']} false")
        for name, n in counts["blocks_by_rule"].items():
            out.append(f"{day} block  {n:3}  {name}")
        for name in counts["stopped_agents"] if agents else []:
            out.append(f"{day} turn limit  {name}")
    out += [f"not counted: {what} ({why})" for what, why in NOT_COUNTED.items()]
    out += [f"unreadable lines in {name}: {n}" for name, n in unreadable.items() if n]
    return "\n".join(out)


def since_day(text: str | None, today: datetime.date) -> datetime.date:
    if text is None:
        return today - datetime.timedelta(days=DEFAULT_DAYS - 1)
    try:
        since = datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise FrictionError(f"--since takes YYYY-MM-DD, not {text!r}") from exc
    if since > today:
        raise FrictionError(f"--since {text} is after today ({today.isoformat()})")
    return since


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--since", help="first day to count, YYYY-MM-DD (default: the last 7 days)")
    ap.add_argument("--json", action="store_true", help="JSON for the dashboard skill (report cards)")
    ap.add_argument("--agents", action="store_true", help="name each agent that stopped at its turn limit")
    ap.add_argument("--blocks", type=Path, help="the hooks' block log (default: block_log.py's)")
    ap.add_argument("--land", type=Path, default=LOG_DIR, help="the land jobs' folder")
    ap.add_argument(
        "--transcripts",
        type=Path,
        action="append",
        help="a transcript folder, repeatable (default: the checkout's and its worktrees')",
    )
    a = ap.parse_args(argv)
    try:
        today = datetime.date.today()
        since = since_day(a.since, today)
        blocks_path = a.blocks or Path(block_log_path())
        folders = a.transcripts or transcript_folders()
        by_session, unsorted = read_sorted(folders, since)
        sources = {
            "blocks": (str(blocks_path), read_blocks(blocks_path, by_session)),
            "lands": (str(a.land), read_lands(a.land)),
            "turn_limits": (", ".join(map(str, folders)), read_turn_limits(folders, since)),
        }
    except FrictionError as err:
        print(f"friction.py: {err}", file=sys.stderr)
        return 2
    events = unique(e for _path, src in sources.values() for e in src.events)
    days = tally(events, since, today)
    unreadable = {name: src.unreadable for name, (_path, src) in sources.items()} | {"block_sorting": unsorted}
    if a.json:
        print(
            json.dumps(
                {
                    "since": since.isoformat(),
                    "sources": {n: p for n, (p, _s) in sources.items()},
                    "unreadable": unreadable,
                    "not_counted": NOT_COUNTED,
                    "days": days,
                },
                indent=1,
            )
        )
    else:
        print(table(days, unreadable, a.agents))
    return 0


if __name__ == "__main__":
    sys.exit(main())
