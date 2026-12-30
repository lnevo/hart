#!/usr/bin/env hart-python
"""Lane T11a of wiki/projects/headquarters.md: make ask's card fields, make ask-context and owner info requests."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import decisions
import events
import session_registry
from decisions_side import append_once, read_jsonl, recent, side_file

MAX_CONTEXT = 1500
MAX_WHY = 300
MAX_BLOCKS = 200
MAX_LINKS = 6
MAX_INFO = 1000
SHOWN_QUESTION, SHOWN_INFO = 80, 300
MORE = "... (make orient has the rest)"
INFO_LINE = 'Owner wants more info on {id} ({question}): "{text}" To answer: make ask-context ID={id} CONTEXT="..."'
CARD_FIELDS = ("why", "context", "blocks", "links", "confidence", "mockup")
CONFIDENCE = re.compile(r"(?:high|medium|low|100|\d{1,2})%?", re.I)
MOCKUP = re.compile(r"https://claude\.ai/[\w\-./?=&#%~]+")
LINK = re.compile(r"pr:\d{1,6}|project:[a-z0-9][a-z0-9-]*|https://[\w\-./?=&#%~:+]+")
# why: the status data is private, but logins, keys, public IP addresses and paths still stay out of it (R4)
PUBLIC_IPV4 = re.compile(
    r"(?<![\d.])(?!(?:10|127|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01]))\.)\d{1,3}(?:\.\d{1,3}){3}(?![\d.]*\d)"
)
LOCAL_HOST = re.compile(r"\b[\w-]+\.(?:local|lan|internal|home\.arpa)\b", re.I)
LOCAL_PATH = re.compile(r"(?:/Users/|/home/|~/)\S")
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\bssh-(?:rsa|ed25519|dss)\s|\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]"
    r"|\bgh[pousr]_\w{20,}|\bsk-[\w-]{20,}|\b[0-9a-f]{64,}\b",
    re.I,
)
NO_CONTEXT = (
    "warning: no CONTEXT= or CONTEXT_FILE= given; the card shows 'No context given' and the owner may ask for more "
    'info. Add it later: make ask-context ID={id} CONTEXT="..."'
)


def private_problem(text: str, check: decisions.NameCheck | None) -> str:
    if check is None:
        return f"the private-name check ({decisions.NAME_CHECK}) could not load"
    if check(text):
        return "it holds the private name (R4)"
    if decisions.EMAIL.search(text):
        return "it holds an email address"
    if PUBLIC_IPV4.search(text):
        return "it holds a public IP address (R4)"
    if LOCAL_HOST.search(text):
        return "it holds a local host name (R4)"
    if LOCAL_PATH.search(text):
        return "it holds a local path"
    if SECRET.search(text):
        return "it looks like a login, key or secret (R4)"
    return ""


class Given(NamedTuple):
    why: str = ""
    context: str = ""
    context_file: str = ""
    blocks: str = ""
    links: str = ""
    confidence: str = ""
    mockup: str = ""


def context_text(text: str, path: str) -> str:
    if text.strip() and path.strip():
        raise decisions.DecisionError("give CONTEXT= or CONTEXT_FILE=, not both")
    if path.strip():
        try:
            text = Path(path).expanduser().read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise decisions.DecisionError(f"CONTEXT_FILE={path!r} was not read ({type(err).__name__})") from err
    lines = [" ".join(ln.split()) for ln in text.strip().splitlines()]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(out) > MAX_CONTEXT:
        raise decisions.DecisionError(f"the context is {len(out)} characters; keep it under {MAX_CONTEXT}")
    return out


def checked(what: str, text: str, limit: int, check: decisions.NameCheck | None) -> str:
    text = " ".join(text.split())
    if len(text) > limit:
        raise decisions.DecisionError(f"{what} is {len(text)} characters; keep it under {limit}")
    problem = private_problem(text, check) if text else ""
    if problem:
        raise decisions.DecisionError(f"{what} goes into the status data and {problem}; reword it")
    return text


def card_fields(given: Given, check: decisions.NameCheck | None) -> dict[str, Any]:
    context = context_text(given.context, given.context_file)
    problem = private_problem(context, check) if context else ""
    if problem:
        raise decisions.DecisionError(f"the context goes into the status data and {problem}; reword it")
    links = [x.strip() for x in given.links.split("|") if x.strip()]
    bad = [x for x in links if not LINK.fullmatch(x) or private_problem(x, check)]
    if bad or len(links) > MAX_LINKS:
        raise decisions.DecisionError(
            f'LINKS="pr:N|project:slug|https://..." takes up to {MAX_LINKS} links; not one: {", ".join(bad) or "-"}'
        )
    confidence = given.confidence.strip().lower()
    if confidence and not CONFIDENCE.fullmatch(confidence):
        raise decisions.DecisionError("CONFIDENCE= is high, medium, low or a percent (0-100)")
    if confidence and confidence[0].isdigit() and not confidence.endswith("%"):
        confidence += "%"
    mockup = given.mockup.strip()
    if mockup and not MOCKUP.fullmatch(mockup):
        raise decisions.DecisionError(
            "MOCKUP= takes a claude.ai artifact link (https://claude.ai/...); a local path or another host is not one"
        )
    fields: dict[str, Any] = {
        "why": checked("WHY=", given.why, MAX_WHY, check),
        "context": context,
        "blocks": checked("BLOCKS=", given.blocks, MAX_BLOCKS, check),
        "links": links,
        "confidence": confidence,
        "mockup": mockup,
    }
    return {k: v for k, v in fields.items() if v}


def stamp(at: Any) -> float:
    # why: times from the server (UTC) and this Mac (local offset) compare as instants; unreadable is -1
    try:
        return datetime.fromisoformat(str(at)).timestamp()
    except (ValueError, TypeError):
        return -1.0


def latest_by_id(recs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for rec in recs:
        did, at = str(rec.get("id") or ""), stamp(rec.get("at"))
        if did and at >= 0 and (did not in out or at >= stamp(out[did]["at"])):
            out[did] = rec
    return out


class Cards(NamedTuple):
    added: dict[str, dict[str, Any]]  # why: the newest make ask-context per decision
    infos: dict[str, dict[str, Any]]  # why: the newest owner info request per decision

    @classmethod
    def load(cls) -> Cards:
        return cls(
            latest_by_id(read_jsonl(side_file("context.jsonl"))), latest_by_id(read_jsonl(side_file("info.jsonl")))
        )

    def card(self, ev: dict[str, Any]) -> dict[str, Any]:
        did = str(ev.get("id") or "")
        out = {k: ev[k] for k in CARD_FIELDS if ev.get(k)}
        add, info = self.added.get(did), self.infos.get(did)
        if add:
            out["context"] = str(add.get("context") or "")
            out["context_added"] = {"at": str(add["at"]), "session": str(add.get("session") or "")}
        # why: context added after the request answers it, and the card's waiting band goes
        if info and not (add and stamp(add["at"]) >= stamp(info["at"])):
            out["info"] = {"at": str(info.get("sent") or info["at"]), "text": str(info.get("text") or "")}
        return out


def clip(text: str, limit: int, more: str) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + more


def takers(q: decisions.Waiting, running: list[session_registry.Session]) -> list[session_registry.Session]:
    """The running sessions a request is for: the one that asked, else the leads of its project; none is anyone."""
    same = [s for s in running if q["asker"] and q["asker"] in s.ids()]
    if same:
        return same
    asker = " ".join(q["session"].split()).casefold()
    named = [s for s in running if asker and asker in (s.name.casefold(), s.title.casefold())]
    if named:
        return named
    import hartlib.root  # why: the portal build imports this file with no hartlib on its path

    hartlib.root.use("factory/repo", root=hartlib.root.find_root(__file__))
    import job_record

    leads = [x for x in job_record.leads() if x.project == q["project"]]
    return [s for s in running if leads and any(x.of(s.ids(), {s.name, s.title} - {""}) for x in leads)]


def info_lines(items: list[decisions.Waiting], session: str | None = None, at_start: bool = False) -> list[str]:
    """The open info requests: every one with who gets it, or with a session id only the lines that session is shown."""
    asked = [q for q in items if q["card"].get("info")]
    if not asked:
        return []
    running = [s for s in session_registry.sessions() or [] if session_registry.alive(s.pid)]
    me = session_registry.find(session) if session is not None else None
    out = []
    for q in asked:
        text, to = q["card"]["info"]["text"], takers(q, running)
        if me is None:
            names = ", ".join(s.title or s.name for s in to) or "every session at its start"
            out.append(INFO_LINE.format(id=q["id"], question=q["text"], text=text) + f" [shown to {names}]")
        elif me.pid in [s.pid for s in to] or (at_start and not to):
            question = clip(q["text"], SHOWN_QUESTION, "...")
            out.append(INFO_LINE.format(id=q["id"], question=question, text=clip(text, SHOWN_INFO, MORE)))
    return out


def closed_notes(items: list[decisions.Waiting], now: datetime) -> list[str]:
    """The owner's recent notes on decisions that no longer wait, which info_lines leaves out."""
    still, added = {q["id"] for q in items}, latest_by_id(read_jsonl(side_file("context.jsonl")))
    notes = [
        r
        for r in recent("info.jsonl", now)
        if r.get("id") not in still and stamp(added.get(str(r.get("id")), {}).get("at")) < stamp(r.get("at"))
    ]
    if not notes:
        return []
    evs = list(events.read((now - timedelta(days=decisions.LOOKBACK_DAYS)).date()))
    found, recs = decisions.asks(evs)[0], decisions.all_recorded()
    out = [f"Owner notes on closed decisions, last {decisions.ANSWER_DAYS} days ({len(notes)}):"]
    for r in notes:
        st = decisions.state_of(str(r.get("id")), evs, recs)
        state = " ".join(x for x in (st.state, st.pick) if x)
        out.append(f'  {st.id} ({found.get(st.id, {}).get("text", "")}) [{state}]: "{r.get("text")}"')
    return out


