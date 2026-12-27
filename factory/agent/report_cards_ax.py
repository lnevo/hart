"""The Agent experience card, from this Mac's own logs of the last 7 days: wiki/report-cards.md"""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import hartlib.root

hartlib.root.use("factory/agent", "factory/repo")

import events  # noqa: E402
import job_record  # noqa: E402
import session_registry  # noqa: E402
from report_cards_code import MeasureError, Measures, Tree, gather  # noqa: E402
from report_cards_project import WINDOW, need_events, when  # noqa: E402

SKILL_WINDOW = timedelta(days=30)
STILL_RUNNING = timedelta(minutes=30)
CONTEXT_FULL = 85
OWN_STEPS = ("start", "commit", "merge", "push")  # why: a red check or test is the change's fault, not the tool's
ODD = (ValueError, KeyError, TypeError, AttributeError)  # why: a record of another shape costs itself, not its source
MODEL = re.compile(r"claude-[a-z0-9.-]+")
NEEDED = re.compile(rb'"type":"assistant"|"is_error":true|"hookEvent":"SessionStart"')
SKILL = re.compile(
    rb'"name":"Skill","input":\{"skill":"([\w:.-]+)"'
    rb'|"content":"(?:<command-message>[^<]*</command-message>\\n)?<command-name>/([\w:.-]+)<'
)
# why: a Bash timeout has no is_error, and the command's own output may stand before this line
TIMED_OUT = re.compile(r"^Command did not complete within its \d+s timeout", re.M)
FIXABLE = re.compile(
    r"(<tool_use_error>)?(error: )?(permission (for|to use) |inputvalidationerror|no such tool|unknown skill"
    r"|file has not been read|file has been modified since|file does not exist|string to replace|found \d+ matches of"
    r"|file content \(.{0,40}exceeds)",
    re.I,
)
HOOKS_LOG = Path.home() / ".cache/hart/hooks"


@dataclass
class Transcript:
    calls: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)
    skills: dict[str, str] = field(
        default_factory=dict
    )  # why: by the id of the call or typed line, so each counts once
    replies: int = 0
    began: str = ""
    first_context: int = 0
    done: bool = False
    model: str = ""
    hook_ms: float = 0.0


def error_text(block: Mapping[str, Any]) -> str:
    content = block.get("content")
    parts = content if isinstance(content, list) else [{"text": content}]
    return "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()


def add_reply(got: Transcript, message: Mapping[str, Any], blocks: list[dict[str, Any]], at: str) -> None:
    got.replies += 1
    got.began = got.began or at
    usage = message.get("usage") or {}
    kinds = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    got.first_context = got.first_context or sum(usage.get(k) or 0 for k in kinds)
    if MODEL.fullmatch(str(message.get("model"))):  # why: the name becomes a published key
        got.model = message["model"]
    uses = [b for b in blocks if b.get("type") == "tool_use"]
    got.calls.update(b["id"] for b in uses)
    got.skills.update({b["id"]: str(b["input"].get("skill")) for b in uses if b["name"] == "Skill"})
    if any(b["name"] == "SubagentHandback" for b in uses):
        got.done = True
    elif message.get("stop_reason"):
        got.done = message["stop_reason"] == "end_turn"


def add_record(got: Transcript, rec: Mapping[str, Any], named: set[str], since: str) -> None:
    message = rec.get("message") or {}
    content = message.get("content")
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    at = rec.get("timestamp") or ""
    before = "" < at < since
    if rec.get("type") == "assistant":
        add_reply(got, message, blocks, at)
    if before:
        got.calls.clear()  # why: a call before the window is not one of this week's
        got.skills.clear()
        return
    if rec.get("type") == "user" and isinstance(content, str):
        got.skills.update({f"{rec.get('uuid')} {name}": name for name in named})
    for block in blocks:
        if block.get("type") == "tool_result":
            text = error_text(block)
            if FIXABLE.match(text) if block.get("is_error") else TIMED_OUT.search(text):
                got.failed.add(block["tool_use_id"])
    hook = rec.get("attachment") or {}
    if hook.get("hookEvent") == "SessionStart":
        got.hook_ms += hook.get("durationMs") or 0


def read_transcript(path: Path, since: str) -> tuple[Transcript, set[str]]:
    got, skills = Transcript(), set()
    with path.open("rb") as lines:
        for line in lines:
            named = skills_in(line)
            skills |= named
            if named or NEEDED.search(line) or b"did not complete within its" in line:
                with suppress(*ODD):
                    add_record(got, json.loads(line), named, since)
    return got, skills


def skills_in(raw: bytes) -> set[str]:
    return {(tool or typed).decode() for tool, typed in SKILL.findall(raw)}


def launch_kind(path: Path, own: set[str]) -> str:
    try:
        side = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        # why: the code-review skill starts its helpers itself, so their sidecars name no Agent call
        if "toolUseId" not in side and side.get("agentType") == "general-purpose":
            return "fork"
        return "own" if side.get("agentType") in own else "other"
    except (OSError, *ODD):
        return "unknown"


def helper_measures(
    paths: Iterable[Path], read: Mapping[Path, Transcript], own: set[str], ages: Mapping[Path, float]
) -> Measures:
    launches: Counter[str] = Counter()
    models: Counter[str] = Counter()
    finished = ended = 0
    for path in paths:
        launches[launch_kind(path, own)] += 1
        got = read[path]
        models[got.model or "unknown"] += 1
        if got.done or ages[path] > STILL_RUNNING.total_seconds():
            ended += 1
            finished += got.done
    out: Measures = {f"helpers_on_{name}": n for name, n in models.most_common()}
    if ended:
        out["helpers_finished_share"] = finished / ended
    if named := launches["own"] + launches["other"]:
        out |= {"named_agent_launch_share": launches["own"] / named, "helper_launches": named}
        out["review_fork_launches"] = launches["fork"]
    if launches["unknown"]:
        out["helper_launches_of_unknown_kind"] = launches["unknown"]
    return out


