#!/usr/bin/env hart-python
"""The work page's data (ADR-040 amendment of 2026-11-30): projects, lanes, PRs, merges, deploys, host load and hook blocks, from logs.

Nothing here is typed by a coordinator. Sources:
  the event log         factory/agent/events.py (~/.cache/hart/events/*.jsonl)
  GitHub                one `gh pr list` call: open and recent PRs, their branches and merges
  wiki/projects/*.md    on origin/main: each project's title, Status line and Lead line (or old Coordinator line)
  hook blocks           ~/.cache/hart/hooks/blocks.jsonl

A branch belongs to a project lane when a `worktree` or `lane` event named them (make wt PROJECT= LANE=); its PRs follow.
A lane's state is its latest `lane` event, moved on by its PRs: an open PR is review, a merged one merged.

Usage: python3 factory/status/work.py OUT.json [--no-sample]
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

CODE = hartlib.root.find_root(__file__)  # why: a code copy's root; REPO_ROOT is HART_REPO's checkout there
REPO = Path(os.environ.get("HART_REPO") or CODE)  # the checkout git runs in; build.py sets it for a code copy
hartlib.root.use("factory/agent", root=CODE)
import work_model

work_model.REPO = REPO
ARCHIVED = work_model.ARCHIVED = "archive/history/wiki/projects/"
from work_model import DAYS as DAYS, PROJECTS as PROJECTS, REF as REF, Lane as Lane, Project as Project, Run as Run
import ctx_trial
import decisions
import engineer
import eta_grace
import events
import gh_gate
import github_prs
import lane_waits
import merge_flow
import merge_local
import owners
import proposed
import session_line
import sessions
import step_timer
import summary
import unowned
import up_next
import waves
import work_load
from lane_table import (
    STARTS_COLUMNS,
    WHAT_CHARS as WHAT_CHARS,
    first_sentence as first_sentence,
    lane_cells,
    lane_what as lane_what,
    lane_whats as lane_whats,
    plain as plain,
)
from work_github import (
    NIGHTLY_LIMIT as NIGHTLY_LIMIT,
    NO_VERDICT as NO_VERDICT,
    local,
    main_ci,
    nightly_ci as nightly_ci,
    portal_prs as pull_requests,
    read_pages as read_pages,
    wiki_pages,
)
from work_projects import (  # noqa: F401  # why: the old names other modules and tests import
    ProjectBuilder as ProjectBuilder,
    _LANES as _LANES,
    apply_lane_note as apply_lane_note,
    apply_lane_prs as apply_lane_prs,
    eta_time as eta_at,
    lane_branches as lane_branches,
    lane_in as lane_in,
    lane_of as pr_lane,
    lands_stopped,
    ms,
    old_head as old_head,
    pid_status_from_events as pid_status_from_events,
    portal_lane_event as apply_lane_event,
    wiki_status as wiki_status,
    work_state_module as lanes_module,
)

SCHEMA = 1
SAMPLE_HOURS = 24  # host load chart
BLOCKS_SHOWN = 30
EVENTS_SHOWN = 200
SAMPLES_SHOWN = 720  # per project page: thinned evenly when the project ran longer than 12 hours
HOOK_BLOCKS = Path.home() / ".cache" / "hart" / "hooks" / "blocks.jsonl"
LAND_LOGS = Path.home() / ".cache" / "hart" / "land"


def build_projects(
    evs: list[dict[str, Any]],
    prs: list[dict[str, Any]],
    pages: dict[str, str],
    archived: dict[str, str] | None = None,
    coordinators: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    trees: list[unowned.Tree] | None = None,
    files: Callable[[int], list[str]] | None = None,
) -> list[Project]:
    # why: Every project with an event, plus every page whose Status is active; an archived page is done.
    builder = ProjectBuilder(evs, prs, pages, archived or {}, coordinators or [])
    live = unowned.claim(builder.branch_lane, prs, evs, trees, pr_lane)
    for ev in evs:
        builder.add_event(ev)
    projects = builder.finish(builder.add_prs(), now or events.now())
    unowned.finish(projects, live, prs, Project, Lane)
    unowned.life(projects, prs, trees or ())
    # why: a lane with a PR gets a project or a one-off; worktree-only lanes and notes stay as they were
    owners.apply(projects, prs, owners.Resolver(pages, pr_lane, files, archived), now or events.now())
    waves.split_unowned(projects, now or events.now())
    return projects


# ---- hook blocks ----


def hook_blocks(path: Path = HOOK_BLOCKS, since: datetime | None = None) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                b = json.loads(line)
            except ValueError:
                continue
            if isinstance(b, dict) and b.get("at") and (since is None or ms(b["at"]) >= since.timestamp()):
                out.append({"at": b["at"], "hook": b.get("hook", ""), "rule": b.get("rule", "")})
    return out[-BLOCKS_SHOWN:][::-1]


# ---- the whole file ----


def samples_span(p: Project, now: datetime) -> list[int]:
    # why: [from, to] in epoch ms, the first event to the end (now while it runs); [] with no events
    if not p.timeline:
        return []
    z = now.timestamp() if p.status == "running" else ms(p.ended or p.timeline[-1]["at"])
    return [round(ms(p.timeline[0]["at"]) * 1000), round(z * 1000)]


def inside_spans(samples: list[dict[str, Any]], spans: list[list[int]]) -> list[int]:
    # why: indexes in list order of the samples inside at least one [from, to] span (epoch ms)
    times = [round(ms(s["at"]) * 1000) for s in samples]
    order = sorted(range(len(times)), key=lambda i: times[i])
    ordered = [times[i] for i in order]
    hit: set[int] = set()
    for a, z in spans:
        hit.update(order[bisect.bisect_left(ordered, a) : bisect.bisect_right(ordered, z)])
    return sorted(hit)


def project_samples(p: Project, samples: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """The samples inside the project's span, thinned to SAMPLES_SHOWN; work/projects.js spanSamples repeats this rule."""
    span = samples_span(p, now)
    if not span:
        return []
    inside = [samples[i] for i in inside_spans(samples, [span])]
    step = -(-len(inside) // SAMPLES_SHOWN) or 1
    # why: Windows is sampled about every fifth minute, so even thinning drops most of its points; they are all kept
    return [s for i, s in enumerate(inside) if i % step == 0 or "win_load1" in s]


def spanned(samples: list[dict[str, Any]], spans: list[list[int]]) -> list[dict[str, Any]]:
    # why: the samples inside at least one project's span, each once; sorted times and bisect, not samples x spans
    return [samples[i] for i in inside_spans(samples, spans)]


@dataclass(frozen=True)
class Flow:
    merged: list[dict[str, Any]]
    runs: list[dict[str, Any]]
    blocks: list[dict[str, Any]]
    land_starts: dict[int, list[datetime]]
    friction: list[dict[str, Any]] = field(default_factory=list)  # why: CM-1's friction events, counted on the portal


@dataclass(frozen=True)
class Logs:
    evs: list[dict[str, Any]]
    prs: list[dict[str, Any]] | None
    pages: dict[str, str]
    blocks: list[dict[str, Any]]
    main: dict[str, Any] | None = None
    archived: dict[str, str] | None = None
    asked: list[dict[str, Any]] | None = None
    coordinators: list[dict[str, Any]] | None = None
    flow: Flow | None = None
    trees: list[unowned.Tree] | None = None  # why: live worktrees, for the Unowned project's worktree-only lanes
    files: Callable[[int], list[str]] | None = None  # why: a merged PR's files, for owners.by_files
    late_bodies: Callable[[date], list[dict[str, Any]]] | None = None  # why: bodies of merges the PR read missed


def open_pr_rows(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "number": p["number"],
            "title": p["title"],
            "branch": p["headRefName"],
            "draft": p.get("isDraft", False),
            "checks": summary.checks_state(p.get("statusCheckRollup")),
            "warned": summary.checks_warned(p.get("statusCheckRollup")),
            "at": local(p["createdAt"]),
            "url": p["url"],
        }
        for p in prs
        if p["state"] == "OPEN"
    ]


