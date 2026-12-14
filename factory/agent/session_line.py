"""This session's name, id and project at session start: wiki/projects/loose-ends.md, lane LE-8."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.find_root(__file__)
hartlib.root.use("factory/agent", root=ROOT)
import events  # noqa: E402
import session_registry  # noqa: E402
import tab_title  # noqa: E402

PAGES = Path("wiki") / "projects"
LEAD = re.compile(r"^Lead: (.+?), since ", re.M)
STATUS = re.compile(r"^Status: (\S+)", re.M)
ADDRESS = "ListAgents lists the names the desk can address"


def read_entry(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def entry(session_id: str, env: dict[str, str] | None = None, folder: Path | None = None) -> dict[str, Any]:
    env = dict(os.environ) if env is None else env
    folder = folder or session_registry.sessions_dir()
    pid = env.get("CLAUDE_PID", "")
    # why: the name lives in the registry under the pid through a /clear; the session id there may still be the old one
    found = read_entry(folder / f"{pid}.json") if pid.isdigit() else {}
    if found or not session_id:
        return found
    for path in sorted(folder.glob("*.json")):
        data = read_entry(path)
        if data.get("sessionId") == session_id:
            return data
    return {}


def lead_of(names: set[str], pages: Path, claimed: dict[str, str] | None = None) -> list[str]:
    out = []
    for page in sorted(pages.glob("*.md")):
        try:
            text = page.read_text(encoding="utf-8")
        except OSError:
            continue
        status = STATUS.search(text)
        mine = names | ({claimed[page.stem]} if claimed and page.stem in claimed else set())
        if status and status.group(1).lower().startswith("active") and mine & set(LEAD.findall(text)):
            out.append(page.stem)
    return out


def claimed_titles(name: str, session_id: str, env: dict[str, str] | None = None) -> dict[str, str]:
    # why: /clear removes the tab title record, and the Lead line holds the title, so the takeover event links the two
    given = (env or {}).get("HART_EVENTS_DIR")
    folder = Path(given) if given else None
    latest: dict[str, dict[str, Any]] = {}
    try:
        for ev in events.read(date.min, folder, kinds=("coordinator",)):
            if ev.get("kind") == "coordinator" and isinstance(ev.get("project"), str):
                latest[ev["project"]] = ev
    except OSError:
        return {}
    return {
        slug: str(ev.get("title") or ev.get("name") or "")
        for slug, ev in latest.items()
        if (name and ev.get("name") == name) or (session_id and ev.get("session") == session_id)
    }


def line(
    session_id: str,
    project: Path,
    env: dict[str, str] | None = None,
    folder: Path | None = None,
    titles: Path | None = None,
) -> str:
    data = entry(session_id, env, folder)
    name = str(data.get("name") or "").strip()
    sid = session_id or str(data.get("sessionId") or "")
    ref = f" [{sid[:8]}]" if sid else ""
    title = own_title(env, titles)
    if not name:
        why = "no name in Claude Code's session registry" if data else "not found in Claude Code's session registry"
        known = f"tab title {title}{ref}" if title else f"{why}{ref}"
        return f"This session: {known}, no project known; {ADDRESS}; {advice(title)}"
    leads = lead_of({name, title} - {""}, project / PAGES, claimed_titles(name, sid, env))
    role = f"lead of {', '.join(leads)}" if leads else "no project"
    shown = f"{title}{ref} (ListAgents name {name})" if title and title != name else f"{name}{ref}"
    return f"This session: {shown}, {role} (messages to {name} are for this session; {ADDRESS}); {advice(title)}"


def own_title(env: dict[str, str] | None = None, folder: Path | None = None) -> str:
    env = dict(os.environ) if env is None else env
    pid = env.get("CLAUDE_PID", "")
    found = tab_title.read_record((folder or tab_title.titles_dir(env)) / f"{pid}.json") if pid.isdigit() else None
    return found.title if found else ""


def advice(title: str) -> str:
    # why: owner D1214-7363; sessions are named by their tab title, which the owner reads
    named = "" if title else 'name this session with make tab TITLE="..." (one title per running session). '
    return f"{named}{tab_title.RESTART_NOTE}"


def events_log(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    return Path(env.get("HART_SESSION_EVENTS") or Path.home() / ".cache" / "hart" / "session-events.log")


def started(session_id: str, source: str, env: dict[str, str] | None = None, folder: Path | None = None) -> None:
    # why: /clear keeps the tab title and the name, so the owner's tab and the desk's lists would go stale (owner)
    event = {"startup": "new", "clear": "cleared"}.get(source)
    if event is None:
        return
    tab_title.set_title(tab_title.NEW_TITLE, env)
    tab_title.forget(env)  # why: the tab no longer shows the old title, so its record goes too
    data = entry(session_id, env, folder)
    ref = str(data.get("sessionId") or session_id)[:8]
    name = str(data.get("name") or "").strip() or "-"
    log = events_log(env)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')}\t{ref}\t{name}\t{event}\n")
    except OSError as err:
        print(f"session_line: {log} not written ({err})", file=sys.stderr)  # why: the session start goes on


def last_context(session_id: str, env: dict[str, str] | None = None) -> str:
    # why: the session's own reading in its statusline state (statusline_context.py, key "*"); none is "-"
    env = dict(os.environ) if env is None else env
    folder = Path(env.get("HART_STATUSLINE_DIR") or Path.home() / ".cache" / "hart" / "statusline")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
        return "-"
    reading = read_entry(folder / f"{session_id}.json").get("*")
    pct = reading.get("pct") if isinstance(reading, dict) else None
    return f"{pct}%" if type(pct) is int else "-"


def ended(session_id: str, reason: str, env: dict[str, str] | None = None, folder: Path | None = None) -> None:
    # why: D1214-8f89 session lifetime and fill rate; a fifth and sixth field, so the four-field readers skip the row
    data = entry(session_id, env, folder)
    ref = str(data.get("sessionId") or session_id)[:8] or "-"  # why: as started(), so start and end rows pair by id
    name = str(data.get("name") or "").strip() or "-"
    row = [datetime.now().astimezone().isoformat(timespec="seconds"), ref, name, "ended"]
    row += [re.sub(r"\W", "", reason) or "other", last_context(session_id, env)]
    log = events_log(env)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write("\t".join(row) + "\n")
    except OSError as err:
        print(f"session_line: {log} not written ({err})", file=sys.stderr)


def idle_since(since: datetime, env: dict[str, str] | None = None) -> list[str]:
    # why: new sessions send the desk no hello (D1214-54aa); the log is append-only, so only lines after the last brief count
    try:
        rows = events_log(env).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    newest: dict[str, tuple[datetime, str]] = {}
    for row in rows:
        fields = row.split("\t")
        try:
            when = datetime.fromisoformat(fields[0])
        except ValueError:
            continue
        if len(fields) == 4 and fields[3] in ("new", "cleared") and when > since:
            if fields[1] not in newest or when >= newest[fields[1]][0]:
                newest[fields[1]] = (when, f"{fields[2]} [{fields[1]}] {fields[3]}")
    return [text for _, text in sorted(newest.values())]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""), help="the session id")
    ap.add_argument(
        "--idle-since", type=datetime.fromisoformat, help="print the sessions started or cleared after this time"
    )
    ap.add_argument("--ended", metavar="REASON", help="log the session's end (the SessionEnd hook)")
    args = ap.parse_args(argv)
    if args.ended is not None:
        ended(args.session, args.ended)
        return 0
    if args.idle_since:
        since = args.idle_since if args.idle_since.tzinfo else args.idle_since.astimezone()
        print("\n".join(idle_since(since)) or "none started or cleared")
        return 0
    print(line(args.session, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
