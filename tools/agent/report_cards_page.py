#!/usr/bin/env python3
"""Build the report-cards history page from the scores master and copies of the dashboard stores.

    report_cards_page.py check
    report_cards_page.py plan [--dumps DIR]
    report_cards_page.py build [--dumps DIR] --merged FILE --out DIR [--merged-limit N]
    report_cards_page.py slippage

`check` validates docs/report-cards/scores.json. `slippage` prints each category's latest score
against the one before it and exits 1 when any category went down.

Every score shows as a letter with + or -. A 4-point score takes the grade-point
cutoffs (A 4.0, A- 3.7, B+ 3.3, B 3.0 ...); a 10-point score takes the school percent cutoffs
(A 9.3, A- 9.0, B+ 8.7, B 8.3 ...). Under the lowest cutoff is F. `build` writes each score's
letter into cards.json as `grade`, and a target's as `targetGrade`.

`build` writes OUT/index.html (the dashboard skill's report-cards.html), OUT/cards.json (the scores master)
and OUT/dash.json (one record per dashboard in the master). DIR holds the ArtifactData `out_dir`
copies of each dashboard's store, DIR/<store>/{lanes,events,samples}/<doc>.json, where <store> is the
dashboard's `store` value (data/ax, ...). DIR defaults to CACHE (~/.cache/hart/rc/dumps), which outlives a
session. FILE is the `gh pr list --state merged` output that `plan` prints the command for.

`plan` says which store copies a refresh needs and prints the `gh` command for FILE. A finished dashboard does not
change: once `build` has read a copy of it, finished and written after its last event, it writes FINAL in that copy's folder, and `plan`
lists it as cached from then on. A running dashboard, or a finished one with no FINAL, is copied fresh. The `gh`
command asks only for PRs merged since the earliest dashboard's start, up to MERGED_LIMIT; `build` warns when FILE
holds that many, since the oldest dashboards' "PRs merged" would then be short.

A dashboard with `kind: "build"` is a build sheet or scorecard kept as a Dashboard-type page
(datasets from files, no lanes, events or samples): it has `end` (YYYY-MM-DDTHH:MM) and no `store`,
and the page shows its run and link only.

Dashboard times are HH:MM on this Mac's clock with no date. A time earlier than the dashboard's
`start` time falls on the next day; a dashboard runs for under 24 hours.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SCORES = REPO / "docs/report-cards/scores.json"
TEMPLATE = REPO / ".claude/skills/dashboard/report-cards.html"
CACHE = Path.home() / ".cache/hart/rc/dumps"   # store copies kept across sessions; finished ones are reused
FINAL = ".final"        # in a store copy's folder: copied after its dashboard finished, so it is not copied again
MERGED_LIMIT = 2000     # the gh --limit plan prints; build warns when the merged list reaches it
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT([01]\d|2[0-3]):[0-5]\d$")
WAVE_ID = re.compile(r"^e?(\d)-")
CATEGORY_KEYS = {"id", "title", "scale", "what", "wiki", "scores"}
DASHBOARD_KEYS = {"id", "title", "start", "store", "link", "wiki", "summary"}
BUILD_KEYS = DASHBOARD_KEYS - {"store"} | {"end"}
LETTERS = ("A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-")
CUTOFFS = {
    4: (4.0, 3.7, 3.3, 3.0, 2.7, 2.3, 2.0, 1.7, 1.3, 1.0, 0.7),
    10: (9.3, 9.0, 8.7, 8.3, 8.0, 7.7, 7.3, 7.0, 6.7, 6.3, 6.0),
}


class CardsError(Exception):
    """The scores master or a store copy is refused; the message names the record and the reason."""


@dataclass(frozen=True)
class Sample:
    t: str
    mac: float | None
    cpus: int | None
    sessions: int | None
    subagents: int | None
    total: int | None


@dataclass
class Dashboard:
    id: str
    title: str
    start: str
    end: str
    link: str
    wiki: str
    summary: str
    running: bool = False
    kind: str = "wave"
    lanes: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    samples: list[Sample] = field(default_factory=list)
    prs: list[int] = field(default_factory=list)


def letter(value: float, scale: int) -> str:
    """The letter grade, with + or -, of a score on a 4-point or 10-point scale."""
    for grade, cut in zip(LETTERS, CUTOFFS[scale]):
        if value >= cut - 1e-9:
            return grade
    return "F"


def add_grades(data: dict[str, Any]) -> None:
    """Write each score's letter as `grade`, and a target's as `targetGrade`, for the page."""
    for cat in data["categories"]:
        for score in cat["scores"]:
            score["grade"] = letter(score["value"], cat["scale"])
        if isinstance(cat.get("target"), (int, float)):
            cat["targetGrade"] = letter(cat["target"], cat["scale"])


def load_scores(path: Path = SCORES) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise CardsError(f"{path}: {exc}") from exc
    validate(data)
    return data


def validate(data: dict[str, Any]) -> None:
    """Refuse a master the page cannot draw: missing keys, bad dates, duplicate ids, scores off scale."""
    seen: set[str] = set()
    for cat in data.get("categories", []):
        missing = CATEGORY_KEYS - cat.keys()
        if missing:
            raise CardsError(f"category {cat.get('id', '?')}: missing {sorted(missing)}")
        if cat["scale"] not in CUTOFFS:
            raise CardsError(f"category {cat['id']}: scale {cat['scale']!r} is not one of {sorted(CUTOFFS)}")
        if cat["id"] in seen:
            raise CardsError(f"category {cat['id']}: id used twice")
        seen.add(cat["id"])
        if not cat["scores"]:
            raise CardsError(f"category {cat['id']}: no scores")
        last = ""
        for s in cat["scores"]:
            day = s.get("date", "")
            try:
                date.fromisoformat(day)
            except ValueError as exc:
                raise CardsError(f"category {cat['id']}: bad date {day!r}") from exc
            if day < last:
                raise CardsError(f"category {cat['id']}: scores out of date order at {day}")
            last = day
            value = s.get("value")
            if not isinstance(value, (int, float)) or not 0 <= value <= cat["scale"]:
                raise CardsError(f"category {cat['id']} {day}: value {value!r} not on 0..{cat['scale']}")
        table = cat.get("table")
        if table and any(len(row) != len(table["columns"]) for row in table["rows"]):
            raise CardsError(f"category {cat['id']}: a table row does not match its columns")
    for item in data.get("unscored", []):
        try:
            date.fromisoformat(item.get("date", ""))
        except ValueError as exc:
            raise CardsError(f"unscored {item.get('title', '?')}: bad date {item.get('date')!r}") from exc
    ids: set[str] = set()
    for dash in data.get("dashboards", []):
        kind = dash.get("kind", "wave")
        if kind not in ("wave", "build"):
            raise CardsError(f"dashboard {dash.get('id', '?')}: kind {kind!r} is not wave or build")
        missing = (BUILD_KEYS if kind == "build" else DASHBOARD_KEYS) - dash.keys()
        if missing:
            raise CardsError(f"dashboard {dash.get('id', '?')}: missing {sorted(missing)}")
        if dash["id"] in ids:
            raise CardsError(f"dashboard {dash['id']}: id used twice")
        ids.add(dash["id"])
        if not isinstance(dash.get("running", False), bool):
            raise CardsError(f"dashboard {dash['id']}: running must be true or false")
        if not STAMP.match(dash["start"]):
            raise CardsError(f"dashboard {dash['id']}: start {dash['start']!r} is not YYYY-MM-DDTHH:MM")
        if kind == "build":
            if "store" in dash:
                raise CardsError(f"dashboard {dash['id']}: a build dashboard has no store")
            if not STAMP.match(dash["end"]) or dash["end"] < dash["start"]:
                raise CardsError(f"dashboard {dash['id']}: end {dash['end']!r} is not YYYY-MM-DDTHH:MM after start")


def stamp(start: str, hhmm: str | None) -> str | None:
    """The full local time of an HH:MM seen after `start`: same day, or the next when it is earlier."""
    if not hhmm or not HHMM.match(hhmm):
        return None
    day = date.fromisoformat(start[:10])
    if hhmm < start[11:16]:
        day += timedelta(days=1)
    return f"{day.isoformat()}T{hhmm}"


def read_docs(folder: Path) -> list[tuple[str, dict[str, Any]]]:
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.json")):
        try:
            out.append((path.stem, json.loads(path.read_text())))
        except ValueError as exc:
            raise CardsError(f"{path}: {exc}") from exc
    return out


def wave_of(doc_id: str, waves: bool) -> int | None:
    """Wave number from a code-quality doc id (3-L1, e4-0015); ids without one are wave 2."""
    if not waves:
        return None
    m = WAVE_ID.match(doc_id)
    return int(m.group(1)) if m else 2


def num(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def count(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


def build_dashboard(entry: dict[str, Any], dumps: Path, merged: list[dict[str, Any]], tz: tzinfo) -> Dashboard:
    if entry.get("kind") == "build":
        return Dashboard(id=entry["id"], title=entry["title"], start=entry["start"], end=entry["end"],
                         link=entry["link"], wiki=entry["wiki"], summary=entry["summary"], kind="build")
    base = dumps / entry["store"]
    start, waves = entry["start"], bool(entry.get("waves"))
    if not base.is_dir():
        raise CardsError(f"dashboard {entry['id']}: no store copy at {base}")
    dash = Dashboard(id=entry["id"], title=entry["title"], start=start, end=start, link=entry["link"],
                     wiki=entry["wiki"], summary=entry["summary"], running=bool(entry.get("running")))
    for doc_id, doc in read_docs(base / "lanes"):
        row = {k: doc.get(k) for k in ("lane", "scope", "status", "stage", "pr", "order")}
        dash.lanes.append(row | {"id": doc_id, "wave": wave_of(doc_id, waves)})
    dash.lanes.sort(key=lambda r: (r["wave"] or 0, r["order"] if isinstance(r["order"], (int, float)) else 999, r["id"]))
    for doc_id, doc in read_docs(base / "events"):
        dash.events.append({"t": stamp(start, doc.get("at")), "text": str(doc.get("text", "")),
                            "wave": wave_of(doc_id, waves)})
    dash.events.sort(key=lambda e: e["t"] or "")
    for _, doc in read_docs(base / "samples"):
        t = stamp(start, doc.get("at"))
        if t:
            dash.samples.append(Sample(t=t, mac=num(doc.get("mac_load1")), cpus=count(doc.get("mac_cpus")),
                                       sessions=count(doc.get("sessions")), subagents=count(doc.get("subagents")),
                                       total=count(doc.get("claude_total"))))
    dash.samples.sort(key=lambda s: s.t)
    times = [e["t"] for e in dash.events if e["t"]] + [s.t for s in dash.samples]
    dash.end = max(times, default=start)
    lo = datetime.fromisoformat(start).replace(tzinfo=tz)
    hi = datetime.fromisoformat(dash.end).replace(tzinfo=tz) + timedelta(minutes=1)
    for pr in merged:
        at = datetime.fromisoformat(str(pr["mergedAt"]).replace("Z", "+00:00"))
        if lo <= at < hi:
            dash.prs.append(int(pr["number"]))
    dash.prs.sort()
    return dash


def stored(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The dashboards with a store to copy (build sheets have none)."""
    return [d for d in data.get("dashboards", []) if d.get("kind") != "build" and d.get("store")]