BOARD_DAYS = 2  # why: the duty board shows today's merges; two days back leaves room across midnight and a late build


def late_bodies(since: date) -> list[dict[str, Any]]:
    # why: one search for the merges the 200-PR read missed, with their bodies; [] when GitHub cannot answer
    out = merge_flow._gh(
        gh_gate.run,
        [
            *("pr", "list", "--repo", merge_flow.REPO_SLUG, "--state", "merged", "--search", f"merged:>={since}"),
            *("--limit", "500", "--json", "number,title,headRefName,body,mergedAt"),
        ],
    )
    return [{**p, "state": "MERGED"} for p in out or []]


def with_projects(
    merged: list[dict[str, Any]],
    prs: list[dict[str, Any]],
    resolver: owners.Resolver,
    now: datetime,
    late: Callable[[date], list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    # why: the duty board stripes an ARRIVED row by project; each merge names it by the PR's Lane line, on any line
    bodies = {p["number"]: p for p in prs if p.get("state") == "MERGED"}
    since = (now - timedelta(days=BOARD_DAYS)).date()
    if late is not None and any(m.get("number") not in bodies and m["at"][:10] >= since.isoformat() for m in merged):
        bodies = {p["number"]: p for p in late(since)} | bodies  # why: the PR read's own copy wins
    return [
        {**m, "project": owners.merged_project(bodies[m["number"]], resolver)} if m.get("number") in bodies else m
        for m in merged
    ]


def build(logs: Logs, now: datetime, name_check: decisions.NameCheck | None = None) -> dict[str, Any]:
    # why: a context reading every few minutes per session would fill the events feed; the Sessions table takes them
    evs, prs = [e for e in logs.evs if e["kind"] != "context"], logs.prs
    since = (now - timedelta(days=DAYS)).date()
    check = name_check or decisions.name_check()
    # why: `asked` covers decisions.LOOKBACK_DAYS, so a decision stays listed as long as make answer takes it
    waiting = decisions.waiting(evs if logs.asked is None else logs.asked, check)
    # why: project timelines and the feed show an ask's text too, so they get the decisions list's public-text check
    evs = [e for e in evs if not (e["kind"] == "ask" and decisions.ask_problem(e, check))]
    sample_from = (
        now - timedelta(hours=SAMPLE_HOURS)
    ).timestamp()  # compared as times: offsets differ across a DST change
    prs_ok = prs is not None
    prs = prs or []
    deploys = [e for e in evs if e["kind"] == "deploy"]
    samples = [e for e in evs if e["kind"] == "sample"]
    unsampled = [e for e in evs if e["kind"] != "sample"]
    # why: the 'Starts after' cells place a planned lane (lane_waits.planned_start); a closed project's page is archived
    starts = {pid: lane_cells(t, STARTS_COLUMNS) for pid, t in {**(logs.archived or {}), **logs.pages}.items()}
    topics = proposed.topics(prs, logs.pages, now)  # why: D1214-d939: on the bodies as GitHub holds them
    prs = proposed.adopt(prs, logs.pages, pr_lane)
    projects = build_projects(unsampled, prs, logs.pages, logs.archived, logs.coordinators, now, logs.trees, logs.files)
    unowned.label_proposed(projects, proposed.by_pr(topics))
    waves.split_dependabot(projects, prs, now, Project, Lane)
    for p in projects:
        p.samples_span = samples_span(p, now)
    owned = {n for p in projects for ln in p.lanes for n in ln.prs}
    today = now.date().isoformat()
    flow = None
    if logs.flow is not None:
        merged, flow = merge_flow.build(
            evs,
            logs.flow.blocks,
            logs.flow.merged,
            logs.flow.runs,
            now.date(),
            DAYS,
            logs.flow.land_starts,
            logs.flow.friction,
        )
    else:  # why: GitHub's merge search failed; the PRs read by date still give the window's merges
        merged = [merge_flow.merge_record(p) for p in prs if p["state"] == "MERGED"]
    merged = [m for m in merged if m["at"][:10] >= since.isoformat()]
    resolver = owners.Resolver(logs.pages, pr_lane, logs.files, logs.archived)
    merged = with_projects(merged, prs, resolver, now, logs.late_bodies)
    projects_json = lane_waits.annotate([asdict(p) for p in projects], prs, starts, now)
    return {
        "schema": SCHEMA,
        "built": now.isoformat(timespec="seconds"),
        "github": prs_ok,
        "projects": projects_json,
        "sessions": sessions.build(logs.evs, now) + engineer.from_prs(prs, now),
        "up_next": up_next.build(projects_json, open_pr_rows(prs)),
        "open_prs": open_pr_rows(prs),
        "unowned": [pr["number"] for pr in prs if pr["state"] == "OPEN" and pr["number"] not in owned],
        "proposed": [{**asdict(t), "state": t.state} for t in topics],
        "merged": sorted(merged, key=lambda m: m["at"], reverse=True),
        "merged_today": sum(1 for m in merged if m["at"][:10] == today),
        "friction": flow,
        "deploys": deploys[-30:][::-1],
        "last_deploy": {
            h: next((d for d in reversed(deploys) if h in str(d.get("host", "")).split("+")), None)
            for h in ("pi", "win", "website")
        },
        "samples": [e for e in samples if ms(e["at"]) >= sample_from],
        # why: main() moves this out to data/samples.json, so the projects' spans share one copy of the samples
        "project_samples": spanned(samples, [p.samples_span for p in projects if p.samples_span]),
        "blocks": logs.blocks,
        "main": logs.main,
        "lands_stopped": lands_stopped(evs, prs),
        "decisions": waiting,
        # why: the alert bell counts a lane overdue only past this many minutes (eta_grace.py)
        "eta_grace": eta_grace.build(evs, eta_at),
        # why: make ready logs every run (the context trial counts them); dozens a day would push the rest out
        "events": [e for e in evs if e["kind"] not in ("sample", "ready")][-EVENTS_SHOWN:][::-1],
    }


def read_flow(now: datetime) -> Flow | None:
    # why: the merges are in origin/main's first-parent merge commits; GitHub is asked for the check runs only
    local_merged = merge_local.merged(work_model.REPO, REF, now.date() - timedelta(days=DAYS))
    if local_merged is None:
        merged, runs, ok = merge_flow.github(gh_gate.run, now.date(), DAYS)
    else:
        merged, runs, ok = merge_flow.github_with(gh_gate.run, (now.date(), DAYS), local_merged, merge_flow.CACHE, None)
    if not ok and not merged:
        return None
    since = now - timedelta(days=DAYS)
    friction = list(events.read(since.date(), events.friction_dir(), ("friction",)))
    return Flow(
        merged,
        runs,
        merge_flow.read_blocks(HOOK_BLOCKS, since),
        merge_flow.read_land_starts(LAND_LOGS, since),
        friction,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the status portal's work data (ADR-040 amendment of 2026-11-30).")
    ap.add_argument("out")
    ap.add_argument("--no-sample", action="store_true", help="do not take and log a host-load sample")
    args = ap.parse_args(argv)
    now = events.now()
    since = (now - timedelta(days=DAYS)).date()
    steps = step_timer.Steps("status build")  # why: the cron log shows where each minute's run spends its time

    def read_logs() -> tuple[Any, ...]:
        # why: the sample is logged first so this build's own sample is in the events it reads
        if not args.no_sample:
            try:
                with steps.step("host.windows+mac"):
                    events.append("sample", **work_load.sample(REPO))
            except OSError as e:
                print(f"work: sample not written: {e}", file=sys.stderr)
        with steps.step("work.events"):
            evs, pages = list(events.read(since)), wiki_pages()
            archived = wiki_pages(
                folder=ARCHIVED, only={str(e["project"]) for e in evs if e.get("project")} - set(pages)
            )
            ask_since = (now - timedelta(days=decisions.LOOKBACK_DAYS)).date()
            asked = [e for e in events.read(ask_since) if e["kind"] in ("ask", "answer")]
            coordinators = list(events.read(date.min, kinds=("coordinator",)))  # why: a takeover holds at any age
        return evs, pages, archived, asked, coordinators

    def timed(name: str, fn: Callable[[], Any]) -> Any:
        with steps.step(name):
            return fn()

    # why: the GitHub reads and the Windows sample are waits, not work; they run side by side (2026-12-18)
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_logs = pool.submit(read_logs)
        f_prs = pool.submit(timed, "host.github.prs", pull_requests)
        f_ci = pool.submit(timed, "host.github.main_ci", lambda: main_ci(now=now))
        f_flow = pool.submit(timed, "host.github.merge_flow", lambda: read_flow(now))
        f_trees = pool.submit(timed, "work.trees", lambda: unowned.live_trees(REPO))
        evs, pages, archived, asked, coordinators = f_logs.result()
        prs, main, flow, trees = f_prs.result(), f_ci.result(), f_flow.result(), f_trees.result()
    if flow is not None:
        flow = replace(flow, merged=merge_local.adopt(flow.merged, prs))
    with steps.step("work.pr_pages"):
        pages.update(unowned.pr_pages(prs or [], {**archived, **pages}, pr_lane, github_prs.page_reader(str(REPO))))
    logs = Logs(
        evs, prs, pages, hook_blocks(since=now - timedelta(days=1)), main, archived,
        asked=asked, coordinators=coordinators, flow=flow, trees=trees,
        files=owners.merged_files(REPO), late_bodies=late_bodies,
    )  # fmt: skip
    with steps.step("work.build"):
        data = build(logs, now)
    with steps.step("work.ctx_trial"):
        data["ctx_trial"] = ctx_trial.block(now, sample=not args.no_sample)
        trial_from = date.fromisoformat(ctx_trial.BASELINE_FROM)
        ran = evs if since <= trial_from else list(events.read(trial_from, kinds=("ready",)))
        data["ctx_trial"]["process"] = ctx_trial.process_rows(ran, session_line.events_log(), now.date())
    with steps.step("work.write"):
        shared = {"schema": 1, "built": data["built"], "shown": SAMPLES_SHOWN, "samples": data.pop("project_samples")}
        for path, doc in ((str(Path(args.out).with_name("samples.json")), shared), (args.out, data)):
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