def session_measures(sessions: Mapping[Path, Transcript], since: str, base: Path) -> Measures:
    starts: dict[str, list[int]] = {"context_tokens_fresh_start": [], "context_tokens_after_clear": []}
    for path, got in sessions.items():
        if got.first_context and got.began >= since:
            cleared = session_registry.cleared_from(path.stem, base)
            starts["context_tokens_after_clear" if cleared else "context_tokens_fresh_start"].append(got.first_context)
    out: Measures = {name: statistics.median(sizes) for name, sizes in starts.items() if sizes}
    if hooks := [got.hook_ms / 1000 for got in sessions.values() if got.hook_ms and got.replies]:
        out["session_start_hook_seconds"] = statistics.median(hooks)
    return out


def transcript_measures(root: Path, now: datetime) -> Measures:
    base = session_registry.projects_dir()
    since = (now - WINDOW).isoformat()
    ages: dict[Path, float] = {}
    for path in base.glob("*hart*/**/*.jsonl"):
        with suppress(OSError):  # why: Claude Code deletes old transcripts on its own
            ages[path] = now.timestamp() - path.stat().st_mtime
    read, used = {}, set()
    for path in (p for p, age in ages.items() if age < WINDOW.total_seconds()):
        with suppress(OSError):
            read[path], skills = read_transcript(path, since)
            used |= skills
    calls = set().union(*(t.calls for t in read.values()))
    if not calls:
        raise MeasureError("no tool call in this computer's transcripts")
    failed = set().union(*(t.failed for t in read.values()))
    skills_here = {p.parent.name for p in root.glob(".claude/skills/*/SKILL.md")}
    by_id = {i: name for t in read.values() for i, name in t.skills.items() if name in skills_here}
    this_week = Counter(by_id.values())
    for path, age in ages.items():
        if path not in read and age < SKILL_WINDOW.total_seconds():
            with suppress(OSError):
                used |= skills_in(path.read_bytes())
    unused = sorted(skills_here - used)
    own = {p.stem for p in root.glob(".claude/agents/*.md")}
    return {
        **helper_measures([p for p in read if p.parent.name == "subagents"], read, own, ages),
        **session_measures({p: t for p, t in read.items() if p.parent.parent == base}, since, base),
        "fixable_failed_call_share": len(failed & calls) / len(calls),
        "skills_used_7_days": len(this_week),
        "skills_unused_30_days": len(unused),
        **{f"skill_{name}_uses_7_days": n for name, n in this_week.most_common()},
        **{f"skill_{name}_uses_30_days": 0 for name in unused},
    }


def event_measures(now: datetime) -> Measures:
    need_events()
    start = now.astimezone() - WINDOW
    ready, agents = [], []
    peaks: dict[str, float] = {}
    for ev in events.read(start.date(), kinds=("ready", "context", "sample")):
        with suppress(*ODD):
            if when(ev["at"]) < start:
                continue
            if ev["kind"] == "ready":
                ready.append((ev.get("exit") == 0, ev.get("step")))
            elif ev["kind"] == "context" and isinstance(ev.get("context"), int | float):
                peaks[ev["session"]] = max(peaks.get(ev["session"], 0), ev["context"])
            elif isinstance(ev.get("subagents"), int):
                agents.append(ev["subagents"])
    out: Measures = {}
    if ready:
        out["ready_own_steps_pass_share"] = sum(ok or step not in OWN_STEPS for ok, step in ready) / len(ready)
        out["ready_pass_share"] = sum(ok for ok, _ in ready) / len(ready)
    if peaks:
        out["sessions_context_full_share"] = sum(p >= CONTEXT_FULL for p in peaks.values()) / len(peaks)
    if agents:
        out["agents_at_once_peak"] = max(agents)
    return out


def job_measures(now: datetime) -> Measures:
    rows, bad = job_record.read_all()
    if bad or not rows:
        raise MeasureError(f"{len(bad)} job records not read" if bad else "no job records on this computer")
    ended = Counter(j["state"] for j in rows if j["ended"] and job_record.local(j["ended"]) >= now - WINDOW)
    return {"jobs_merged": ended["merged"], "jobs_closed_or_ended": ended["closed"] + ended["ended"]}


def guard_measures(root: Path, now: datetime) -> Measures:
    # why: the status page is public and an old row can hold free text, so only a listed guard's id is kept
    ids = {g["id"] for g in json.loads((root / ".claude/hooks/guards.json").read_text(encoding="utf-8"))["guard"]}
    files = sorted(HOOKS_LOG.glob("blocks*.jsonl"))
    if not files:
        raise MeasureError("no guard log on this computer")
    rules: Counter[str] = Counter()
    for path in files:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            with suppress(*ODD):
                row = json.loads(line)
                if row["rule"] in ids and when(row["at"]) >= now - WINDOW:
                    rules[row["rule"]] += 1
    return {f"guard_rule_{rule}": n for rule, n in rules.most_common(3)}


def ax_measures(tree: Tree, _rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    now = datetime.now(UTC)
    return gather(
        {
            "transcripts": lambda: transcript_measures(tree.checkout, now),
            "events": lambda: event_measures(now),
            "jobs": lambda: job_measures(now),
            "guards": lambda: guard_measures(tree.checkout, now),
        }
    )
