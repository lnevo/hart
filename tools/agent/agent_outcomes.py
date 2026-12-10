#!/usr/bin/env python3
"""Agent outcomes over the last 7 days for the agent-experience report card: wiki/report-cards.md."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import block_split  # noqa: E402
import friction  # noqa: E402

DAYS = 7
LIMIT = 500
PR_FIELDS = "number,state,mergedAt,closedAt,body,files"
PAGES = "wiki/projects/"
LANE = re.compile(r"(?m)^Lane:\s*(.+?)\s*$")
REVIEWED = re.compile(r"(?m)^Reviewed:.*$")
FINDINGS = re.compile(r"(\d+) findings?\b")
FIXED_AFTER = re.compile(r"(\d+) fixed after finding-verifier")
CONFIRMED = re.compile(r"confirmed (\d+)|(\d+) confirmed")
PLAUSIBLE = re.compile(r"(\d+) plausible")
ALL_CONFIRMED = re.compile(r"\ball (?:\w+ )?confirmed\b")
Fetch = Callable[[str], list[dict[str, Any]]]


class OutcomeError(Exception):
    pass


def gh_prs(since: str, limit: int = LIMIT, until: datetime.date | None = None) -> list[dict[str, Any]]:
    # why: the search date is a UTC day and the window local, so search a day early; in_window drops the extra
    day = datetime.date.fromisoformat(since) - datetime.timedelta(days=1)
    # why: no PR has closed after today's UTC day, which is the last one to search
    until = until or datetime.datetime.now(datetime.UTC).date()
    # why: over 500 PRs close in a 7-day window (2026-12-10), so each UTC day is its own search under the limit
    by_number: dict[object, dict[str, Any]] = {}
    while day <= until:
        for row in _gh_day(day, limit):
            by_number.setdefault(row.get("number"), row)
        day += datetime.timedelta(days=1)
    return list(by_number.values())


def _gh_day(day: datetime.date, limit: int) -> list[dict[str, Any]]:
    argv = ["gh", "pr", "list", "--state", "closed", "--limit", str(limit + 1), "--search", f"closed:{day}..{day}"]
    try:
        done = subprocess.run([*argv, "--json", PR_FIELDS], capture_output=True, text=True, check=False, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise OutcomeError(f"gh pr list: {err}") from err
    if done.returncode != 0:
        raise OutcomeError(f"gh pr list: {done.stderr.strip()[:300]}")
    try:
        rows = json.loads(done.stdout or "[]")
    except ValueError as err:
        raise OutcomeError(f"gh pr list answered no JSON: {err}") from err
    if len(rows) > limit:
        raise OutcomeError(f"gh pr list: more than {limit} PRs closed on {day}; a day's search holds {limit}")
    return [r for r in rows if isinstance(r, dict)]


def in_window(stamp: object, since: str) -> bool:
    return isinstance(stamp, str) and bool(stamp) and friction.local_day(stamp) >= since


def lane_of(body: object) -> str | None:
    # why: "process-reset P-L18" and "P-L18" name one lane, so the lane is the last word
    found = LANE.search(body) if isinstance(body, str) else None
    return found[1].split()[-1] if found else None


def page_record(pr: Mapping[str, Any]) -> bool:
    # why: a PR that changes only project pages is the coordinator's record of a lane, not a lane PR landed again
    paths = [f.get("path") for f in pr.get("files") or [] if isinstance(f, dict)]
    return bool(paths) and all(isinstance(p, str) and p.startswith(PAGES) for p in paths)


def land_outcomes(prs: Iterable[Mapping[str, Any]], since: str) -> dict[str, Any]:
    closed_prs = [
        (lane_of(p.get("body")), p) for p in prs if in_window(p.get("closedAt"), since) and not page_record(p)
    ]
    lane_prs = [(lane, p) for lane, p in closed_prs if lane is not None]
    merged = sorted(((p["mergedAt"], lane, p["number"]) for lane, p in lane_prs if p.get("mergedAt")))
    seen: set[str] = set()
    relanded = []
    for _at, lane, number in merged:
        if lane in seen:
            relanded.append(number)
        seen.add(lane)
    closed = len(lane_prs)
    return {
        "lane_prs_closed": closed,
        "merged": len(merged),
        "closed_unmerged": closed - len(merged),
        "relanded": len(relanded),
        "relanded_prs": sorted(relanded),
        "first_time_share": round((len(merged) - len(relanded)) / closed, 2) if closed else None,
    }


def _most(pattern: re.Pattern[str], text: str) -> int | None:
    # why: one count written twice ("2 confirmed; 2 fixed after finding-verifier") is 2: the largest, not the sum
    found = [int(next(g for g in m.groups() if g)) for m in pattern.finditer(text)]
    return max(found) if found else None


def round_confirmed(text: str, findings: int) -> int | None:
    fixed, confirmed, plausible = (_most(p, text) for p in (FIXED_AFTER, CONFIRMED, PLAUSIBLE))
    if fixed is None and confirmed is None and plausible is None:
        return findings if ALL_CONFIRMED.search(text) else None
    # why: "N fixed after finding-verifier" counts CONFIRMED plus PLAUSIBLE, so a split count is added up
    return max(fixed or 0, (confirmed or 0) + (plausible or 0))


def review_counts(line: str) -> tuple[int, int | None]:
    rounds = list(FINDINGS.finditer(line))
    if not rounds:
        # why: a verdict count with no findings count ("5 issues, 4 confirmed") has nothing to be a share of
        return (0, 0) if not round_confirmed(line, 0) else (0, None)
    findings = confirmed = 0
    ends = [m.start() for m in rounds[1:]] + [len(line)]
    # why: a line with rounds ("Round 1, 4 findings, ...; Round 2, 9 findings; ...") is read one round at a time
    for i, (found, end) in enumerate(zip(rounds, ends)):
        text = line[0 if i == 0 else found.start() : end]
        got = int(found[1])
        ok = round_confirmed(text, got)
        # why: a round with findings and no verdict count, or more confirmed than found, is listed as unparsed
        if (ok is None and got) or (ok or 0) > got:
            return findings + got, None
        findings, confirmed = findings + got, confirmed + (ok or 0)
    return findings, confirmed


def review_outcomes(prs: Iterable[Mapping[str, Any]], since: str) -> dict[str, Any]:
    findings = confirmed = lines = 0
    unparsed = []
    for p in prs:
        if not in_window(p.get("mergedAt"), since) or not isinstance(p.get("body"), str):
            continue
        for line in REVIEWED.findall(p["body"]):
            lines += 1
            got, ok = review_counts(line)
            if ok is None:
                unparsed.append(p["number"])
                continue
            findings += got
            confirmed += ok
    return {
        "reviewed_lines": lines,
        "findings": findings,
        "confirmed": confirmed,
        "confirmed_share": round(confirmed / findings, 2) if findings else None,
        "unparsed_prs": sorted(set(unparsed)),
    }


class Split(NamedTuple):
    by_rule: dict[str, dict[str, int]]
    false_by_day: dict[str, int]


def split_blocks(
    rows: Iterable[Mapping[str, object]], since: str, by_session: Mapping[str, list[friction.Sorted]]
) -> Split:
    # why: what the agent did next decides; a block no transcript holds falls back to its command's shape
    by_rule: dict[str, Counter[str]] = {}
    false_by_day: Counter[str] = Counter()
    for row in rows:
        try:
            day = friction.local_day(str(row["at"]))
        except (KeyError, ValueError):
            continue
        if day < since:
            continue
        kind = block_split.classify(row)
        if kind != "test":
            kind = friction.sort_block(row, by_session)
            kind = block_split.classify(row) if kind == "unknown" else kind
        by_rule.setdefault(f"{row.get('hook')}: {row.get('rule')}", Counter())[kind] += 1
        false_by_day[day] += kind == "false"
    ordered = sorted(by_rule.items(), key=lambda kv: -sum(kv[1].values()))
    return Split({rule: dict(kinds) for rule, kinds in ordered}, dict(sorted(false_by_day.items())))


def block_outcomes(events: Iterable[friction.Event], since: str, split: Split | None = None) -> dict[str, Any]:
    rules = Counter(e.what for e in events if e.kind == "block" and e.day >= since)
    kinds: Counter[str] = Counter()
    split = split or Split({}, {})
    for by_kind in split.by_rule.values():
        kinds.update(by_kind)
    return {
        "total": sum(rules.values()),
        "by_rule": dict(rules.most_common()),
        **{kind: kinds[kind] for kind in ("real", "false", "unknown", "test")},
        "split_by_rule": split.by_rule,
        "false_by_day": split.false_by_day,
    }


def turn_outcomes(events: Iterable[friction.Event], since: str) -> dict[str, Any]:
    stopped = Counter(e.what for e in friction.unique(events) if e.kind == "turn limit" and e.day >= since)
    return {"total": sum(stopped.values()), "by_agent": dict(stopped.most_common())}


def collect(
    today: datetime.date | None = None,
    days: int = DAYS,
    fetch: Fetch = gh_prs,
    blocks_path: Path | None = None,
    folders: list[Path] | None = None,
) -> dict[str, Any]:
    today = today or datetime.date.today()
    start = today - datetime.timedelta(days=days - 1)
    since = start.isoformat()
    out: dict[str, Any] = {"since": since, "until": today.isoformat(), "days": days, "unreadable": {}}
    missing: dict[str, str] = {}
    try:
        prs = fetch(since)
        out["land"], out["reviews"] = land_outcomes(prs, since), review_outcomes(prs, since)
    except OutcomeError as err:
        missing["land"] = missing["reviews"] = str(err)
    try:
        path = blocks_path or Path(friction.block_log_path())
        src = friction.read_blocks(path)
        by_session, unsorted = friction.read_sorted(folders or friction.transcript_folders(), start)
        split = split_blocks(block_split.read_rows(path), since, by_session)
        out["blocks"], out["unreadable"]["blocks"] = block_outcomes(src.events, since, split), src.unreadable
        out["unreadable"]["block_sorting"] = unsorted
    except friction.FrictionError as err:
        missing["blocks"] = str(err)
    try:
        src = friction.read_turn_limits(folders or friction.transcript_folders(), start)
        out["turn_limits"], out["unreadable"]["turn_limits"] = turn_outcomes(src.events, since), src.unreadable
    except friction.FrictionError as err:
        missing["turn_limits"] = str(err)
    out["not_measured"] = missing
    out["row"] = [f"Outcomes ({days} days to {today:%d %b})", "", measured_text(out)]
    return out


def measured_text(out: Mapping[str, Any]) -> str:
    parts = []
    if land := out.get("land"):
        share = land["first_time_share"]
        parts.append(
            f"{land['lane_prs_closed']} lane PRs closed: {land['merged']} merged ({land['relanded']} re-landed), "
            f"{land['closed_unmerged']} closed unmerged; first-time share {'none' if share is None else share}"
        )
    if blocks := out.get("blocks"):
        top = ", ".join(f"{rule} {n}" for rule, n in list(blocks["by_rule"].items())[:3])
        parts.append(
            f"{blocks['total']} guard blocks{f' ({top})' if top else ''}: {blocks['real']} real, "
            f"{blocks['false']} false ({blocks['false'] / out['days']:.1f} a day), {blocks['unknown']} not sorted, {blocks['test']} from tests"
        )
    if rev := out.get("reviews"):
        share = rev["confirmed_share"]
        unparsed = f", {len(rev['unparsed_prs'])} lines with no count" if rev["unparsed_prs"] else ""
        parts.append(
            f"{rev['findings']} review findings, {rev['confirmed']} confirmed by finding-verifier "
            f"(share {'none' if share is None else share}){unparsed}"
        )
    if turns := out.get("turn_limits"):
        parts.append(f"{turns['total']} turn-limit stops")
    parts += [f"{name} not measured" for name in out.get("not_measured", {})]
    return "; ".join(parts) + "."


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", type=int, default=DAYS, help=f"days to count, today included (default {DAYS})")
    ap.add_argument("--json", action="store_true", help="print every measure as JSON")
    a = ap.parse_args(argv)
    if a.days < 1:
        ap.error("--days takes 1 or more")
    out = collect(days=a.days)
    print(json.dumps(out, indent=1) if a.json else " | ".join(out["row"][::2]))
    for name, why in out["not_measured"].items():
        print(f"not measured: {name}: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
