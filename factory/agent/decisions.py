#!/usr/bin/env hart-python
"""Lane P-L27 of wiki/projects/process-reset.md: owner decisions waiting, asked and answered from any session."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple, TypedDict

import events
import git_cmd
from decisions_side import (
    answers_file,
    comment_ids,
    comment_lines,
    picks_file,
    ticket_ids,
    ticket_lines,
)
from decisions_side import append_once as append_once  # why: the callers of decisions.<name> keep working
from decisions_side import read_jsonl as read_jsonl
from decisions_side import refused_ids as refused_ids
from decisions_side import side_file as side_file

NAME_CHECK = "ops/hart-ops/card_pipeline/private_name.py"
PROJECT_FOLDERS = ("wiki/projects", "archive/history/wiki/projects")
LETTERS = "ABCDEF"
MAX_QUESTION = 400
MAX_OPTION = 160
LOOKBACK_DAYS = 30
ANSWER_DAYS = 3
ID = re.compile(r"D\d{4}-[0-9a-f]{4}")
TICKET_ID = re.compile(r"T\d{4}-[0-9a-f]{6}")
# why: private IPv4 ranges (RFC 1918, link-local, carrier-grade NAT); R4 keeps LAN addresses out of public text
LAN_ADDRESS = re.compile(
    r"(?<![\d.])(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}"
    r"|169\.254(?:\.\d{1,3}){2}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])(?:\.\d{1,3}){2})(?![\d.]*\d)"
)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
BLOCK_LINE = re.compile(r"make answer ID=(D\d{4}-[0-9a-f]{4}) PICK=([A-Fa-f])\b")
# why: a page bullet may end "Options: recommended | other"; without that the owner answers in words (NOTE)
PAGE_OPTIONS = re.compile(r"\s*\bOptions?:\s*(?P<options>[^|]+(?:\|[^|]+)+)$", re.I)
PAGE_DEFAULT = ["Answer it now (the owner's words go in NOTE)", "Not now: leave it on the page"]
CARD_URL = "https://www.hartrailroad.com/admin/#decisions"
HELD_BACK = "A question held back from the public page ({flag}); the session the owner talks to asks it."
ORIENT_HEAD = (
    "Owner questions waiting ({n}; the session the owner talks to asks them, make answer records the pick; "
    "make answer-status ID=<id> before re-asking one older than a few minutes):"
)
CLOSED_HEAD = "Owner questions answered elsewhere (dismiss any open prompt for them; do not ask them again):"
NameCheck = Callable[[str], bool]


class DecisionError(Exception):
    pass


class State(NamedTuple):
    id: str
    state: str  # why: waiting, answered or none, as make answer-status prints it
    pick: str = ""
    at: str = ""  # why: when it was answered, from the answer event


class AlreadyAsked(DecisionError):
    def __init__(self, state: State) -> None:
        super().__init__(state_line(state))
        self.state = state


def state_line(st: State) -> str:
    if st.state == "answered":
        return f"already answered: {st.id} = {st.pick}"
    return f"already asked: {st.id} waiting (make answer-status ID={st.id})"


class Waiting(TypedDict):
    id: str
    at: str
    project: str
    lane: str
    session: str
    text: str
    options: list[str]
    flag: str  # why: the public-text problem, if any; the portal then shows HELD_BACK, the session the real text
    card: dict[str, Any]  # why: decisions_ask.card: why, context, links, mockup, info request, for the GM tray


class Answer(TypedDict):
    at: str
    id: str
    project: str
    lane: str
    session: str
    branch: str
    question: str
    pick: str
    option: str
    note: str


def repo_root(main: bool = False) -> Path | None:
    # why: the status build runs this from a code cache outside any checkout and names the checkout in HART_REPO
    if os.environ.get("HART_REPO"):
        return Path(os.environ["HART_REPO"])
    # why: main=True: the main checkout follows main, so a branch's page edit asks nothing before it merges
    ask = ("--path-format=absolute", "--git-common-dir") if main else ("--show-toplevel",)
    try:
        found = git_cmd.git("rev-parse", *ask, cwd=Path(__file__).resolve().parent, timeout=10, check=False)
    except git_cmd.GitCommandError:
        return None
    if not found:
        return None
    return Path(found).parent if main else Path(found)


def name_check(repo: Path | None = None) -> NameCheck | None:
    repo = repo or repo_root()
    path = repo / NAME_CHECK if repo else None
    if path is None or not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("hart_private_name_decisions", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (OSError, SyntaxError):
        return None
    check: NameCheck = module.contains_private_name
    return check


def public_problem(text: str, check: NameCheck | None) -> str:
    if check is None:
        return f"the private-name check ({NAME_CHECK}) could not load"
    if check(text):
        return "it holds the private name"
    if LAN_ADDRESS.search(text):
        return "it holds a LAN address"
    if EMAIL.search(text):
        return "it holds an email address"
    return ""


def project_page(slug: str, repo: Path | None = None) -> Path | None:
    repo = repo or repo_root()
    if repo is None:
        return None
    return next((repo / f / f"{slug}.md" for f in PROJECT_FOLDERS if (repo / f / f"{slug}.md").is_file()), None)


def ask_problem(ev: dict[str, Any], check: NameCheck | None) -> str:
    texts = [str(ev.get("text", "")), *(str(o) for o in ev.get("options") or [])]
    return next((p for p in (public_problem(t, check) for t in texts) if p), "")


def decision_id(at: str, project: str, question: str) -> str:
    digest = hashlib.sha256(f"{at}\n{project}\n{question}".encode()).hexdigest()[:4]
    return f"D{at[5:7]}{at[8:10]}-{digest}"


def split_options(raw: str) -> list[str]:
    return [o.strip() for o in raw.split("|")]


class Question(NamedTuple):
    project: str
    text: str
    options: list[str]
    lane: str = ""
    session: str = ""
    branch: str = ""
    card: dict[str, Any] | None = None  # why: decisions_ask's checked fields (why, context, links, mockup ...)


def ask(
    asked: Question,
    *,
    at: datetime | None = None,
    folder: Path | None = None,
    check: NameCheck | None = None,
    repo: Path | None = None,
) -> dict[str, Any]:
    project = str(events.project_slug(asked.project or "")).strip()
    question = " ".join(asked.text.split())
    options = [" ".join(o.split()) for o in asked.options]
    lane, session, branch = asked.lane, asked.session, asked.branch
    if not project:
        raise DecisionError(
            f"PROJECT= is needed: the slug of the wiki/projects page the decision belongs to, or {events.UNOWNED}"
        )
    # why: one-off work has no page and still asks; events.UNOWNED is the project the portal shows it under
    if project != events.UNOWNED and project_page(project, repo) is None:
        # why: work.build_projects makes a project of any slug an event names, so a typo would show a phantom project
        raise DecisionError(f"PROJECT={project!r} has no page in {' or '.join(PROJECT_FOLDERS)}")
    if not question:
        raise DecisionError('Q="..." is needed: the question, in one line')
    if not 2 <= len(options) <= len(LETTERS) or not all(options):
        raise DecisionError(f'OPTIONS="A|B|C" needs 2 to {len(LETTERS)} options, none empty, recommended first')
    if len(question) > MAX_QUESTION or any(len(o) > MAX_OPTION for o in options):
        raise DecisionError(f"keep the question under {MAX_QUESTION} characters and each option under {MAX_OPTION}")
    check = check or name_check()
    for what, text in [("the question", question), *((f"option {LETTERS[i]}", o) for i, o in enumerate(options))]:
        problem = public_problem(text, check)
        if problem:
            raise DecisionError(f"{what} is shown on the public status portal and {problem}; reword it")
    when = at or events.now()
    key = ask_key(project, question)
    earlier = twin_state(key, list(events.read((when - timedelta(days=LOOKBACK_DAYS)).date(), folder)), when)
    if earlier is not None:
        raise AlreadyAsked(earlier)
    did = decision_id(when.isoformat(), project, question)
    return events.append(
        "ask", question, at=when, folder=folder, id=did, project=project, lane=lane, session=session, branch=branch,
        options=options, key=key, **(asked.card or {}),
    )  # fmt: skip


def ask_key(project: str, question: str) -> str:
    # why: case, spacing and the closing mark differ between sessions that ask the same thing
    text = " ".join(question.casefold().split()).rstrip("?.! ")
    return f"ask:{project}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"


def answered_at(evs: Iterable[dict[str, Any]]) -> dict[str, str]:
    return {str(ev["id"]): str(ev.get("at", "")) for ev in evs if ev.get("kind") == "answer" and ev.get("id")}


def state_of(did: str, evs: list[dict[str, Any]], recs: list[Answer] | None = None) -> State:
    found, _ = asks(evs)
    ev = found.get(did)
    if ev is None:
        return State(did, "none")
    when = answered_at(evs)
    key = str(ev.get("key") or "")
    # why: questions() closes every ask of a key when one is answered, so the twin's answer is this one's too
    # why: only an answer logged at or after this ask closes it; an older answer of the key is an earlier question
    closer = (
        did
        if did in when
        else next(
            (d for d in when if key and found.get(d, {}).get("key") == key and when[d] >= str(ev.get("at", ""))), ""
        )
    )
    if not closer:
        return State(did, "waiting")
    rec = next((r for r in (all_recorded() if recs is None else recs) if r["id"] == closer), None)
    pick = f"{rec['pick']}. {rec['option']}" if rec else "(the pick is not in this machine's answers file)"
    return State(did, "answered", pick, when[closer])


def twin_state(key: str, evs: list[dict[str, Any]], now: datetime) -> State | None:
    found, _ = asks(evs)
    twins = [
        d
        for d, ev in found.items()
        if key in (ev.get("key"), ask_key(str(ev.get("project", "")), str(ev.get("text", ""))))
    ]
    recs = all_recorded()
    states = [state_of(d, evs, recs) for d in twins]
    since = now - timedelta(days=ANSWER_DAYS)
    return next((s for s in states if s.state == "waiting"), None) or next(
        (s for s in sorted(states, key=lambda s: s.at, reverse=True) if s.state == "answered" and after(s.at, since)),
        None,
    )


def after(at: str, since: datetime) -> bool:
    try:
        return datetime.fromisoformat(at) >= since
    except (ValueError, TypeError):
        return False


def block(did: str, project: str, lane: str, letter: str, option: str) -> str:
    # why: work/index.html builds the same two lines in answerBlock; test_decisions holds the format
    where = " ".join(x for x in (project, lane) if x)
    return f"Owner decision {did} ({where}): {letter}. {option}\nmake answer ID={did} PICK={letter}"


def parse_block(text: str) -> tuple[str, str]:
    m = BLOCK_LINE.search(text)
    if not m:
        raise DecisionError("no `make answer ID=D....-.... PICK=<letter>` line in the block")
    return m.group(1), m.group(2).upper()


def asks(evs: Iterable[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    found: dict[str, dict[str, Any]] = {}
    answered: set[str] = set()
    for ev in evs:
        did = ev.get("id")
        if not isinstance(did, str):
            continue
        if ev["kind"] == "ask" and isinstance(ev.get("options"), list):
            found[did] = ev
        elif ev["kind"] == "answer":
            answered.add(did)
    return found, answered


def questions(evs: Iterable[dict[str, Any]], check: NameCheck | None = None) -> list[Waiting]:
    # why: the real text, for the session the owner talks to only; the portal reads waiting()
    import decisions_ask  # why: it imports this module, so it loads when the list is built

    evs = list(evs)
    found, answered = asks(evs)
    check = check or name_check()
    cards = decisions_ask.Cards.load()
    # why: two sessions can turn the same page item into an ask at once; an answer closes the asks of its key before it
    # why: a re-ask made days later is a new question
    when = answered_at(evs)
    closed = [(str(found[d].get("key")), when[d]) for d in answered if d in found and found[d].get("key")]
    keys: set[str] = set()
    out: list[Waiting] = []
    for did, ev in sorted(found.items(), key=lambda kv: str(kv[1]["at"])):
        key = str(ev.get("key") or "")
        shut = key and any(k == key and t >= str(ev["at"]) for k, t in closed)
        if did in answered or shut or (key and key in keys):
            continue
        keys.add(key)
        out.append(
            Waiting(
                id=did,
                at=str(ev["at"]),
                project=str(ev.get("project", "")),
                lane=str(ev.get("lane", "")),
                session=str(ev.get("session", "")),
                text=str(ev.get("text", "")),
                options=[str(o) for o in ev["options"]],
                flag=ask_problem(ev, check),
                card=cards.card(ev),
            )
        )
    return out


def public(item: Waiting) -> Waiting:
    if not item["flag"]:
        return item
    held = Waiting(**item)
    held["text"] = HELD_BACK.format(flag=item["flag"])
    held["options"] = [f"Option {LETTERS[i]}" for i in range(len(item["options"]))]
    return held


def waiting(evs: Iterable[dict[str, Any]], check: NameCheck | None = None) -> list[Waiting]:
    return [public(q) for q in questions(evs, check)]


class PageItem(NamedTuple):
    project: str
    text: str
    options: list[str]
    key: str


def page_item(slug: str, bullet: str) -> PageItem | None:
    text = " ".join(bullet.split())
    if not text or text.startswith("~~"):  # why: a struck item is done
        return None
    key = f"page:{slug}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"
    options = PAGE_DEFAULT
    m = PAGE_OPTIONS.search(text)
    if m:
        given = split_options(m.group("options"))
        if 2 <= len(given) <= len(LETTERS) and all(given) and all(len(o) <= MAX_OPTION for o in given):
            text, options = text[: m.start()].strip(), given
    if len(text) > MAX_QUESTION:
        text = text[: MAX_QUESTION - 1].rsplit(" ", 1)[0] + "…"
    return PageItem(slug, text, list(options), key)


def page_items(repo: Path) -> list[PageItem]:
    # why: imported here, so the portal build's older code trees, which lack tools/hartlib, still import this file
    import lanes  # why: importing lanes puts tools/hartlib/src on the path

    import hartlib.root

    hartlib.root.use("factory/status", root=hartlib.root.find_root(__file__))
    import summary  # why: summary.owner_questions reads the section the portal shows

    out = []
    for slug, text in lanes.active(repo).items():
        out += [item for q in summary.owner_questions(text) if (item := page_item(slug, q))]
    return out


def sync_pages(*, repo: Path | None = None, now: datetime | None = None, folder: Path | None = None) -> list[str]:
    repo = repo or repo_root(main=True)
    if repo is None:
        return []
    when = now or events.now()
    seen = {
        str(ev.get("key") or "") for ev in events.read((when - timedelta(days=LOOKBACK_DAYS)).date(), folder, ("ask",))
    }
    added = []
    for item in page_items(repo):
        if item.key in seen:
            continue
        seen.add(item.key)
        # why: two bullets that differ only in options or past the length cut share text, so the key goes in too
        did = decision_id(when.isoformat(), item.project, f"{item.key}\n{item.text}")
        events.append(
            "ask", item.text, at=when, folder=folder, id=did, project=item.project, options=item.options, key=item.key
        )
        added.append(did)
    return added


class Pick(NamedTuple):
    id: str
    letter: str
    note: str = ""


def answer(
    pick: Pick,
    *,
    folder: Path | None = None,
    path: Path | None = None,
    now: datetime | None = None,
) -> Answer:
    did, letter, note = pick
    letter = letter.strip().upper()
    if not ID.fullmatch(did):
        raise DecisionError(f"ID={did!r} is not a decision id (D<MMDD>-<4 hex>)")
    when = now or events.now()
    found, answered = asks(events.read((when - timedelta(days=LOOKBACK_DAYS)).date(), folder))
    ev = found.get(did)
    if ev is None:
        raise DecisionError(f"no decision {did} in the event log of the last {LOOKBACK_DAYS} days")
    if did in answered:
        raise DecisionError(
            f"{did} is already answered; a different pick is a new decision: make ask, worded as the new question"
        )
    if len(letter) != 1 or letter not in LETTERS[: len(ev["options"])]:
        raise DecisionError(f"PICK={letter!r}: {did} has options {LETTERS[: len(ev['options'])]}")
    record = Answer(
        at=when.isoformat(),
        id=did,
        project=str(ev.get("project", "")),
        lane=str(ev.get("lane", "")),
        session=str(ev.get("session", "")),
        branch=str(ev.get("branch", "")),
        question=str(ev.get("text", "")),
        pick=letter,
        option=str(ev["options"][LETTERS.index(letter)]),
        note=" ".join(note.split()),
    )
    path = path or answers_file()
    # why: the line goes in before the event, so a retry after a failed event write finds it and adds no second line
    prior = next((r for r in recorded(path) if r["id"] == did), None)
    if prior is None or (prior["pick"], prior["note"]) != (record["pick"], record["note"]):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(record, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)
    # why: the event log feeds the public portal, so the answer event names the decision only, never the pick or note
    events.append(
        "answer", f"{did} answered", at=when, folder=folder, id=did, project=record["project"], lane=record["lane"],
        session=record["session"], branch=record["branch"],
    )  # fmt: skip
    return record


def as_answer(rec: dict[str, Any]) -> Answer:
    def text(key: str) -> str:
        return str(rec.get(key) or "")

    return Answer(
        at=text("at"),
        id=text("id"),
        project=text("project"),
        lane=text("lane"),
        session=text("session"),
        branch=text("branch"),
        question=text("question"),
        pick=text("pick"),
        option=text("option"),
        note=text("note"),
    )


def recorded(path: Path | None = None, since: datetime | None = None) -> list[Answer]:
    latest: dict[str, tuple[datetime, Answer]] = {}
    try:
        with (path or answers_file()).open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                    if not isinstance(rec, dict) or not all(
                        isinstance(rec.get(k), str) for k in ("id", "at", "pick", "option")
                    ):
                        continue
                    at = datetime.fromisoformat(rec["at"])
                except ValueError:
                    continue
                if at.tzinfo is not None:
                    latest[rec["id"]] = (at, as_answer(rec))
    except OSError:
        return []
    out = [r for at, r in latest.values() if since is None or at >= since]
    return sorted(out, key=lambda r: r["at"])


def all_recorded(path: Path | None = None, since: datetime | None = None) -> list[Answer]:
    # why: the AskUserQuestion picks (decisions_pick.py) sit in their own file, off the public News feed
    extra = recorded(picks_file(), since) if path is None else []
    return sorted(recorded(path, since) + extra, key=lambda r: r["at"])


def tell_line(rec: Answer) -> str:
    who = rec["session"]
    if who:
        return f"Tell {who}: SendMessage to {who} with the block above; its next orient --short also lists the answer."
    return "No session was named when it was asked; the asking session's next orient --short lists the answer."


def answer_lines(path: Path | None = None, now: datetime | None = None, branch: str = "") -> list[str]:
    when = now or events.now()
    recs = all_recorded(path, when - timedelta(days=ANSWER_DAYS))
    if not recs:
        return []
    out = [f"Owner answers, last {ANSWER_DAYS} days ({len(recs)}; make answer lists them):"]
    for r in recs:
        asker = ", ".join(x for x in (r["session"], r["branch"]) if x) or "no session named"
        mine = " (this branch)" if branch and r["branch"] == branch else ""
        out.append(f"  {r['id']} {r['project']} {r['lane']}".rstrip() + f": {r['pick']}. {r['option']}")
        out.append(f"    asked by {asker}{mine}" + (f"; note: {r['note']}" if r["note"] else ""))
        if r["question"]:
            out.append(f"    question: {r['question']}")
    return out


def question_lines(items: list[Waiting], head: str) -> list[str]:
    if not items:
        return []
    out = [head.format(n=len(items))]
    for q in items:
        where = " ".join(x for x in (q["project"], q["lane"]) if x) or "no project"
        flag = f" [flagged, held back from the portal: {q['flag']}]" if q["flag"] else ""
        out.append(f"  {q['id']} ({where}): {q['text']}{flag}")
        out.append("    " + " | ".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(q["options"])))
    return out


def recent_questions(now: datetime, folder: Path | None = None) -> list[Waiting]:
    return questions(events.read((now - timedelta(days=LOOKBACK_DAYS)).date(), folder))


def orient_lines(
    path: Path | None = None, now: datetime | None = None, branch: str = "", short: bool = False
) -> list[str]:
    when = now or events.now()
    n = len(all_recorded(path, when - timedelta(days=ANSWER_DAYS)))
    tail = [f"Owner answers: {n} in {ANSWER_DAYS} days; make answer lists them"] if short and n else []
    owner = ticket_lines(when) + comment_lines(when)
    if short and owner:
        # why: the full text goes to the desk's long orient; every short one repeating it would re-read it all session
        owner = [
            f"Owner tickets and comments: {len(ticket_ids(when))} ticket(s), {len(comment_ids(when))} comment(s) "
            f"in {ANSWER_DAYS} days; make orient lists them"
        ]
    import decisions_ask  # why: it imports this module, so it loads when the lines are built

    items = recent_questions(when)
    waiting = question_lines(items, ORIENT_HEAD)
    if short and items:
        waiting = [f"Owner questions waiting: {len(items)}; make decisions-waiting lists them"]
    return waiting + decisions_ask.info_lines(items) + owner + (tail if short else answer_lines(path, when, branch))


def find_lines(word: str, rulings: Path | None = None) -> list[str]:
    # why: one search over every decision, with no date limit: both decision files and the standing rulings
    import tomllib  # why: only this command needs it, and the hooks load this module

    rows = [
        (r["id"], r["at"][:10], r["project"], f"{r['option']} (asked: {r['question']}) {r['note']}".rstrip())
        for r in all_recorded()
    ]
    with (rulings or Path(__file__).resolve().parents[2] / "wiki/rulings.toml").open("rb") as fh:
        rows += [(r["id"], str(r["date"]), "ruling", r["text"]) for r in tomllib.load(fh).get("ruling", [])]
    want = word.casefold()
    return [
        f"{i} {at} {project}: {text}" for i, at, project, text in rows if want in f"{i} {project} {text}".casefold()
    ]


def run_find(args: argparse.Namespace) -> None:
    word = args.word.strip()
    if not word:
        raise DecisionError("FIND= is missing")
    print("\n".join(find_lines(word)) or f"no decision names {word!r}")


def shown_file(session: str) -> Path:
    name = re.sub(r"[^\w.-]", "_", session)[:120].lstrip(".") or "unknown"
    return answers_file().parent / "shown" / name


def nudge(
    session: str, *, now: datetime | None = None, folder: Path | None = None, repo: Path | None = None
) -> list[str]:
    when = now or events.now()
    sync_pages(repo=repo, now=when, folder=folder)
    evs = list(events.read((when - timedelta(days=LOOKBACK_DAYS)).date(), folder))
    items = questions(evs)
    place = shown_file(session)
    try:
        seen = set(place.read_text(encoding="utf-8").split())
    except OSError:
        seen = set()
    new = [q for q in items if q["id"] not in seen]
    # why: a question this session was shown and another session or the portal answered; told once, as closed:<id>
    recs = all_recorded()
    told = [d for d in sorted(seen) if ID.fullmatch(d) and f"closed:{d}" not in seen]
    shut = [s for s in (state_of(d, evs, recs) for d in told) if s.state == "answered"]
    if new or shut:
        place.parent.mkdir(parents=True, exist_ok=True)
        mark = {q["id"] for q in new} | {f"closed:{s.id}" for s in shut}
        place.write_text("".join(f"{d}\n" for d in sorted(seen | mark)), encoding="utf-8")
        cutoff = (when - timedelta(days=LOOKBACK_DAYS)).timestamp()
        for old in place.parent.iterdir():  # why: one small file per session; the ones past the answer window go
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink(missing_ok=True)
            except OSError:  # why: another session's hook may remove the file first; the ids above still print
                continue
    closed = [CLOSED_HEAD, *(f"  closed elsewhere: {s.id} = {s.pick}" for s in shut)] if shut else []
    return closed


def hook(raw: str) -> int:
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        payload = {}
    session = str(payload.get("session_id") or "") if isinstance(payload, dict) else ""
    lines = nudge(session)
    print("\n".join(lines), end="\n" if lines else "")
    return 0


def current_branch() -> str:
    try:
        return subprocess.run(
            ["git", "branch", "--show-current"], capture_output=True, text=True, timeout=10, check=False
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def run_status(args: argparse.Namespace) -> None:
    did = args.id.strip()
    if not ID.fullmatch(did):
        raise DecisionError(f"ID={args.id!r} is not a decision id (D<MMDD>-<4 hex>)")
    when = events.now()
    st = state_of(did, list(events.read((when - timedelta(days=LOOKBACK_DAYS)).date())))
    # why: a decision made in chat (decisions_pick.decided) has no event, only its line in the picks file
    chat = next((r for r in recorded(picks_file()) if r["id"] == did), None) if st.state == "none" else None
    if chat:
        print("recorded in chat: " + "; ".join(x for x in (chat["option"], chat["note"]) if x))
        return
    print(" ".join(x for x in (st.state, st.pick) if x))


RUNNERS: dict[str, Callable[[argparse.Namespace], None]] = {
    "status": run_status,
    "find": run_find,
}


def main(argv: list[str] | None = None) -> int:
    # why: make ask runs decisions_ask.py, which holds the card fields (WHY, CONTEXT, LINKS, MOCKUP ...)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("answer", help="record the owner's pick from an answer block; no ID or block: list the answers")
    r.add_argument("--id", default="")
    r.add_argument("--pick", default="")
    r.add_argument("--note", default="", help="the owner's own words, if any; kept in the local file only")
    r.add_argument("--block", default="", help="the pasted answer block, instead of --id and --pick")
    sub.add_parser("pull", help="fetch the GM page answers from the signed feed and record each, as answer does")
    sub.add_parser("waiting", help="turn the pages' waiting items into asks, then list the decisions with no answer")
    sub.add_parser("answers", help="list the answers of the last days, as orient --short does")
    f = sub.add_parser("find", help="search every recorded decision and the standing rulings")
    f.add_argument("--word", default="")
    s = sub.add_parser("status", help="one line for a decision: waiting, answered <pick>, recorded in chat or none")
    s.add_argument("--id", default="")
    args = ap.parse_args(argv)
    try:
        if args.cmd in RUNNERS:
            RUNNERS[args.cmd](args)
        elif args.cmd == "answer" and not (args.block or args.id.strip()):
            # why: make answer passes ID, PICK and NOTE as given; with no ID a pick or note would otherwise be lost
            if args.pick.strip() or args.note.strip():
                raise DecisionError("ID= is missing; nothing recorded")
            print("\n".join(answer_lines(branch=current_branch())) or f"no answers in the last {ANSWER_DAYS} days")
        elif args.cmd == "answer":
            did, pick = parse_block(args.block) if args.block else (args.id.strip(), args.pick)
            rec = answer(Pick(did, pick, args.note))
            print(f"Recorded in {answers_file()}:")
            print(block(rec["id"], rec["project"], rec["lane"], rec["pick"], rec["option"]))
            print(tell_line(rec))
        elif args.cmd == "pull":
            import decisions_feed  # why: the feed module imports this one, so it loads here, when the command runs

            done = decisions_feed.pull()
            print(
                "\n".join(block(r["id"], r["project"], r["lane"], r["pick"], r["option"]) for r in done)
                or "nothing new"
            )
        elif args.cmd == "waiting":
            when = events.now()
            sync_pages(now=when)
            print("\n".join(question_lines(recent_questions(when), ORIENT_HEAD)) or "no questions waiting")
        else:
            print("\n".join(answer_lines(branch=current_branch())) or f"no answers in the last {ANSWER_DAYS} days")
    except DecisionError as err:
        print(f"decisions: {err}", file=sys.stderr)
        return 2
    except OSError as err:
        print(f"decisions: not written: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
