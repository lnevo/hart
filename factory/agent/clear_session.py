#!/usr/bin/env hart-python

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import session_line
import session_registry
import tab_title

READY_TTL = timedelta(minutes=10)
HOOK_TTL = READY_TTL + timedelta(minutes=2)  # why: clear-session may pass at the last second; the hook runs after
SIGNAL_TIMEOUT = 30.0
RECAP_WAIT = 5.0  # why: the hook logs the cleared line, then gives the recap in the same run
POLL = 0.25
CONTINUE = "Continue from your recap before /clear."  # why: /clear alone leaves the session idle until a prompt comes
PS_TIMEOUT = 5
STYLE_TIMEOUT = 5  # why: a blocked Python API prompt must not stall the recap wait
LOCK_EMPTY = 2.0  # why: a run killed between creating the lock and writing its pid leaves it empty
SECTIONS = ("Goal", "Decisions", "Open PRs", "Next step")
MAX_HANDOVER = 1400  # why: the session-start output is saved to a file past its limit; only ~2 KB show inline
# why: the recap may name a file of any size, and the fresh session fills up reading it. 100,000 bytes is about the
# why: 25,000 tokens one read returns, so a file under the cap comes in one read. A wiki page is read by section
MAX_NAMED_FILE = 100_000
# why: a path has a slash and a known text ending, so branch names, PR refs and words with a dot are not taken for files
NAMED_FILE = re.compile(
    r"(?<![\w.~/-])(?:~/|/|[\w.-]+/)[\w./-]*\.(?:md|txt|jsonl?|log|py|sh|toml|ya?ml|[ct]sv|xml|html|js|patch|diff)(?!\w)"
)
DECISION_ID = re.compile(r"\b(D\d{4}-[0-9a-f]{4}|R\d+|ADR-\d+)\b")
PR_REF = re.compile(r"#\d+\b")
TTY = re.compile(r"\A/dev/ttys\d+\Z")
SHELL_CHILD = "shell-snapshots/snapshot-"  # why: each Bash tool call, foreground or background, runs in one
QUIET_CHILDREN = (
    "/.claude/plugins/",
    "caffeinate ",
)  # why: MCP servers and the sleep blocker live as long as the session
GIT_WATCHER = ('"$@" & watcher=$!', "/git ")  # why: Claude Code's own git readers stay up 30-90 min
PROMPT = ("❯", ">")
BOX = "│┃|"
BORDER = ("╰", "─", "━", "└")
CELLS = Path(__file__).with_name("iterm_cells.py")
KEEP = set(PROMPT) | set(BOX) | set(BORDER)  # why: the prompt mark and box lines stay even when drawn dim
PLACEHOLDER = re.compile(r'Try "[^"\n]*"')
FIND_SESSION = """on run argv
  set target to item 1 of argv
  set action to item 2 of argv
  set sendText to ""
  if (count of argv) > 2 then set sendText to item 3 of argv
  tell application "iTerm2"
    repeat with w in windows
      repeat with t in tabs of w
        repeat with s in sessions of t
          if tty of s is target then
            if action is "type" then
              -- why: text and newline in one write are taken as a paste; the newline is dropped, nothing submits
              tell s to write text sendText newline no
              delay 0.5
              tell s to write text ""
              return "typed"
            end if
            return contents of s
          end if
        end repeat
      end repeat
    end repeat
  end tell
  return "no-session"
end run"""


class Refused(Exception):
    pass


Run = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass
class World:
    run: Run = subprocess.run
    now: Callable[[], datetime] = lambda: datetime.now().astimezone()
    monotonic: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)
    out: Callable[[str], None] = print


def clear_dir(env: Mapping[str, str]) -> Path:
    return Path(env.get("HART_CLEAR_DIR") or Path.home() / ".cache" / "hart" / "clear")


def marker_path(pid: int, env: Mapping[str, str]) -> Path:
    return clear_dir(env) / f"{pid}.json"