def to_copy(data: dict[str, Any], dumps: Path) -> list[dict[str, Any]]:
    """The dashboards a refresh copies: every running one, and every finished one whose copy has no FINAL."""
    return [d for d in stored(data) if d.get("running") or not (dumps / d["store"] / FINAL).is_file()]


def merged_command(data: dict[str, Any], limit: int = MERGED_LIMIT) -> list[str]:
    """`gh pr list` for the PRs merged since the earliest stored dashboard's start day."""
    starts = [d["start"][:10] for d in stored(data)]
    cmd = ["gh", "pr", "list", "--state", "merged", "--limit", str(limit), "--json", "number,mergedAt"]
    return cmd + ["--search", f"merged:>={min(starts)}"] if starts else cmd


def merged_warning(merged: list[dict[str, Any]], limit: int) -> str | None:
    """A warning when the merged list reached the gh limit, so older PRs may be missing from it."""
    if len(merged) < limit:
        return None
    return (f"WARN the merged list holds {len(merged)} PRs, the gh --limit of {limit}: the oldest dashboards' "
            f"\"PRs merged\" may be short; rerun gh with a higher --limit and pass it as --merged-limit")


def mark_final(data: dict[str, Any], dumps: Path, dashes: list[Dashboard], tz: tzinfo) -> list[str]:
    """Write FINAL in the copy of each finished dashboard just built from, and return their ids. Only a copy that
    holds rows or events and was written after the dashboard's last event or sample counts: a copy taken while it
    ran, or an empty one, is copied again at the next refresh."""
    ends = {d.id: d for d in dashes}
    done = []
    for d in stored(data):
        base, dash = dumps / d["store"], ends.get(d["id"])
        if d.get("running") or dash is None or not (dash.lanes or dash.events) or (base / FINAL).is_file():
            continue
        files = [p for sub in ("lanes", "events", "samples") for p in (base / sub).glob("*.json")]
        end = datetime.fromisoformat(dash.end).replace(tzinfo=tz)
        if files and datetime.fromtimestamp(min(p.stat().st_mtime for p in files), tz) > end:
            (base / FINAL).write_text(f"{datetime.now().isoformat(timespec='minutes')}\n")
            done.append(d["id"])
    return done