def start_lines(session: str, now: datetime | None = None) -> list[str]:
    if not read_jsonl(side_file("info.jsonl")):
        return []
    return info_lines(decisions.recent_questions(now or events.now()), session, at_start=True)


def ask_event(did: str, now: datetime, folder: Path | None = None) -> dict[str, Any]:
    found, _ = decisions.asks(events.read((now - timedelta(days=decisions.LOOKBACK_DAYS)).date(), folder))
    ev = found.get(did)
    if ev is None:
        raise decisions.DecisionError(f"no decision {did} in the event log of the last {decisions.LOOKBACK_DAYS} days")
    return ev


def add_context(
    did: str, given: Given, session: str = "", *, now: datetime | None = None, folder: Path | None = None
) -> dict[str, Any]:
    if not decisions.ID.fullmatch(did):
        raise decisions.DecisionError(f"ID={did!r} is not a decision id (D<MMDD>-<4 hex>)")
    when = now or events.now()
    ev = ask_event(did, when, folder)
    st = decisions.state_of(did, list(events.read((when - timedelta(days=decisions.LOOKBACK_DAYS)).date(), folder)))
    if st.state != "waiting":
        raise decisions.DecisionError(f"{did} is {st.state}; context goes on a decision still waiting")
    context = card_fields(Given(context=given.context, context_file=given.context_file), decisions.name_check())
    if not context.get("context"):
        raise decisions.DecisionError('CONTEXT="..." or CONTEXT_FILE=<file> is needed')
    who = " ".join(session.split()) or str(ev.get("session") or "") or "an unnamed session"
    rec = {"id": did, "at": when.isoformat(), "session": who, "context": context["context"]}
    append_once(side_file("context.jsonl"), rec, lambda old: old == rec)
    return rec