def handover_path(pid: int, env: Mapping[str, str]) -> Path:
    return clear_dir(env) / f"{pid}-handover.md"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def sections(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            found.setdefault(current, [])
        elif current is not None and line.strip():
            found[current].append(line.strip())
    return found


def is_none(line: str) -> bool:
    # why: 'none', '- None.', '* none (nothing decided)' all say the section is empty
    return bool(re.match(r"[-*]?\s*none\b", line, re.IGNORECASE))


def handover_problems(text: str) -> list[str]:
    parts, bad = sections(text), []
    if len(text) > MAX_HANDOVER:
        bad.append(f"{len(text)} characters, over {MAX_HANDOVER}; put the detail in a file the handover names")
    for name in SECTIONS:
        if not parts.get(name):
            bad.append(f"no '## {name}' section with text")
    decisions = [s for s in parts.get("Decisions", []) if not is_none(s)]
    bad += [f"decision without an id (D1214-xxxx, Rn or ADR-n): {s!r}" for s in decisions if not DECISION_ID.search(s)]
    prs = [s for s in parts.get("Open PRs", []) if not is_none(s)]
    bad += [f"open PR line without #N: {s!r}" for s in prs if not PR_REF.search(s)]
    return bad


def processes(w: World) -> dict[int, tuple[int, str]]:
    try:
        out = w.run(["ps", "-A", "-o", "pid=,ppid=,command="], capture_output=True, text=True, timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"the process list could not be read ({err})") from err
    if out.returncode != 0:
        raise Refused("the process list could not be read (ps failed)")
    table = {}
    for line in out.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), parts[2] if len(parts) > 2 else "")
    return table


def ancestors(pid: int, table: Mapping[int, tuple[int, str]]) -> set[int]:
    seen: set[int] = set()
    while pid in table and pid not in seen and pid > 1:
        seen.add(pid)
        pid = table[pid][0]
    return seen


def open_tasks(pid: int, session: str, w: World, skip: set[int] | None = None) -> list[str]:
    # why: what the recorded state shows; in-process subagents and workflows leave no trace, so the session asserts them
    table, tasks = processes(w), []
    for child, (parent, command) in sorted(table.items()):
        if parent != pid or child in (skip or set()):
            continue
        if SHELL_CHILD in command:
            tasks.append(f"a shell (PID {child}) runs: a background shell, Monitor or command")
        elif not any(q in command for q in QUIET_CHILDREN) and not all(g in command for g in GIT_WATCHER):
            tasks.append(f"process {child} runs: {command[:100]}")
    return tasks


def registry_entry(pid: int) -> dict[str, Any]:
    entry = read_json(session_registry.sessions_dir() / f"{pid}.json")
    if entry is None:
        raise Refused(f"Claude Code's session registry has no readable entry for process {pid}")
    return entry


def named_file_problems(text: str, roots: tuple[Path, ...]) -> list[str]:
    bad = []
    for name in dict.fromkeys(NAMED_FILE.findall(re.sub(r"\w+://\S+", " ", text))):
        given = Path(name).expanduser()
        paths = [given] if given.is_absolute() else [root / given for root in roots]
        found = next((p for p in paths if p.is_file()), None)
        if found is None:
            bad.append(f"{name} is named and is not there")
        elif "wiki" not in found.parts and (size := found.stat().st_size) > MAX_NAMED_FILE:
            bad.append(f"{name} is {size:,} bytes, over {MAX_NAMED_FILE:,}; name a shorter note or a wiki page")
    return bad


