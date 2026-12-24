"""Step-timings rows for a change's review and deploy stretches: wiki/pipelines/factory-status.md."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
import timing_rows  # noqa: E402

REVIEW = "review"
DEPLOY = "deploy"
# why: the lane workflow's reviewer runs make note TEXT="review started" first and TEXT="review done, ..." last
# why: (.claude/workflows/lane.js, reviewPrompt); lanes.py note passes every note here
REVIEW_STARTED = "review started"
REVIEW_DONE = "review done"
# why: the words after "review done, " in lane.js's three end notes, kept as the end row's next= word
REVIEW_NEXT = (("fix round", "fix"), ("apply round", "apply"), ("waits on check", "check"))
HOST_STEP = {"website": "site", "pi": "pi", "win": "win", "pi+win": "pi-win"}


def off() -> bool:
    # why: these rows ride on events; a unit run (factory/ci/unit_env.py) turns events off, and these rows with them
    return os.environ.get("HART_EVENTS_DIR") == "off"


@contextmanager
def timed(runner: str, step: str, detail: str) -> Iterator[None]:
    if off():
        yield
        return
    timing_rows.note(step, detail=detail, runner=runner)
    with timing_rows.timed(runner, step):
        yield


def took_since(start: list[str]) -> tuple[float, str]:
    # why: (seconds from the start row, its time); (0, "none") when there is no start row, so the end row says so
    secs = timing_rows.seconds_since(start[0]) if start else None
    return (secs, start[0]) if secs is not None else (0.0, "none")


def review_mark(text: str, project: str, lane: str, log: Path | None = None) -> None:
    # why: no row for a note that is not a review mark, or one with no lane to pair its start and end by
    said = text.strip().lower()
    if off() or not lane or not said.startswith((REVIEW_STARTED, REVIEW_DONE)):
        return
    who = {"project": project or "none", "lane": lane}
    words = " ".join(f"{k}={v}" for k, v in who.items())
    if said.startswith(REVIEW_STARTED):
        timing_rows.note("start", detail=words, runner=REVIEW)
        timing_rows.record(REVIEW, "start", 0, "ok", log)
        return
    secs, began = took_since(timing_rows.last_row(REVIEW, "start", log, **who))
    nxt = next((word for phrase, word in REVIEW_NEXT if phrase in said), "other")
    timing_rows.note("end", detail=f"{words} next={nxt} start={began}", runner=REVIEW)
    timing_rows.record(REVIEW, "end", secs, "ok", log)


def deploy_start(what: str, pid: int, log: Path | None = None) -> None:
    if off():
        return
    kind = "site" if what.startswith("site") else "layout" if what.startswith("layout") else "redeploy"
    timing_rows.note("start", detail=f"what={kind} pid={pid}", runner=DEPLOY)
    timing_rows.record(DEPLOY, "start", 0, "ok", log)


def deploy_end(fields: Mapping[str, Any], log: Path | None = None) -> None:
    # why: deploys take one lock in turn (holds.py), so the newest deploy row, when it is a start, is this deploy's
    if off():
        return
    newest = timing_rows.last_row(DEPLOY, log=log)
    start = newest if newest and newest[2] == "start" else []
    secs, began = took_since(start)
    host, code = str(fields.get("host") or ""), fields.get("exit")
    what = timing_rows.detail_words(start).get("what", "none")
    words = f"host={host or 'none'} exit={code} commit={str(fields.get('commit') or '')[:12] or 'none'}"
    step = HOST_STEP.get(host, timing_rows.slug(host))
    timing_rows.note(step, detail=f"{words} what={what} start={began}", runner=DEPLOY)
    timing_rows.record(DEPLOY, step, secs, "ok" if code == 0 else "failed", log)
