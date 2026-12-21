"""Retroactive owners for one-off agent work (wiki/projects/factory-features.md), derived at build time."""

from __future__ import annotations

# why: rule order is Lane line, branch, files, title, else "one-off: <topic>"; the desk-state order is not in a tracked file

import contextlib
import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Callable, Mapping
import dataclasses
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import unowned
import waves

BRANCH_PREFIXES = ("agent/claude/", "agent/", "worktree-agent-", "worktree-wf_")
PATH_TOKEN = re.compile(r"`([A-Za-z0-9_.][A-Za-z0-9_./-]*/[A-Za-z0-9_./-]*)`")
CONVENTIONAL = re.compile(r"^\w+(\([^)]*\))?!?:\s*")
TOPIC_MAX = 60
MIN_FILES = 2  # why: one file is a coincidence; a project needs two matching files and a lead over the next


@dataclass(frozen=True)
class Owner:
    project: str  # why: "" for a one-off
    topic: str  # why: a one-off's topic; "" when a project owns it
    rule: str  # why: lane, branch, files, title or one-off


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def has_run(haystack: list[str], needle: list[str]) -> int:
    n = len(needle)
    return next((i for i in range(len(haystack) - n + 1) if haystack[i : i + n] == needle), -1) if n else -1


def tail(branch: str) -> str:
    for p in BRANCH_PREFIXES:
        if branch.startswith(p):
            return branch[len(p) :]
    return branch


def by_branch(branch: str, slugs: list[str]) -> str:
    # why: a project name leads the branch, or runs of two or more words appear inside it; the longest name wins
    ws = words(tail(branch))
    hits = []
    for s in slugs:
        sw = words(s)
        at = has_run(ws, sw)
        if at == 0 or (at > 0 and len(sw) >= 2):
            hits.append((-len(sw), s))
    return min(hits)[1] if hits else ""


def by_title(title: str, slugs: list[str]) -> str:
    ws = words(title)
    scope = CONVENTIONAL.match(title)
    scope_words = words(re.sub(r"^\w+\(([^)]*)\).*", r"\1", scope.group(0))) if scope and "(" in scope.group(0) else []
    hits = []
    for s in slugs:
        sw = words(s)
        if (len(sw) >= 2 and has_run(ws, sw) >= 0) or (sw and sw == scope_words):
            hits.append((-len(sw), s))
    return min(hits)[1] if hits else ""


def page_paths(pages: Mapping[str, str]) -> dict[str, list[str]]:
    # why: the files and folders a project page names in backticks are the paths it works on
    # why: a bare top-level folder (`factory/`) is shared by many projects; it names no one project's work
    return {
        slug: sorted(t for t in set(PATH_TOKEN.findall(text)) if t.strip("/").count("/") > 0)
        for slug, text in pages.items()
    }


def by_files(files: list[str], paths: Mapping[str, list[str]]) -> str:
    score: Counter[str] = Counter()
    for f in files:
        for slug, named in paths.items():
            if f == f"wiki/projects/{slug}.md" or any(f == p or f.startswith(p.rstrip("/") + "/") for p in named):
                score[slug] += 1
    ranked = score.most_common(2)
    if not ranked or ranked[0][1] < MIN_FILES:
        return ""
    if len(ranked) > 1 and ranked[1][1] >= ranked[0][1]:
        return ""
    return ranked[0][0]


def topic_of(title: str) -> str:
    text = CONVENTIONAL.sub("", title.strip()).strip(" .") or title.strip()
    if len(text) > TOPIC_MAX:
        text = text[:TOPIC_MAX].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return text


def topic_slug(topic: str) -> str:
    return "-".join(words(topic))[:48] or "work"


