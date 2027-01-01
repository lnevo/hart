"""The Agent experience card, from this Mac's own logs of the last 24 hours: wiki/report-cards.md"""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import hartlib.root

hartlib.root.use("factory/agent", "factory/repo", "factory/status")

import engineer  # noqa: E402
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
DROPPED_AT_MOST = 0.01
HELPER_RUNS_AT_LEAST = 3
BUILT_IN = {"general-purpose", "Explore", "Plan", "claude-code-guide", "statusline-setup", "workflow-subagent"}
WEB_READER = "web-fetch"  # why: the only way to read a web page, and no agent of ours does it
SCRIPTED = "sdk-cli"  # why: Claude Code's entrypoint for a run without a person; every other one is interactive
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
    source: str = ""
    entrypoint: str = ""

    def start_measure(self) -> str | None:
        if self.source == "SessionStart:clear":
            return "context_tokens_after_clear"
        if self.source == "SessionStart:startup":
            return f"context_tokens_fresh_start_{'sdk_cli' if self.entrypoint == SCRIPTED else 'interactive'}"
        return None


@dataclass
class Rows:
    read: int = 0
    dropped: int = 0

    @contextmanager
    def one(self) -> Iterator[None]:
        self.read += 1
        try:
            yield
        except ODD:
            self.dropped += 1

    def check(self) -> None:
        if self.dropped > DROPPED_AT_MOST * self.read:
            raise MeasureError(f"{self.dropped} of {self.read} rows have another shape")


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
        got.entrypoint = got.entrypoint or str(rec.get("entrypoint") or "")
        add_reply(got, message, blocks, at)
    if before:
        got.calls.clear()  # why: a call before the window is not one of the window's
        got.skills.clear()
        return
    if rec.get("type") == "user" and isinstance(content, str):
        got.skills.update({f"{rec.get('uuid')} {name}": name for name in named})
    result = rec.get("toolUseResult")
    # why: output can quote the timeout line; a record of several results has no such field, so there the line decides
    timed = not isinstance(result, dict) or bool(result.get("timedOutAfterMs"))
    for block in blocks:
        if block.get("type") == "tool_result":
            text = error_text(block)
            if FIXABLE.match(text) if block.get("is_error") else timed and TIMED_OUT.search(text):
                got.failed.add(block["tool_use_id"])
    hook = rec.get("attachment") or {}
    if hook.get("hookEvent") == "SessionStart":
        got.hook_ms += hook.get("durationMs") or 0
        name = str(hook.get("hookName"))
        if ":" in name:  # why: the added-context record of the same start names no source
            got.source = got.source or name


def read_transcript(path: Path, since: str, rows: Rows) -> tuple[Transcript, set[str]]:
    got, skills = Transcript(), set()
    with path.open("rb") as lines:
        for line in lines:
            named = skills_in(line)
            skills |= named
            if named or NEEDED.search(line) or b"did not complete within its" in line:
                with rows.one():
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
        if side.get("agentType") == WEB_READER:
            return "web"
        return "own" if side.get("agentType") in own else "other"
    except (OSError, *ODD):
        return "unknown"


