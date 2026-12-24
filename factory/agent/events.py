#!/usr/bin/env hart-python
"""The HART event log (ADR-040 amendment of 2026-11-30): one JSON line per thing that happened, read by the status portal.

Every tool that starts, ends or changes work appends here through `append` (Python) or this script (shell);
nobody types a time. One file per local day: ~/.cache/hart/events/YYYY-MM-DD.jsonl ($HART_EVENTS_DIR overrides).

A line is {"at": ISO time with offset, "kind": KIND, "text": one line, ...fields}. Kinds and their usual fields:
  project   project, status (running | done), text          a project starts or ends
  lane      project, lane, status, text [pr, branch, what]  a lane starts, changes state or ends
  worktree  branch, topic [project, lane, what] | branch, status  make wt made a worktree (maps the branch to its lane); the sweep removed it (status done)
  merge     pr, commit, text                                a PR merged through make land
  land      pr, exit, text                                  a land job ended without a merge
  deploy    host, exit, text [commit, counts]               a deploy to the Pi, Windows or the website ended
  remote    branch, exit, text                              a make remote run ended; kind ready: a make ready run, + step, check
  note      text [project, lane, eta, blocker, what, prio]        make note: an ETA, a blocker, an owner ruling
  sample    mac_load1, mac_cpus, win_load1, ...             host load, written by the status build

Shell: python3 factory/agent/events.py KIND "TEXT" [key=value ...]   (pr and exit must be integers; the rest stays text)"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from collections.abc import Iterator

KINDS = (
    "project",
    "lane",
    "worktree",
    "merge",
    "land",
    "deploy",
    "remote",
    "ready",
    "note",
    "sample",
    "ask",
    "answer",
    "notice",
    "coordinator",
    "friction",
    "context",  # why: session, context [lineage, projects]: every session's context %, posted by its statusline
)
# why: CM-1 of clean-merges; its own folder, so events.read and merge_flow's clean-merge count never see it
FRICTION_DIR = "friction"
FRICTION_KINDS = ("conflict", "check_failed", "main_red", "merged_tree", "resync")


def events_dir() -> Path:
    return Path(os.environ.get("HART_EVENTS_DIR") or Path.home() / ".cache" / "hart" / "events")


def now() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


def project_slug(value: Any) -> Any:
    if not isinstance(value, str) or not value.strip():
        return value
    name = value.strip().rsplit("/", 1)[-1]
    return name[:-3] if name.endswith(".md") else name


# why: lane S6 of code-sweep: a shell word-split gave lane="S1b 2" and the portal drew it as a lane
LANE_ID = re.compile(r"\A[A-Za-z0-9][\w.-]*\Z", re.ASCII)
LANE_KINDS = ("lane", "worktree", "note")  # why: the kinds that make a lane row on the portal and in make orient
# why: one-off agent work has no wiki/projects page; make note and "Lane U-<pr> of unowned" name this project
UNOWNED = "unowned"


def eta_lane(ev: dict[str, Any]) -> tuple[str, str]:
    slug, lane = str(ev.get("project") or ""), str(ev.get("lane") or "")
    if not slug and ev.get("kind") == "merge" and isinstance(ev.get("pr"), int):
        # why: make land logs a PR with no Lane line with no lane; its review notes call it U-<pr> of unowned
        return UNOWNED, f"U-{ev['pr']}"
    return slug, lane


def plain_lane(value: Any) -> bool:
    return isinstance(value, str) and bool(LANE_ID.match(value))


def lane_worktree(cwd: Path | None = None) -> str:
    # why: the coordinator works in the main checkout ('' here); a lane agent in .claude/worktrees/<folder>
    parts = (cwd or Path.cwd()).parts
    return next((parts[i + 2] for i in range(len(parts) - 2) if parts[i : i + 2] == (".claude", "worktrees")), "")


def note_starts_lane(ev: dict[str, Any]) -> bool:
    # why: a lane agent's note from its worktree starts a lane; a planning ETA (make note) names no worktree
    return bool(ev.get("eta") and ev.get("worktree")) and not ev.get("blocker") and not ev.get("source")


def append(
    kind: str, text: str = "", *, at: datetime | None = None, folder: Path | None = None, **fields: Any
) -> dict[str, Any]:
    """Append one event and return it. One write call per line, so lines from several processes never interleave.
    HART_EVENTS_DIR=off writes nothing: tests of the tools that log set it."""
    if kind not in KINDS:
        raise ValueError(f"unknown event kind {kind!r}; one of {', '.join(KINDS)}")
    lane = fields.get("lane")
    if kind in LANE_KINDS and lane not in (None, "") and not plain_lane(lane):
        raise ValueError(f"lane must be a plain id such as P-L16 or S1b, not {lane!r}")
    for key in NUMBERS:
        if fields.get(key) is not None and type(fields[key]) is not int:
            raise ValueError(f"{key} must be an integer, not {fields[key]!r}")
    if "project" in fields:
        fields["project"] = project_slug(fields["project"])
    when = at or now()
    event = {
        "at": when.isoformat(),
        "kind": kind,
        **({"text": text} if text else {}),
        **{k: v for k, v in fields.items() if v is not None and v != ""},
    }
    if folder is None and os.environ.get("HART_EVENTS_DIR") == "off":
        return event
    folder = folder or events_dir()
    # why: the deploy row has one writer, tools/hosts/deploy/deploy_row.py, so the deploy scripts need no agent file
    writer = deploy_row().write_line if kind == "deploy" else write_line
    writer(event, when, folder)
    return event


def deploy_row() -> Any:
    spec = importlib.util.spec_from_file_location(
        "deploy_row", Path(__file__).resolve().parents[2] / "tools/hosts/deploy/deploy_row.py"
    )
    if spec is None or spec.loader is None:
        raise OSError("tools/hosts/deploy/deploy_row.py is missing")
    sys.path.insert(0, str(Path(spec.origin or "").parent))  # why: deploy_row imports deploy_lock beside it
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_line(event: dict[str, Any], when: datetime, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
    fd = os.open(folder / f"{when.date().isoformat()}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def friction_dir(folder: Path | None = None) -> Path:
    return (folder or events_dir()) / FRICTION_DIR


def friction(
    sub: str, text: str = "", *, pr: int | None = None, folder: Path | None = None, once: bool = False, **fields: Any
) -> dict[str, Any] | None:
    # why: a record, never a reason for the calling tool to fail; None when not written
    if sub not in FRICTION_KINDS:
        raise ValueError(f"unknown friction kind {sub!r}; one of {', '.join(FRICTION_KINDS)}")
    if folder is None and os.environ.get("HART_EVENTS_DIR") == "off":
        return None
    where = friction_dir(folder)
    try:
        if (
            once
            and pr is not None
            and any(e.get("sub") == sub and e.get("pr") == pr for e in read(date.min, where, ("friction",)))
        ):
            return None
        return append("friction", text, folder=where, sub=sub, pr=pr, **fields)
    except (OSError, ValueError) as e:
        print(f"events: friction not written: {e}", file=sys.stderr)
        return None


def read(since: date, folder: Path | None = None, kinds: tuple[str, ...] = ()) -> Iterator[dict[str, Any]]:
    """Every event from `since` (a day) on, in file order; with `kinds`, only those kinds. A line that is not a JSON
    object is skipped."""
    folder = folder or events_dir()
    if not folder.is_dir():
        return
    for f in sorted(folder.glob("*.jsonl")):
        if f.stem < since.isoformat():
            continue
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                if kinds and not any(f'"{k}"' in line for k in kinds):
                    continue  # why: a scan of the whole log parses only the lines that can match
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict) and "at" in ev and "kind" in ev and (not kinds or ev["kind"] in kinds):
                    if "project" in ev:
                        ev["project"] = project_slug(ev["project"])
                    yield ev


NUMBERS = ("pr", "exit")  # the only CLI fields stored as numbers: a lane id, sha or ETA of digits stays a string


def parse_value(key: str, raw: str) -> Any:
    """pr and exit as integers (ValueError for anything else), the rest as the text given."""
    if key in NUMBERS:
        if not raw.strip().lstrip("-").isdigit():
            raise ValueError(f"{key} must be an integer, not {raw!r}")
        return int(raw)
    return raw


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Append one event to the HART event log (ADR-040 amendment of 2026-11-30)."
    )
    ap.add_argument("kind", choices=KINDS)
    ap.add_argument("text")
    ap.add_argument("fields", nargs="*", metavar="key=value")
    args = ap.parse_args(argv)
    fields: dict[str, Any] = {}
    for kv in args.fields:
        key, sep, raw = kv.partition("=")
        if not sep or not key:
            ap.error(f"not key=value: {kv!r}")
        try:
            fields[key] = parse_value(key, raw)
        except ValueError as e:
            ap.error(str(e))
    try:
        append(args.kind, args.text, **fields)
    except ValueError as e:
        ap.error(str(e))
    except OSError as e:  # the log is a record, never a reason for the calling tool to fail
        print(f"events: not written: {e}", file=sys.stderr)
    if args.kind == "deploy":  # why: the deploy scripts' end; its step-timings row (flow_rows.py) is Mac-side only
        import flow_rows

        flow_rows.deploy_end(fields)
    return 0


if __name__ == "__main__":
    sys.exit(main())