class Resolver:
    def __init__(
        self,
        pages: Mapping[str, str],
        lane_of: Callable[[dict[str, Any]], tuple[str, str] | None],
        files: Callable[[int], list[str]] | None = None,
        archived: Mapping[str, str] | None = None,
    ) -> None:
        # why: only active pages match by branch, files and title; a Lane line may name an archived page
        self.pages, self.lane_of, self.files = pages, lane_of, files
        self.known = set(pages) | set(archived or {})
        self.slugs = sorted(pages)
        self.paths = page_paths(pages)

    def pr(self, pr: Mapping[str, Any]) -> Owner:
        title = str(pr.get("title", ""))
        named = self.lane_of(dict(pr))
        if named and named[0] in self.known:
            return Owner(named[0], "", "lane")
        if slug := by_branch(str(pr.get("headRefName", "")), self.slugs):
            return Owner(slug, "", "branch")
        if self.files is not None and (slug := by_files(self.files(int(pr.get("number", 0))), self.paths)):
            return Owner(slug, "", "files")
        if slug := by_title(title, self.slugs):
            return Owner(slug, "", "title")
        return Owner("", topic_of(title) or topic_of(tail(str(pr.get("headRefName", "")))), "one-off")


def merged_project(pr: Mapping[str, Any], resolver: Resolver) -> str:
    # why: a merged PR's project id as its open lane had it (a built page, else "one-off-<slug>"), for the duty board's stripe; the Lane line may be on any body line, none gives ""
    for line in str(pr.get("body") or "").splitlines():
        if resolver.lane_of({**pr, "body": line, "state": "MERGED"}):
            who = resolver.pr({**pr, "body": line, "state": "MERGED"})
            if who.project:
                return who.project
            topic = who.topic or topic_of(str(pr.get("title", ""))) or topic_of(tail(str(pr.get("headRefName", ""))))
            return "one-off-" + topic_slug(topic) if topic else ""
    return ""


def pr_of(ln: Any, by_number: Mapping[int, Mapping[str, Any]]) -> Mapping[str, Any] | None:
    # why: only a lane with a PR gets an owner; a worktree-only lane or a note-only lane has none
    found = [by_number[n] for n in ln.prs if n in by_number]
    return found[-1] if found else None


def apply(
    projects: list[Any],
    prs: list[Mapping[str, Any]],
    resolver: Resolver,
    now: datetime,
) -> dict[str, str]:
    # why: moves each Unowned lane with a PR to its built project, else a one-off (a paused or done owner builds none); returns {lane id: owner id}
    p = next((x for x in projects if x.id == unowned.ID), None)
    if p is None:
        return {}
    by_number = {int(x["number"]): x for x in prs if "number" in x}
    known = {x.id: x for x in projects}
    placed: dict[str, str] = {}
    one_offs: dict[str, tuple[str, list[Any]]] = {}
    for ln in list(p.lanes):
        pr = pr_of(ln, by_number)
        if pr is None:
            continue
        who = resolver.pr(pr)
        home = known.get(who.project) if who.project else None
        if home is not None:
            if any(x.id == ln.id for x in home.lanes):
                continue
            home.lanes.append(ln)
            placed[ln.id] = home.id
        else:
            topic = who.topic or topic_of(str(pr.get("title", ""))) or topic_of(tail(str(pr.get("headRefName", ""))))
            one_offs.setdefault(slug := topic_slug(topic), (topic, []))[1].append(ln)
            placed[ln.id] = f"one-off-{slug}"
    if not placed:
        return {}
    p.lanes = [ln for ln in p.lanes if ln.id not in placed]
    by_lane = {lid.casefold(): owner for lid, owner in placed.items()}
    rest: list[dict[str, Any]] = []
    given: dict[str, list[dict[str, Any]]] = {}
    for e in p.timeline:  # why: a note naming a moved lane by its id goes with it; no other note moves
        owner = by_lane.get(str(e.get("lane", "")).casefold())
        (given.setdefault(owner, []) if owner else rest).append(e)
    p.timeline = rest
    for pid, evs in given.items():
        if pid in known:
            known[pid].timeline = sorted([*known[pid].timeline, *evs], key=lambda x: str(x.get("at", "")))
    made = [
        one_off(
            p, (slug, topic), lanes, sorted(given.get(f"one-off-{slug}", []), key=lambda x: str(x.get("at", ""))), now
        )
        for slug, (topic, lanes) in sorted(one_offs.items())
    ]
    at = next(i for i, x in enumerate(projects) if x.id == unowned.ID)
    projects[at + 1 : at + 1] = made
    return placed