def ready(handover: Path, tasks_closed: bool, w: World) -> str:
    pid_text, session = w.env.get("CLAUDE_PID", "").strip(), w.env.get("CLAUDE_CODE_SESSION_ID", "").strip()
    if not pid_text.isdigit() or not session:
        raise Refused("run it inside the Claude Code session to be cleared (CLAUDE_PID and the session id unset)")
    if not tasks_closed:
        raise Refused("TASKS=closed is the session's word that no subagent, shell, Monitor, workflow or job runs")
    pid = int(pid_text)
    try:
        text, written = handover.read_text(encoding="utf-8"), handover.stat().st_mtime
    except OSError as err:
        raise Refused(f"handover {handover} not readable ({err})") from err
    if w.now() - datetime.fromtimestamp(written).astimezone() > READY_TTL:
        raise Refused(f"handover {handover} is older than {READY_TTL}; write it again")
    if bad := handover_problems(text):
        raise Refused("handover not in the fixed form: " + "; ".join(bad))
    try:
        bad = named_file_problems(text, (Path.cwd(), Path(__file__).resolve().parents[2]))
    except (OSError, RuntimeError) as err:  # why: a broken check never stops a clear; it says so and goes on
        bad = []
        w.out(f"clear-ready: the files the handover names were not checked ({err})")
    if bad:
        raise Refused("a file the handover names: " + "; ".join(bad))
    table = processes(w)
    if tasks := open_tasks(pid, session, w, skip=ancestors(os.getpid(), table)):
        raise Refused("still open: " + "; ".join(tasks))
    handover_path(pid, w.env).parent.mkdir(parents=True, exist_ok=True)
    handover_path(pid, w.env).write_text(text, encoding="utf-8")
    at = w.now().isoformat(timespec="seconds")
    digest = hashlib.sha256(text.encode()).hexdigest()
    write_json(marker_path(pid, w.env), {"session": session, "pid": pid, "at": at, "sha256": digest, "tasks": "closed"})
    return (
        f"ready to clear until {(w.now() + READY_TTL):%H:%M}: make clear-self clears this session itself;"
        " make clear-session NAME=<this tab title> from another session is the fallback"
    )


def spend(tool: str, w: World) -> str:
    # why: the PreToolUse hook (context_gauge.py) calls it; the clear-ready call's own runs before the marker exists
    pid = w.env.get("CLAUDE_PID", "").strip()
    marker = read_json(path := marker_path(int(pid), w.env)) if pid.isdigit() else None
    if marker is None or marker.get("used") or marker.get("why"):
        return ""
    # why: recap() refuses a marker older than HOOK_TTL ('typing' is never older than 'at'): past it, no line, no write
    if (at := parse_at(marker.get("at"))) is None or at.tzinfo is None or not timedelta(0) <= w.now() - at <= HOOK_TTL:
        return ""
    if marker.get("typing"):  # why: /clear is typed and runs after this turn; a why now would drop its recap
        return f"clear-self: /clear was typed before {tool} ran; the recap will not hold this turn's work"
    write_json(path, {**marker, "why": f"the session ran {tool} after make clear-ready; the handover misses it"})
    return f"clear-self: ready marker spent ({tool} ran after it); run make clear-self again as the last call of a turn"


def parse_at(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def check_marker(pid: int, session: str, w: World, ttl: timedelta = READY_TTL) -> dict[str, Any]:
    marker = read_json(marker_path(pid, w.env))
    if marker is None:
        raise Refused("no ready marker: the session runs make clear-ready first")
    at = parse_at(marker.get("at"))
    if marker.get("pid") != pid or marker.get("session") != session:
        raise Refused("the ready marker names another session; the session runs make clear-ready again")
    if at is None or at.tzinfo is None or not timedelta(0) <= w.now() - at <= ttl:
        raise Refused(f"the ready marker is older than {ttl} or undated; the session runs make clear-ready again")
    if marker.get("why"):
        raise Refused(f"the ready marker is spent: {marker['why']}")
    if marker.get("tasks") != "closed" or marker.get("used"):
        raise Refused("the ready marker is used or does not say all tasks are closed")
    try:
        text = handover_path(pid, w.env).read_text(encoding="utf-8")
    except OSError as err:
        raise Refused(f"the handover copy is missing ({err})") from err
    if hashlib.sha256(text.encode()).hexdigest() != marker.get("sha256"):
        raise Refused("the handover changed after make clear-ready; the session runs it again")
    return marker


def find_target(name: str, records: list[tab_title.Record]) -> tab_title.Record:
    key = name.strip().casefold()
    hits = [r for r in records if key and key in (r.title.casefold(), r.name.casefold())]
    if not hits and key:
        # why: a session that never ran make tab has no title record; its /rename name is in the registry
        by_name = {k.casefold(): pid for k, pid in (session_registry.running_sessions() or {}).items()}
        if key in by_name:
            return tab_title.Record(title="", session="", pid=by_name[key], name=name.strip(), at="")
    if not hits:
        raise Refused(f"no running session has the tab title or name {name!r}")
    if len(hits) > 1:
        raise Refused(f"{name!r} names {len(hits)} sessions; use a title only one holds (make tab TITLE=...)")
    return hits[0]


def tty_of(pid: int, w: World) -> str:
    try:
        out = w.run(["ps", "-o", "tty=", "-p", str(pid)], capture_output=True, text=True, timeout=PS_TIMEOUT).stdout
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"the tty of process {pid} could not be read ({err})") from err
    tty = f"/dev/{out.strip()}"
    if not TTY.match(tty):
        raise Refused(f"process {pid} has no terminal tty ({out.strip() or 'none'})")
    return tty