def helper_type(path: Path) -> str:
    try:
        return str(json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8")).get("agentType"))
    except (OSError, *ODD):
        return ""


def helper_starts(read: Mapping[Path, Transcript], own: set[str], since: str) -> Measures:
    name = "context_tokens_helper_start"
    sizes: dict[str, list[int]] = {}
    for path, got in read.items():
        if got.first_context and got.began >= since:
            sizes.setdefault(helper_type(path), []).append(got.first_context)
    if not sizes:
        return {}
    # why: the type becomes a published key, so only our agents and the built-in ones are named
    named = {k: v for k, v in sorted(sizes.items()) if k in own | BUILT_IN and len(v) >= HELPER_RUNS_AT_LEAST}
    return {
        name: statistics.median(n for v in sizes.values() for n in v),
        **{f"{name}_{kind}": statistics.median(v) for kind, v in named.items()},
    }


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
        out["web_reader_launches"] = launches["web"]
    if launches["unknown"]:
        out["helper_launches_of_unknown_kind"] = launches["unknown"]
    return out


def session_measures(sessions: list[Transcript], since: str) -> Measures:
    sizes: dict[str, list[int]] = {}
    for t in sessions:
        if (name := t.start_measure()) and t.first_context and t.began >= since:
            sizes.setdefault(name, []).append(t.first_context)
    out: Measures = {name: statistics.median(got) for name, got in sizes.items()}
    if hooks := [t.hook_ms / 1000 for t in sessions if t.hook_ms and t.replies]:
        out["session_start_hook_seconds"] = statistics.median(hooks)
    return out


def transcript_measures(root: Path, now: datetime) -> Measures:
    base = session_registry.projects_dir()
    since = (now - WINDOW).isoformat()
    ages: dict[Path, float] = {}
    for path in base.glob("*hart*/**/*.jsonl"):
        with suppress(OSError):  # why: Claude Code deletes old transcripts on its own
            ages[path] = now.timestamp() - path.stat().st_mtime
    read, used, rows = {}, set(), Rows()
    for path in (p for p, age in ages.items() if age < WINDOW.total_seconds()):
        with suppress(OSError):
            read[path], skills = read_transcript(path, since, rows)
            used |= skills
    rows.check()
    calls = set().union(*(t.calls for t in read.values()))
    if not calls:
        raise MeasureError("no tool call in this computer's transcripts")
    failed = set().union(*(t.failed for t in read.values()))
    skills_here = {p.parent.name for p in root.glob(".claude/skills/*/SKILL.md")}
    by_id = {i: name for t in read.values() for i, name in t.skills.items() if name in skills_here}
    used_now = Counter(by_id.values())
    for path, age in ages.items():
        if path not in read and age < SKILL_WINDOW.total_seconds():
            with suppress(OSError):
                used |= skills_in(path.read_bytes())
    unused = sorted(skills_here - used)
    own = {p.stem for p in root.glob(".claude/agents/*.md")}
    return {
        **helper_measures([p for p in read if p.parent.name == "subagents"], read, own, ages),
        **helper_starts({p: t for p, t in read.items() if "subagents" in p.parts}, own, since),
        **session_measures([t for p, t in read.items() if p.parent.parent == base], since),
        "fixable_failed_call_share": len(failed & calls) / len(calls),
        "skills_used_1_day": len(used_now),
        "skills_unused_30_days": len(unused),
        **{f"skill_{name}_uses_1_day": n for name, n in used_now.most_common()},
        **{f"skill_{name}_uses_30_days": 0 for name in unused},
    }


def event_measures(now: datetime) -> Measures:
    need_events()
    start = now.astimezone() - WINDOW
    ready, agents = [], []
    peaks: dict[str, float] = {}
    rows = Rows()
    for ev in events.read(start.date(), kinds=("ready", "context", "sample")):
        with rows.one():
            if when(ev["at"]) < start:
                continue
            if ev["kind"] == "ready":
                ready.append((ev["exit"] == 0, ev.get("step")))
            elif ev["kind"] == "context":
                peaks[ev["session"]] = max(peaks.get(ev["session"], 0), ev["context"])
            else:
                agents.append(int(ev["subagents"]))
    rows.check()
    out: Measures = {}
    if ready:
        out["ready_own_steps_pass_share"] = sum(ok or step not in OWN_STEPS for ok, step in ready) / len(ready)
        out["ready_pass_share"] = sum(ok for ok, _ in ready) / len(ready)
    if peaks:
        out["sessions_context_full_share"] = sum(p >= CONTEXT_FULL for p in peaks.values()) / len(peaks)
    if agents:
        out["agents_at_once_peak"] = max(agents)
    return out


def engineer_measures(now: datetime) -> Measures:
    if not (rows := engineer.read(now)):
        raise MeasureError("no context reading of an Engineer in the last 24 hours")
    return {"engineers_context_full_share": sum(r["context"] >= CONTEXT_FULL for r in rows) / len(rows)}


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
    rows = Rows()
    for path in files:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            with rows.one():
                row = json.loads(line)
                if row["rule"] in ids and when(row["at"]) >= now - WINDOW:
                    rules[row["rule"]] += 1
    rows.check()
    return {f"guard_rule_{rule}": n for rule, n in rules.most_common(3)}


def ax_measures(tree: Tree, _rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    now = datetime.now(UTC)
    return gather(
        {
            "transcripts": lambda: transcript_measures(tree.checkout, now),
            "events": lambda: event_measures(now),
            "engineers": lambda: engineer_measures(now),
            "jobs": lambda: job_measures(now),
            "guards": lambda: guard_measures(tree.checkout, now),
        }
    )
