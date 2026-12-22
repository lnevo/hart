#!/usr/bin/env hart-python
"""Owner picks in the AskUserQuestion dialog get a D-id, as make ask (decision 4 of wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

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
from decisions_side import answers_file, append_once

TOOL = "AskUserQuestion"
OTHER = "Other (the owner's own words, in the note)"
RECOMMENDED = re.compile(r"\s*\(recommended\)\s*$", re.I)
LEAD_ID = re.compile(r"\A\s*(D\d{4}-[0-9a-f]{4})\b")
HELD_TEXT = "An owner pick held back from the public log ({flag}); make answer shows it on this machine."
MAX_OPTIONS = len(decisions.LETTERS) - 1  # why: one letter stays free for OTHER


class Picked(NamedTuple):
    question: str
    options: list[str]
    answer: str
    notes: str


class Result(NamedTuple):
    id: str
    pick: str
    option: str
    question: str
    new: bool
    left: str = ""  # why: a waiting decision this pick named but could not answer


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
    whole = bare(answer)
    if whole in labels:
        return [labels.index(whole)]
    parts = [bare(p) for p in answer.split(",")]
    # why: a multi-select answer joins the labels with ", "; a label holding a comma matched whole above
    found = [labels.index(p) for p in parts if p in labels]
    return found if parts and len(found) == len(parts) else []


def waiting_ask(item: Picked, evs: list[dict[str, Any]]) -> dict[str, Any] | None:
    found, answered = decisions.asks(evs)
    open_asks = {d: ev for d, ev in found.items() if d not in answered}
    named = LEAD_ID.match(item.question)
    if named and named.group(1) in open_asks:
        return open_asks[named.group(1)]
    text = LEAD_ID.sub("", item.question).lstrip(" :-")
    key = decisions.ask_key(events.UNOWNED, text)
    # why: make ask keys a question by its project, which the dialog does not carry, so the wording is compared
    same = [ev for ev in open_asks.values() if decisions.ask_key(events.UNOWNED, str(ev.get("text", ""))) == key]
    return same[-1] if same else None


def on_ask(ev: dict[str, Any], item: Picked, when: datetime, folder: Path | None) -> Result | None:
    asked = [str(o) for o in ev["options"]]
    hit = letters_for(item.answer, asked)
    if not hit and len(asked) == len(item.options):
        # why: ASK_HEAD tells the session to offer the options in the ask's order, often with shorter labels
        hit = letters_for(item.answer, item.options)
    if len(hit) != 1:
        return None
    letter = decisions.LETTERS[hit[0]]
    try:
        rec = decisions.answer(decisions.Pick(str(ev["id"]), letter, item.notes), folder=folder, now=when)
    except decisions.DecisionError:
        return None
    return Result(rec["id"], letter, rec["option"], rec["question"], False)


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
    shown = [item.question, *options]
    flag = next((p for p in (decisions.public_problem(t, ctx.check) for t in shown) if p), "")
    text = HELD_TEXT.format(flag=flag) if flag else item.question[: decisions.MAX_QUESTION]
    public = [f"Option {decisions.LETTERS[i]}" for i in range(len(options))] if flag else options
    did = decisions.decision_id(ctx.when.isoformat(), events.UNOWNED, item.question)
    record = decisions.Answer(
        at=ctx.when.isoformat(), id=did, project=events.UNOWNED, lane="", session=ctx.session, branch=ctx.branch,
        question=item.question, pick=pick, option=option, note=note,
    )  # fmt: skip
    # why: the local line goes first, as decisions.answer does, so the public log never names a pick it lacks
    append_once(ctx.path or answers_file(), dict(record), lambda old: old.get("id") == did)
    events.append(
        "ask", text, at=ctx.when, folder=ctx.folder, id=did, project=events.UNOWNED, session=ctx.session,
        branch=ctx.branch, options=[o[: decisions.MAX_OPTION] for o in public], via=TOOL, flag=flag or None,
    )  # fmt: skip
    events.append(
        "answer", f"{did} answered", at=ctx.when, folder=ctx.folder, id=did, project=events.UNOWNED,
        session=ctx.session, branch=ctx.branch, via=TOOL,
    )  # fmt: skip
    return Result(did, pick, option, item.question, True)


class Context(NamedTuple):
    when: datetime
    session: str
    branch: str
    check: decisions.NameCheck | None
    folder: Path | None = None
    path: Path | None = None


def record(items: list[Picked], ctx: Context) -> list[Result]:
    evs = list(events.read((ctx.when - timedelta(days=decisions.LOOKBACK_DAYS)).date(), ctx.folder))
    out: list[Result] = []
    for item in items:
        ev = waiting_ask(item, evs)
        done = on_ask(ev, item, ctx.when, ctx.folder) if ev else None
        # why: words that name no option of a waiting ask leave it open; the session records it with make answer
        left = str(ev["id"]) if ev and done is None else ""
        out.append(done or new_decision(item, ctx)._replace(left=left))
    return out


def lines(results: list[Result]) -> list[str]:
    out = []
    for r in results:
        how = "new decision" if r.new else "answer to the waiting decision"
        out.append(f"Owner pick recorded as {r.id} ({how}): {r.pick}. {r.option}; cite {r.id} in hand-offs and PRs")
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


def hook(raw: str) -> int:
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        print("owner_picks: the hook payload is not JSON; no pick recorded", file=sys.stderr)
        return 0
    items = picks(payload)
    if not items:
        return 0
    ctx = Context(events.now(), session_name(payload), branch_of(payload), decisions.name_check())
    text = "\n".join(lines(record(items, ctx)))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    return 0