def record_info(ln: dict[str, Any], now: datetime, folder: Path | None = None) -> bool:
    # why: the owner's request on a card: an "info" line, or a note with no pick, which is what the GM tray sends
    did, text = str(ln.get("id") or ""), " ".join(str(ln.get("text") or ln.get("note") or "").split())[:MAX_INFO]
    if not decisions.ID.fullmatch(did) or not text:
        raise decisions.DecisionError(f"info request {did!r} has no decision id or text")
    ask_event(did, now, folder)
    rec = {"id": did, "at": now.isoformat(), "sent": str(ln.get("at") or ""), "seq": ln.get("seq"), "text": text}
    return append_once(side_file("info.jsonl"), rec, lambda old: old.get("seq") == rec["seq"] and old.get("id") == did)


def own_session() -> str:
    me = session_registry.find("")
    return me.title or me.name


def own_id(session: str) -> str:
    # why: SESSION= may name another session, and then this one's id is not the asker's
    me = session_registry.find("")
    return me.id if session.casefold() in (me.name.casefold(), me.title.casefold()) else ""


def run_ask(args: argparse.Namespace) -> None:
    given = Given(args.why, args.context, args.context_file, args.blocks, args.links, args.confidence, args.mockup)
    card = card_fields(given, decisions.name_check())
    session = args.session.strip() or own_session()
    asked = decisions.Question(
        args.project, args.question, decisions.split_options(args.options), args.lane, session,
        decisions.current_branch(), card or None, own_id(session),
    )  # fmt: skip
    try:
        ev = decisions.ask(asked)
    except decisions.AlreadyAsked as err:
        print(err)  # why: the existing id is the result; the caller uses it as it would a new one
        return
    print(
        f"Asked {ev['id']}; the status portal lists it at its next build. Card: {decisions.CARD_URL.format(id=ev['id'])}"
    )
    if not card.get("context"):
        print(NO_CONTEXT.format(id=ev["id"]), file=sys.stderr)
    print("Answer blocks:")
    for i, option in enumerate(ev["options"]):
        print("\n" + decisions.block(ev["id"], ev["project"], ev.get("lane", ""), decisions.LETTERS[i], option))