def one_off(p: Any, name: tuple[str, str], lanes: list[Any], evs: list[dict[str, Any]], now: datetime) -> Any:
    slug, topic = name
    spans = [waves.lane_span(ln, now) for ln in lanes]
    start = min(s for s, _ in spans)
    end = None if any(e is None for _, e in spans) else max(e for _, e in spans if e is not None)
    return dataclasses.replace(
        p, id=f"one-off-{slug}", title=f"one-off: {topic}", status="running" if end is None else "done",
        page="", coordinator="", claims=[], questions=[], waits="", started=waves.stamp(start),
        ended="" if end is None else waves.stamp(end), lanes=lanes, timeline=evs,
        day=start.astimezone(now.tzinfo).date().isoformat(), wave=p.id,
        lead_context=None, lead_context_at="",
    )  # fmt: skip


MERGED_KEPT = (
    Path.home() / ".cache" / "hart" / "merged-files.json"
)  # why: tip sha and {PR number: files} of the last run


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120, check=True
    ).stdout


def _parse_merges(out: str, found: dict[int, list[str]]) -> None:
    n = 0
    for line in out.splitlines():
        if line.startswith("@@"):
            m = re.match(r"@@Merge pull request #(\d+)", line)
            n = int(m.group(1)) if m else 0
            if n:
                found.setdefault(n, [])
        elif line and n:
            found[n].append(line)


def _read_kept(repo: Path, ref: str) -> tuple[str, dict[int, list[str]]] | None:
    # why: the kept sha and map, or None when the file is missing, bad, or made for another repo or ref
    try:
        kept = json.loads(MERGED_KEPT.read_text(encoding="utf-8"))
        if kept["repo"] != str(repo) or kept["ref"] != ref:
            return None
        return str(kept["sha"]), {int(k): v for k, v in kept["files"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _write_kept(repo: Path, ref: str, tip: str, files: dict[int, list[str]]) -> None:
    try:
        MERGED_KEPT.parent.mkdir(parents=True, exist_ok=True)
        tmp = MERGED_KEPT.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"repo": str(repo), "ref": ref, "sha": tip, "files": files}), encoding="utf-8")
        tmp.replace(MERGED_KEPT)
    except OSError:
        pass


def _merges(repo: Path, ref: str, since: str = "") -> dict[int, list[str]]:
    log = ("log", "--first-parent", "--merges", "-m", "--name-only", "--format=@@%s")
    found: dict[int, list[str]] = {}
    _parse_merges(_git(repo, *log, f"{since}..{ref}" if since else ref), found)
    return found


def _load_merges(repo: Path, ref: str) -> dict[int, list[str]]:
    # why: the kept map when the tip is unchanged; the kept map plus the merges since its sha when that sha is an
    # why: ancestor of the tip; else every merge
    tip = _git(repo, "rev-parse", ref).strip()
    kept = _read_kept(repo, ref)
    if kept is not None and kept[0] == tip:
        return kept[1]
    files: dict[int, list[str]] | None = None
    if kept is not None:
        try:
            _git(repo, "merge-base", "--is-ancestor", kept[0], tip)
            files = {**kept[1], **_merges(repo, tip, kept[0])}
        except subprocess.CalledProcessError:
            files = None
    if files is None:
        files = _merges(repo, tip)
    _write_kept(repo, ref, tip, files)
    return files


def merged_files(repo: Path, ref: str = "origin/main") -> Callable[[int], list[str]]:
    # why: a PR landed as a merge commit "Merge pull request #N"; its files are that commit's diff against its first parent.
    # why: the result is kept with the tip's sha; a later run reads only the merges since that sha (all of them when it is gone)
    cache: dict[int, list[str]] = {}
    loaded: list[bool] = []

    def files(number: int) -> list[str]:
        if not loaded:
            loaded.append(True)
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                cache.update(_load_merges(repo, ref))
        return cache.get(number, [])

    return files
