#!/usr/bin/env hart-python
"""Owner picks in the AskUserQuestion dialog get a D-id, as make ask (decision 4 of wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import decisions
import events
import git_cmd
import session_registry
from decisions_side import append_once, picks_file

TOOL = "AskUserQuestion"
OTHER = "Other (the owner's own words, in the note)"
RECOMMENDED = re.compile(r"\s*\(recommended\)\s*$", re.I)
LEAD_ID = re.compile(r"\A\s*(D\d{4}-[0-9a-f]{4})\b")
# why: the event log feeds the public portal and a dialog question was written for the owner alone (R4)
HELD_TEXT = "An owner pick made in the AskUserQuestion dialog; make answer shows it on the machine that recorded it."
MAX_OPTIONS = len(decisions.LETTERS) - 1  # why: one letter stays free for OTHER


class Picked(NamedTuple):
    question: str
    options: list[str]
    answer: str
    notes: str


class Result(NamedTuple):
    id: str
    how: str  # why: new decision, answer to the waiting decision, or already answered
    pick: str = ""
    option: str = ""
    left: str = ""  # why: a waiting decision this pick named but could not answer


class Context(NamedTuple):
    when: datetime
    session: str
    branch: str
    folder: Path | None = None
    path: Path | None = None


def clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def bare(label: str) -> str:
    return RECOMMENDED.sub("", clean(label)).casefold()


def note_of(annotations: Any, question: str) -> str:
    got = annotations.get(question) if isinstance(annotations, dict) else None
    if isinstance(got, dict):
        got = got.get("notes")
    return clean(got) if isinstance(got, str) else ""


def picks(payload: Any) -> list[Picked]:
    if not isinstance(payload, dict) or payload.get("tool_name") != TOOL:
        return []
    given, result = payload.get("tool_input"), payload.get("tool_response")
    if not isinstance(result, dict) or not isinstance(result.get("answers"), dict):
        return []
    asked = result.get("questions") or (given.get("questions") if isinstance(given, dict) else None)
    out: list[Picked] = []
    for q in asked if isinstance(asked, list) else []:
        if not isinstance(q, dict) or not isinstance(q.get("question"), str):
            continue
        raw = result["answers"].get(q["question"])
        if not isinstance(raw, str) or not raw.strip():
            continue
        opts = [o.get("label") for o in q.get("options") or [] if isinstance(o, dict)]
        options = [clean(o) for o in opts if isinstance(o, str) and o.strip()][:MAX_OPTIONS]
        out.append(
            Picked(clean(q["question"]), options, raw.strip(), note_of(result.get("annotations"), q["question"]))
        )
    return out


def letters_for(answer: str, options: list[str]) -> list[int]:
    # why: [] means the owner typed their own words in the dialog's Other field
    labels = [bare(o) for o in options]
    parts = answer.split(",")
    found: list[int] = []
    i = 0
    while i < len(parts):
        # why: a multi-select answer joins the labels with ", " and a label may hold a comma: longest label first
        j = next((j for j in range(len(parts), i, -1) if bare(",".join(parts[i:j])) in labels), 0)
        if not j:
            return []
        found.append(labels.index(bare(",".join(parts[i:j]))))
        i = j
    return found


def open_asks(evs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    found, _ = decisions.asks(evs)
    recs = decisions.all_recorded()
    # why: state_of also closes an ask whose twin (same key) was answered, as questions() does
    return {d: ev for d, ev in found.items() if decisions.state_of(d, evs, recs).state == "waiting"}


def waiting_ask(item: Picked, waiting: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    named = LEAD_ID.match(item.question)
    if named:
        return waiting.get(named.group(1))
    key = decisions.ask_key(events.UNOWNED, item.question)
    # why: make ask keys a question by its project, which the dialog does not carry, so the wording is compared
    same = [ev for ev in waiting.values() if decisions.ask_key(events.UNOWNED, str(ev.get("text", ""))) == key]
    return same[-1] if same else None


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", bare(text)) if len(w) > 2}


def by_position(asked: list[str], offered: list[str]) -> bool:
    # why: a reordered or swapped list would give the wrong letter, so each label must share a word with its option
    return len(asked) == len(offered) and all(words(a) & words(o) for a, o in zip(asked, offered, strict=True))


def on_ask(ev: dict[str, Any], item: Picked, when: datetime, folder: Path | None) -> Result | None:
    asked = [str(o) for o in ev["options"]]
    hit = letters_for(item.answer, asked)
    if not hit and by_position(asked, item.options):
        # why: a session offers the options in the ask's order, often with shorter labels
        hit = letters_for(item.answer, item.options)
    if len(hit) != 1:
        return None
    letter = decisions.LETTERS[hit[0]]
    try:
        rec = decisions.answer(decisions.Pick(str(ev["id"]), letter, item.notes), folder=folder, now=when)
    except decisions.DecisionError:
        return None
    return Result(rec["id"], "answer to the waiting decision", letter, rec["option"])


def new_decision(item: Picked, ctx: Context) -> Result:
    hit = letters_for(item.answer, item.options)
    options = [*item.options, OTHER]
    if hit:
        pick = ",".join(decisions.LETTERS[i] for i in hit)
        option = ", ".join(item.options[i] for i in hit)
        note = item.notes
    else:
        pick, option = decisions.LETTERS[len(item.options)], OTHER
        note = "; ".join(x for x in (clean(item.answer), item.notes) if x)
    did = decisions.decision_id(ctx.when.isoformat(), events.UNOWNED, item.question)
    record = decisions.Answer(
        at=ctx.when.isoformat(), id=did, project=events.UNOWNED, lane="", session=ctx.session, branch=ctx.branch,
        question=item.question, pick=pick, option=option, note=note,
    )  # fmt: skip
    # why: its own file, not the answers file: news.py publishes every answers-file line to the public News feed
    append_once(ctx.path or picks_file(), dict(record), lambda old: old.get("id") == did)
    events.append(
        "ask", HELD_TEXT, at=ctx.when, folder=ctx.folder, id=did, project=events.UNOWNED, session=ctx.session,
        branch=ctx.branch, options=[f"Option {decisions.LETTERS[i]}" for i in range(len(options))], via=TOOL,
    )  # fmt: skip
    events.append(
        "answer", f"{did} answered", at=ctx.when, folder=ctx.folder, id=did, project=events.UNOWNED,
        session=ctx.session, branch=ctx.branch, via=TOOL,
    )  # fmt: skip
    return Result(did, "new decision", pick, option)


def decided(project: str, question: str, decision: str, ctx: Context) -> decisions.Answer:
    """A decision made in chat: one line in the picks file. No event, so nothing of it reaches the portal or News."""
    did = decisions.decision_id(ctx.when.isoformat(), project, question)
    rec = decisions.Answer(
        at=ctx.when.isoformat(), id=did, project=project, lane="", session=ctx.session, branch=ctx.branch,
        question=question, pick="A", option=decision, note="",
    )  # fmt: skip
    append_once(ctx.path or picks_file(), dict(rec), lambda old: old.get("id") == did)
    return rec


def record(items: list[Picked], ctx: Context) -> list[Result]:
    evs = list(events.read((ctx.when - timedelta(days=decisions.LOOKBACK_DAYS)).date(), ctx.folder))
    waiting = open_asks(evs)
    known, _ = decisions.asks(evs)
    out: list[Result] = []
    for item in items:
        named = LEAD_ID.match(item.question)
        if named and named.group(1) in known and named.group(1) not in waiting:
            st = decisions.state_of(named.group(1), evs)
            out.append(Result(st.id, "already answered", st.pick))
            continue
        ev = waiting_ask(item, waiting)
        done = on_ask(ev, item, ctx.when, ctx.folder) if ev else None
        # why: words that name no option of a waiting ask leave it open; the session records it with make answer
        left = str(ev["id"]) if ev and done is None else ""
        out.append(done or new_decision(item, ctx)._replace(left=left))
    return out


def lines(results: list[Result]) -> list[str]:
    out = []
    for r in results:
        if r.how == "already answered":
            out.append(f"{r.id} was already answered ({r.pick}); this pick was not recorded")
            continue
        out.append(f"Owner pick recorded as {r.id} ({r.how}): {r.pick}. {r.option}; cite {r.id} in hand-offs and PRs")
        if r.left:
            out.append(f'  {r.left} stays waiting: make answer ID={r.left} PICK=<letter> NOTE="<the owner\'s words>"')
    return out


def session_name(payload: dict[str, Any]) -> str:
    try:
        return session_registry.own_name()
    except session_registry.RegistryError:
        sid = clean(payload.get("session_id"))
        return f"session {sid[:8]}" if sid else ""


def branch_of(payload: dict[str, Any]) -> str:
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not Path(cwd).is_dir():
        return ""
    try:
        return git_cmd.git("branch", "--show-current", cwd=cwd, timeout=10, check=False) or ""
    except git_cmd.GitCommandError:
        return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="record a decision the owner made in chat, on this machine only")
    for flag in ("--project", "--question", "--decision"):
        ap.add_argument(flag, default="")
    args = ap.parse_args(argv)
    question, decision = clean(args.question), clean(args.decision)
    if not question or not decision:
        print("decisions: Q= and D= are both needed; nothing recorded", file=sys.stderr)
        return 2
    ctx = Context(events.now(), session_name({}), branch_of({"cwd": str(Path.cwd())}))
    try:
        rec = decided(clean(args.project) or events.UNOWNED, question, decision, ctx)
    except OSError as err:
        print(f"decisions: not written: {err}", file=sys.stderr)
        return 1
    print(f"Recorded {rec['id']} ({rec['project']}): {rec['option']}")
    return 0


def hook(raw: str) -> int:
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        print("owner_picks: the hook payload is not JSON; no pick recorded", file=sys.stderr)
        return 0
    items = picks(payload)
    if not items:
        return 0
    ctx = Context(events.now(), session_name(payload), branch_of(payload))
    text = "\n".join(lines(record(items, ctx)))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