def iterm(tty: str, action: str, w: World, words: str = "") -> str:
    try:
        out = w.run(
            ["osascript", "-", tty, action, words], input=FIND_SESSION, capture_output=True, text=True, timeout=20
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"AppleScript to iTerm2 failed ({err})") from err
    if out.returncode != 0:
        raise Refused(f"AppleScript to iTerm2 failed: {out.stderr.strip()[:200]} (the Automation permission?)")
    if out.stdout.strip() == "no-session":
        raise Refused(f"no iTerm2 session has tty {tty}")
    return out.stdout


def blank_faint(row: list[list[Any]]) -> str:
    # why: a dim hint may hold > or |; only the first cell and a line of pure borders keep dim marks
    text = "".join(ch for ch, _ in row).strip()
    border = bool(text) and all(c in KEEP - set(PROMPT) for c in text)
    first = next((i for i, (ch, _) in enumerate(row) if ch.strip()), -1)
    return "".join(" " if faint and not (border or i == first) else ch for i, (ch, faint) in enumerate(row)).rstrip()


def styled_screen(tty: str, w: World) -> str | None:
    # why: faint (dim) text is blanked; None means no style data is available
    try:
        out = w.run([sys.executable, str(CELLS), tty], capture_output=True, text=True, timeout=STYLE_TIMEOUT)
        if out.returncode != 0:
            return None
        rows = json.loads(out.stdout)
        return "\n".join(blank_faint(row) for row in rows)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def screen_input_empty(tty: str, w: World) -> bool:
    # why: a dim prompt suggestion is not typing, normal-weight text is; told apart by style when iTerm2 gives it
    styled = styled_screen(tty, w)
    return input_empty(iterm(tty, "read", w)) if styled is None else input_empty(styled, hint=False)


def input_empty(screen: str, hint: bool = True) -> bool:
    lines = screen.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        bare = lines[i].strip().strip(BOX).strip()
        if bare[:1] not in PROMPT:
            continue
        # why: Claude Code shows a dim hint (Try "...") on an empty prompt; the screen text cannot tell it from typing
        if hint and PLACEHOLDER.fullmatch(bare[1:].strip()):
            bare = bare[:1]
        if bare[1:].replace(" ", " ").strip():
            return False
        # why: a multi-line input goes on below the prompt line; the first line with text must be the lower border
        below = [s for s in (ln.strip().strip(BOX).strip() for ln in lines[i + 1 :]) if s]
        return bool(below) and below[0].startswith(BORDER)
    return False


def recap_cleared(pid: int, w: World) -> str:
    # why: the owner's /clear can use the marker first; 'by' is the new session, shown now or derived (registry lag)
    marker = read_json(marker_path(pid, w.env)) or {}
    new, old = str(marker.get("by") or ""), str(marker.get("session") or "")
    if not marker.get("used") or not new or marker.get("pid") != pid:
        return ""
    shown = str(registry_entry(pid).get("sessionId") or "")
    return new if shown == new or (shown == old and session_registry.cleared_from(new) == old) else ""


def check_pid(pid: int, label: str, w: World) -> tuple[str, dict[str, Any], str]:
    # why: every check before typing, by process; make clear-session and the make clear-self waiter share it
    entry = registry_entry(pid)
    session = str(entry.get("sessionId") or "")
    if not str(entry.get("name") or "").strip():
        raise Refused(f"{label!r} has no name in Claude Code's session registry to match its cleared line")
    if entry.get("status") != "idle":
        raise Refused(f"{label!r} is not idle (registry status {entry.get('status')!r})")
    marker = check_marker(pid, session, w)
    if tasks := open_tasks(pid, session, w):
        raise Refused("still open: " + "; ".join(tasks))
    tty = tty_of(pid, w)
    if not screen_input_empty(tty, w):
        raise Refused(f"the input line of {label!r} is not empty, or its prompt was not found on screen")
    return tty, marker, str(entry["name"]).strip()