def run_context(args: argparse.Namespace) -> None:
    given = Given(context=args.context, context_file=args.context_file)
    rec = add_context(args.id.strip(), given, args.session.strip() or own_session())
    print(f"Context added to {rec['id']} by {rec['session']}; the card shows it at the portal's next build.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask", help="log a decision waiting on the owner, with its card fields")
    a.add_argument("--project", default="", help=f"the wiki/projects page slug, or {events.UNOWNED} for one-off work")
    a.add_argument("--question", default="")
    a.add_argument("--options", default="", help='"A|B|C", recommended first')
    a.add_argument("--lane", default="")
    a.add_argument("--session", default="", help="who asks, for answers and info requests; this session by default")
    a.add_argument("--why", default="", help="why the first option is recommended")
    a.add_argument("--context", default="")
    a.add_argument("--context-file", default="")
    a.add_argument("--blocks", default="", help="what waits on the answer")
    a.add_argument("--links", default="", help='"pr:N|project:slug|https://..."')
    a.add_argument("--confidence", default="", help="the advisor's confidence: high, medium, low or a percent")
    a.add_argument("--mockup", default="", help="a claude.ai artifact link")
    c = sub.add_parser("context", help="add or replace the context of a waiting decision")
    c.add_argument("--id", default="")
    c.add_argument("--context", default="")
    c.add_argument("--context-file", default="")
    c.add_argument("--session", default="")
    args = ap.parse_args(argv)
    try:
        (run_ask if args.cmd == "ask" else run_context)(args)
    except decisions.DecisionError as err:
        print(f"decisions: {err}", file=sys.stderr)
        return 2
    except OSError as err:
        print(f"decisions: not written: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