def shown(score: dict[str, Any], cat: dict[str, Any]) -> str:
    return f"{letter(score['value'], cat['scale'])} ({score['value']})"


def slippage(data: dict[str, Any]) -> list[str]:
    """One line per category: latest score, the one before and the change; a drop starts with SLIP."""
    lines = []
    for cat in data["categories"]:
        scores = cat["scores"]
        now = scores[-1]
        if len(scores) == 1:
            lines.append(f"{cat['title']}: {shown(now, cat)} on {now['date']} (first score)")
            continue
        before = scores[-2]
        delta = round(now["value"] - before["value"], 3)
        mark = "SLIP " if delta < 0 else ""
        lines.append(f"{mark}{cat['title']}: {shown(now, cat)} on {now['date']}, "
                     f"{shown(before, cat)} on {before['date']} ({delta:+g})")
    return lines


def build(dumps: Path, merged_file: Path, out: Path, scores: Path = SCORES, template: Path = TEMPLATE,
          tz: tzinfo | None = None) -> list[Dashboard]:
    data = load_scores(scores)
    try:
        merged = json.loads(merged_file.read_text())
    except (OSError, ValueError) as exc:
        raise CardsError(f"{merged_file}: {exc}") from exc
    zone = tz or datetime.now(timezone.utc).astimezone().tzinfo or timezone.utc
    dashes = [build_dashboard(entry, dumps, merged, zone) for entry in data.get("dashboards", [])]
    dashes.sort(key=lambda d: d.start)
    add_grades(data)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, out / "index.html")
    (out / "cards.json").write_text(json.dumps(data, separators=(",", ":")))
    (out / "dash.json").write_text(json.dumps([asdict(d) for d in dashes], separators=(",", ":")))
    mark_final(data, dumps, dashes, zone)
    return dashes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("slippage")
    p = sub.add_parser("plan")
    p.add_argument("--dumps", type=Path, default=CACHE)
    b = sub.add_parser("build")
    b.add_argument("--dumps", type=Path, default=CACHE)
    b.add_argument("--merged", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--merged-limit", type=int, default=MERGED_LIMIT)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "check":
            data = load_scores()
            print(f"scores.json: {len(data['categories'])} categories, {len(data.get('dashboards', []))} dashboards")
            return 0
        if args.cmd == "slippage":
            lines = slippage(load_scores())
            print("\n".join(lines))
            return 1 if any(line.startswith("SLIP") for line in lines) else 0
        if args.cmd == "plan":
            data = load_scores(SCORES)
            copy = to_copy(data, args.dumps)
            for entry in copy:
                print(f"copy {entry['id']}: {entry['link']} {entry['store']} -> {args.dumps}"
                      + (" (running)" if entry.get("running") else ""))
            cached = [entry["id"] for entry in stored(data) if entry not in copy]
            print(f"cached ({len(cached)}): {', '.join(cached) or 'none'}")
            print("merged: " + " ".join(f'"{a}"' if " " in a or ">" in a else a for a in merged_command(data)))
            return 0
        dashes = build(args.dumps, args.merged, args.out, scores=SCORES)
        warning = merged_warning(json.loads(args.merged.read_text()), args.merged_limit)
        if warning:
            print(warning, file=sys.stderr)
        for d in dashes:
            print(f"{d.id}: {d.start} to {d.end}, {len(d.lanes)} rows, {len(d.events)} events, "
                  f"{len(d.samples)} samples, {len(d.prs)} PRs merged")
        print(f"wrote {args.out}/index.html, cards.json, dash.json")
        return 0
    except CardsError as exc:
        print(f"report_cards_page: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