def check_target(name: str, w: World) -> tuple[tab_title.Record, str, dict[str, Any], str]:
    rec = find_target(name, tab_title.live_records())
    tty, marker, reg_name = check_pid(rec.pid, rec.title or rec.name, w)
    return rec, tty, marker, reg_name


@contextlib.contextmanager
def lock(pid: int, env: Mapping[str, str]):  # type: ignore[no-untyped-def]
    path = clear_dir(env) / f"{pid}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError as err:
            try:
                holder, age = path.read_text(encoding="utf-8").strip(), time.time() - path.stat().st_mtime
            except FileNotFoundError:
                continue  # why: the holder let go between the open and the read
            if (holder.isdigit() and not session_registry.alive(int(holder))) or (not holder and age > LOCK_EMPTY):
                path.unlink(missing_ok=True)  # why: a killed run (closed tab, SIGKILL) never reached its finally
                continue
            raise Refused(f"another clear-session runs for process {pid} ({path})") from err
    else:
        raise Refused(f"the lock {path} could not be taken")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def cleared_line(name: str, since: datetime, w: World) -> bool:
    # why: the registered SessionStart hook (session_line.started) logs 'cleared' with the registry name on each /clear
    try:
        rows = session_line.events_log(dict(w.env)).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for row in rows:
        fields = row.split("\t")
        at = parse_at(fields[0]) if len(fields) >= 4 else None
        if at is not None and at.tzinfo is not None and at >= since and fields[2] == name and fields[3] == "cleared":
            return True
    return False


def wait_for(done: Callable[[], Any], w: World, timeout: float) -> Any:
    deadline = w.monotonic() + timeout
    while True:
        if result := done():
            return result
        if w.monotonic() >= deadline:
            return None
        w.sleep(POLL)


def clear(name: str, dry: bool, w: World, timeout: float = SIGNAL_TIMEOUT) -> int:
    # why: the checks run under the lock, just before typing, so two runs never type into one session
    target = find_target(name, tab_title.live_records())
    with lock(target.pid, w.env):
        if new := recap_cleared(target.pid, w):
            w.out(f"{(target.title or target.name)!r} already cleared with the recap (new session {new[:8]})")
            return 0
        rec, tty, marker, reg_name = check_target(name, w)
        what = f"{(rec.title or rec.name)!r} (process {rec.pid}, {tty}, ready since {marker['at']})"
        if dry:
            w.out(f"DRY: every check passed; would type '/clear' + Return into the iTerm2 session on {tty}: {what}")
            return 0
        return type_clear(Typing(rec.pid, tty, reg_name, rec.title, what), w, timeout)


@dataclass(frozen=True)
class Typing:
    pid: int
    tty: str
    reg_name: str
    title: str
    what: str


def type_clear(t: Typing, w: World, timeout: float) -> int:
    # why: the caller holds the lock and ran check_pid just before
    pid, tty, reg_name, title, what = t.pid, t.tty, t.reg_name, t.title, t.what
    since = w.now().replace(microsecond=0)  # why: the log has whole seconds
    if spent := (read_json(marker_path(pid, w.env)) or {}).get("why"):  # why: a tool call since check_pid
        raise Refused(f"the ready marker is spent: {spent}")
    write_json(marker_path(pid, w.env), {**(read_json(marker_path(pid, w.env)) or {}), "typing": since.isoformat()})
    try:
        iterm(tty, "type", w, "/clear")
    except Refused:
        untype(pid, since.isoformat(), w)
        raise
    seen = wait_for(lambda: cleared_line(reg_name, since, w), w, timeout)
    after = wait_for(lambda: settled(pid, w), w, RECAP_WAIT) if seen else None
    resumed = bool(after and after.get("used")) and resume(tty, w, title)
    if not seen:
        w.out(
            f"typed /clear into {what}; no 'cleared' line for {reg_name} in the session events log in {timeout:.0f} s:"
            " it may wait behind a running turn or sit unsent on its input line; look at the tab. Tool calls no longer"
            " spend the marker, so after clearing the line run make clear-ready again"
        )
        return 1
    if not after or not after.get("used"):
        why = (after or {}).get("why") or "the hook did not mark the handover used"
        w.out(f"cleared {what} without the recap ({why})")
        return 1
    new = str(after.get("by", ""))[:8]
    if not resumed:
        w.out(
            f"cleared {what} with the recap (new session {new}); its input line was not empty, so {CONTINUE!r} was not typed"
        )
        return 1
    renamed = f" renamed {title.strip()!r} and" if title.strip() else ""
    w.out(f"cleared {what} with the recap; new session {new}{renamed} told: {CONTINUE}")
    return 0


