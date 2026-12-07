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
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import friction  # noqa: E402

DAYS = 7
PR_FIELDS = "number,state,mergedAt,closedAt,body"
LANE = re.compile(r"(?m)^Lane:\s*(.+?)\s*$")
REVIEWED = re.compile(r"(?m)^Reviewed:.*$")
FINDINGS = re.compile(r"(\d+) findings?\b")
CONFIRMED = re.compile(r"(\d+) fixed after finding-verifier|confirmed (\d+)|(\d+) confirmed")
ALL_CONFIRMED = re.compile(r"\ball (?:\w+ )?confirmed\b")
FALSE_SPLIT = "the block log records neither an override nor a later run of the same command"
Fetch = Callable[[str], list[dict[str, Any]]]


class OutcomeError(Exception):
    pass


def gh_prs(since: str) -> list[dict[str, Any]]:
    argv = ["gh", "pr", "list", "--state", "closed", "--limit", "500", "--search", f"closed:>={since}"]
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
    return [r for r in rows if isinstance(r, dict)]


def in_window(stamp: object, since: str) -> bool:
    return isinstance(stamp, str) and bool(stamp) and friction.local_day(stamp) >= since


def lane_of(body: object) -> str | None:
    # why: "process-reset P-L18" and "P-L18" name one lane, so the lane is the last word
    found = LANE.search(body) if isinstance(body, str) else None
    return found[1].split()[-1] if found else None


def land_outcomes(prs: Iterable[Mapping[str, Any]], since: str) -> dict[str, Any]:
    closed_prs = [(lane_of(p.get("body")), p) for p in prs if in_window(p.get("closedAt"), since)]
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


def _sum(pattern: re.Pattern[str], text: str) -> int:
    return sum(int(next(g for g in m.groups() if g)) for m in pattern.finditer(text))


def review_counts(line: str) -> tuple[int, int | None]:
    findings = _sum(FINDINGS, line)
    if CONFIRMED.search(line):
        return findings, _sum(CONFIRMED, line)
    if ALL_CONFIRMED.search(line):
        return findings, findings
    # why: a line with findings and no verdict count is listed as unparsed, never counted as 0 confirmed
    return findings, (0 if findings == 0 else None)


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


def block_outcomes(events: Iterable[friction.Event], since: str) -> dict[str, Any]:
    rules = Counter(e.what for e in events if e.kind == "block" and e.day >= since)
    return {"total": sum(rules.values()), "by_rule": dict(rules.most_common()), "real": None, "false": None}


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
    missing = {"blocks real or false": FALSE_SPLIT}
    try:
        prs = fetch(since)
        out["land"], out["reviews"] = land_outcomes(prs, since), review_outcomes(prs, since)
    except OutcomeError as err:
        missing["land"] = missing["reviews"] = str(err)
    try:
        src = friction.read_blocks(blocks_path or Path(friction.block_log_path()))
        out["blocks"], out["unreadable"]["blocks"] = block_outcomes(src.events, since), src.unreadable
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
        parts.append(f"{blocks['total']} guard blocks{f' ({top})' if top else ''}, real or false not measured")
    if rev := out.get("reviews"):
        share = rev["confirmed_share"]
        unparsed = f", {len(rev['unparsed_prs'])} lines with no count" if rev["unparsed_prs"] else ""
        parts.append(
            f"{rev['findings']} review findings, {rev['confirmed']} confirmed by finding-verifier "
            f"(share {'none' if share is None else share}){unparsed}"
        )
    if turns := out.get("turn_limits"):
        parts.append(f"{turns['total']} turn-limit stops")
    parts += [f"{name} not measured" for name in out.get("not_measured", {}) if name != "blocks real or false"]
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
