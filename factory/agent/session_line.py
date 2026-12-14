"""This session's name, id and project at session start: wiki/projects/loose-ends.md, lane LE-8."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.find_root(__file__)
hartlib.root.use("factory/agent", root=ROOT)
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


def lead_of(name: str, pages: Path) -> list[str]:
    out = []
    for page in sorted(pages.glob("*.md")):
        try:
            text = page.read_text(encoding="utf-8")
        except OSError:
            continue
        status = STATUS.search(text)
        if status and status.group(1).lower().startswith("active") and name in LEAD.findall(text):
            out.append(page.stem)
    return out


def line(session_id: str, project: Path, env: dict[str, str] | None = None, folder: Path | None = None) -> str:
    data = entry(session_id, env, folder)
    name = str(data.get("name") or "").strip()
    sid = session_id or str(data.get("sessionId") or "")
    ref = f" [{sid[:8]}]" if sid else ""
    if not name:
        why = "no name in Claude Code's session registry" if data else "not found in Claude Code's session registry"
        return f"This session: {why}{ref}, no project known; {ADDRESS}"
    leads = lead_of(name, project / PAGES)
    role = f"lead of {', '.join(leads)}" if leads else "no project"
    return f"This session: {name}{ref}, {role} (messages to {name} are for this session; {ADDRESS})"


def events_log(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    return Path(env.get("HART_SESSION_EVENTS") or Path.home() / ".cache" / "hart" / "session-events.log")


def started(session_id: str, source: str, env: dict[str, str] | None = None, folder: Path | None = None) -> None:
    # why: /clear keeps the tab title and the name, so the owner's tab and the desk's lists would go stale (owner)
    if source not in ("clear", "startup"):
        return
    tab_title.set_title("new session", env)
    if source != "clear":
        return
    data = entry(session_id, env, folder)
    ref = str(data.get("sessionId") or session_id)[:8]
    name = str(data.get("name") or "").strip() or "-"
    log = events_log(env)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')}\t{ref}\t{name}\tcleared\n")
    except OSError as err:
        print(f"session_line: {log} not written ({err})", file=sys.stderr)  # why: the session start goes on


def cleared_since(since: datetime, env: dict[str, str] | None = None) -> list[str]:
    # why: the log is append-only; a session cleared before the last brief may be working again, so only newer lines count
    try:
        rows = events_log(env).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for row in rows:
        fields = row.split("\t")
        try:
            when = datetime.fromisoformat(fields[0])
        except ValueError:
            continue
        if len(fields) == 4 and fields[3] == "cleared" and when > since:
            out.append(f"{fields[2]} [{fields[1]}]")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""), help="the session id")
    ap.add_argument("--cleared-since", type=datetime.fromisoformat, help="print the sessions cleared after this time")
    args = ap.parse_args(argv)
    if args.cleared_since:
        since = args.cleared_since if args.cleared_since.tzinfo else args.cleared_since.astimezone()
        print("\n".join(cleared_since(since)) or "none cleared")
        return 0
    print(line(args.session, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