def untype(pid: int, stamp: str, w: World) -> None:
    # why: only a /clear that was never typed drops 'typing'; an unseen one may be queued behind a running turn,
    # and a tool call in that turn must not spend the marker it needs; spend() ignores it past HOOK_TTL, as recap() does
    marker = read_json(path := marker_path(pid, w.env))
    if marker and marker.get("typing") == stamp and not marker.get("used"):
        write_json(path, {k: v for k, v in marker.items() if k != "typing"})


def resume(tty: str, w: World, title: str = "") -> bool:
    # why: the recap is only context; the cleared session waits for a prompt, so one line sets it going
    lines = [f"/rename {' '.join(title.split())}"] if title.strip() else []
    for line in [*lines, CONTINUE]:  # why: /clear leaves the topic name on the phone; /rename gives it the tab title
        if not wait_for(lambda: screen_input_empty(tty, w), w, RECAP_WAIT):
            return False
        iterm(tty, "type", w, line)
    return True


def settled(pid: int, w: World) -> dict[str, Any] | None:
    marker = read_json(marker_path(pid, w.env)) or {}
    return marker if marker.get("used") or marker.get("why") else None


def recap(payload: Mapping[str, Any], w: World) -> str:
    # why: worktree_sweep.py calls it on every SessionStart; only a /clear of a session with a ready marker gets one
    pid_text = w.env.get("CLAUDE_PID", "").strip()
    if payload.get("source") != "clear" or not pid_text.isdigit():
        return ""
    pid, new = int(pid_text), str(payload.get("session_id") or "")
    marker = read_json(marker_path(pid, w.env))
    if marker is None or marker.get("used"):
        return ""
    try:
        check_marker(pid, str(marker.get("session") or ""), w, HOOK_TTL)
        old = session_registry.cleared_from(new) if new else ""
        if old and old != marker.get("session"):
            raise Refused("the cleared session is not the one the marker names")
        text = handover_path(pid, w.env).read_text(encoding="utf-8")
    except (Refused, OSError) as err:
        write_json(marker_path(pid, w.env), {**marker, "why": str(err)})  # why: clear-session reports the reason
        return ""
    write_json(marker_path(pid, w.env), {**marker, "used": w.now().isoformat(timespec="seconds"), "by": new})
    head = "Recap from before /clear (the handover this session wrote with make clear-ready)"
    return f"{head}; first set your tab title again with make tab TITLE=...:\n\n{text}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="/clear with a recap (make clear-self runs it on the session itself)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("ready", help="the session to be cleared confirms (make clear-ready)")
    r.add_argument("--handover", required=True, type=Path)
    r.add_argument("--tasks", default="", help="'closed': no subagent, shell, Monitor, workflow or job runs")
    c = sub.add_parser("clear", help="another session clears a stuck ready session (make clear-session)")
    c.add_argument("--name", required=True)
    c.add_argument("--dry", default="", help="any value but empty or 0 runs the checks and types nothing")
    args = ap.parse_args(argv)
    w = World()
    try:
        if args.cmd == "ready":
            w.out(ready(args.handover, args.tasks == "closed", w))
            return 0
        return clear(args.name, args.dry.strip() not in ("", "0"), w)
    except Refused as err:
        print(f"clear-session: refused: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
