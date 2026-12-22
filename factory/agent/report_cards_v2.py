#!/usr/bin/env hart-python
"""Report cards scored by script alone, with how each score was made: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit", "www/scripts")

import report_cards_adjust as adjust  # noqa: E402
import report_cards_cadence as cadence  # noqa: E402
import report_cards_code as cc  # noqa: E402
import report_cards_page  # noqa: E402
import report_cards_ratchet as ratchet  # noqa: E402
import report_cards_recent as recent  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import report_cards_v2_passkey as passkey  # noqa: E402
import report_cards_v2_table as tables  # noqa: E402
import ux_measure  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
RUBRIC = ROOT / "factory/agent/report_cards_v2.toml"
SCORES = ROOT / "docs/report-cards/scores.json"
OUT = Path.home() / ".cache/hart/report-cards"
KEPT = ROOT / "docs/report-cards"
# why: Project overall and Agent experience are separate cards again (owner D1213-7668)
CARDS = ("project", "code", "data", "ux", "ax")


def load(path: Path = RUBRIC) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    return tomllib.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()[:12]


def table_score(x: float, points: list[list[float]]) -> float:
    return min(max(cc.interp(x, points, flat_start=False), 0.0), 10.0)


def weights(rubric: Mapping[str, Any], card: str) -> dict[str, float]:
    # why: an area not named in [options.weights.<card>] weighs 1, so a rubric with no weights is the plain mean
    # why: owner 12-13: the new areas are weighed so the card stays A+ (wiki/report-cards.md)
    got = rubric.get("options", {}).get("weights", {}).get(card, {})
    return {str(k): float(v) for k, v in got.items()}


def weighted_mean(values: Mapping[str, float], weight: Mapping[str, float]) -> float:
    total = sum(weight.get(a, 1.0) for a in values)
    return sum(v * weight.get(a, 1.0) for a, v in values.items()) / total


def score(measures: Mapping[str, float], rubric: Mapping[str, Any]) -> dict[str, Any]:
    cards = {}
    for card in CARDS:
        weight = weights(rubric, card)
        areas = []
        for area, spec in rubric.get(card, {}).items():
            parts = {k: table_score(measures[k], v) for k, v in spec.items() if k in measures}
            missing = sorted(k for k in spec if k not in measures)
            value = sum(parts.values()) / len(parts) if parts else None
            areas.append({"area": area, "score": value, "parts": parts, "not_measured": missing})
        scored = {a["area"]: a["score"] for a in areas if a["score"] is not None}
        # why: a measure that did not run must not lift the card by leaving its area out of the mean
        incomplete = sorted(k for a in areas for k in a["not_measured"])
        raw = weighted_mean(scored, weight) if scored and not incomplete else None
        value = None if raw is None else min(raw, 10.0)
        letter = report_cards_page.letter(value, 10) if value is not None else "incomplete"
        cards[card] = {"value": value, "raw": raw, "letter": letter, "areas": areas, "incomplete": incomplete}
    return cards


def breakdown(card: str, got: Mapping[str, Any], rubric: Mapping[str, Any]) -> dict[str, Any]:
    # why: the status portal shows score()'s own numbers, so it keeps no second formula; a measure's target is the
    # why: first value its table scores 10 (cards-detail.json)
    measures = flat(got)
    done = score(measures, rubric)[card]
    weight = weights(rubric, card)
    spec = rubric.get(card, {})
    areas = []
    for a in done["areas"]:
        rows = []
        for key, table in spec[a["area"]].items():
            ten = next((x for x, y in table if y >= 10), None)
            have = key in measures
            rows.append(
                {
                    "key": key,
                    "name": tables.plain_name(key),
                    "value": measures.get(key),
                    "shown": tables.figure(key, measures[key]) if have else None,
                    "target": None if ten is None else tables.figure(key, ten),
                    "table": table,
                    "points": a["parts"].get(key),
                }
            )
        letter = None if a["score"] is None else report_cards_page.letter(a["score"], 10)
        areas.append(
            {
                "area": a["area"],
                "weight": weight.get(a["area"], 1.0),
                "score": a["score"],
                "grade": letter,
                "measures": rows,
            }
        )
    keys = ("raw", "letter", "incomplete")
    # why: a kept rubric from before D1221-e3ce may carry [options.lift]; the stored point was scored with it added
    up = lift(rubric, card)
    value = None if done["value"] is None else min(done["value"] + up, 10.0)
    letter = done["letter"] if value is None else report_cards_page.letter(value, 10)
    return {**{k: done[k] for k in keys}, "value": value, "letter": letter, "lift": up, "areas": areas}


def lift(rubric: Mapping[str, Any], card: str) -> float:
    # why: R64 (owner D1214-05f7): a rubric change that measures a card under its earned floor records it at the
    # why: floor; [options.lift.<card>] is that gap, added to the card only, so each area keeps its real value
    return float(rubric.get("options", {}).get("lift", {}).get(card, 0.0))


@dataclass(frozen=True)
class TreeOptions:
    # why: what a tree is measured under; tree_measures stays under the argument limit (check_ruff, PLR0913)
    clock: int | None = None
    live: bool = True
    # why: the PR gate measures several commits with the one ruff CI installed, the pin of the checkout it runs in
    ruff_root: Path | None = None


def tree_measures(
    root: Path, commit: str, rubric: Mapping[str, Any], opts: TreeOptions = TreeOptions()
) -> dict[str, float]:
    # why: the PR gate measures base and head checkouts with live=False, so drift (which reads the hosts) never decides
    tree: dict[str, float] = {
        "broken_md_links": m2.broken_md_links(root),
        "stale_project_pages": m2.stale_project_pages(root, clock=opts.clock),
        **m2.rulings(root),
        **m2.instructions(root),
        **m2.code(root, commit, opts.ruff_root),
        "tested_share": m2.tested_share(root),
        **m2.data(root, live=opts.live),
        **m2.security(root),
        **passkey.repo_checks(root),
    }
    left_out = rubric["options"]["spreadsheet_readers_left_out"]
    tree["spreadsheet_readers"] -= sum(1 for p in left_out if (root / p).is_file())
    return tree


def measure(args: argparse.Namespace, rubric: Mapping[str, Any]) -> dict[str, Any]:
    commit = m2.run(["git", "rev-parse", "HEAD"], ROOT).strip()
    since = date.today() - timedelta(days=int(rubric["options"]["window_days"]) - 1)
    tree = tree_measures(ROOT, commit, rubric)
    window: dict[str, float] = {}
    if not args.skip_window:
        window = {
            **m2.ci(ROOT, int(rubric["options"]["window_days"])),
            **m2.merges(ROOT, int(rubric["options"]["window_days"])),
            **m2.outcomes(ROOT, since),
            **m2.alerts(ROOT),
            **passkey.http_checks(),
        }
    machine: dict[str, float] = {}
    ux_rubric = rubric["options"]["ux_rubric"]
    if not args.skip_machine:
        machine = {**m2.machine(ROOT), **ux_measures(args, ux_rubric)}
    # why: R65: no agent answer is a measure; under a UX rubric with no facts register pass (ux-4 and earlier) the two
    # why: content areas are not measured and the card is incomplete, never scored from ux_content_answers.csv
    return {
        "commit": commit,
        "window": {"since": since.isoformat(), "until": date.today().isoformat()} if window else None,
        "measures": {"tree": tree, "window": window, "machine": machine},
        # why: shown beside the window figures; flat() and the score read "measures" only
        **({"recent": recent.collect(ROOT)} if window else {}),
    }


class UxFileError(ValueError):
    pass


def ux_file(path: Path, version: str) -> dict[str, float]:
    # why: the rescore names the run it measured; the newest file in the cache may be an older run (UC-L5, lane F2)
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise UxFileError(f"{path}: no ux-measure result on this machine ({err})") from err
    if not isinstance(got, dict) or not isinstance(got.get("areas"), list) or not isinstance(got.get("pages"), dict):
        raise UxFileError(f"{path}: not a ux-measure result (no areas or pages)")
    if not all(isinstance(a, dict) and isinstance(a.get("key"), str) and _number(a.get("score")) for a in got["areas"]):
        raise UxFileError(f"{path}: an area with no key or no numeric score")
    if not isinstance(got.get("slices"), dict):
        raise UxFileError(f"{path}: not a ux-measure result (no slices table)")
    if "0" in got["slices"]:
        raise UxFileError(f"{path}: a run of named pages (--pages), not the slices; no score for the card")
    if got.get("rubric", "ux-1") != version:
        raise UxFileError(f"{path}: scored under {got.get('rubric', 'ux-1')}, the card reads {version}")
    return m2.ux_areas(got)


def _number(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def ux_measures(args: argparse.Namespace, version: str) -> dict[str, float]:
    if not getattr(args, "ux_file", None):
        return m2.ux(ux_measure.CACHE, ux_measure.PREFIX[version], version)
    got = ux_file(Path(args.ux_file), version)
    print(f"ux: read {args.ux_file}", file=sys.stderr)
    return got


def flat(got: Mapping[str, Any]) -> dict[str, float]:
    return {k: float(v) for part in got["measures"].values() for k, v in part.items()}


def provenance(got: Mapping[str, Any], rubric_hash: str) -> dict[str, str]:
    body = json.dumps(got["measures"], sort_keys=True).encode()
    return {"commit": got["commit"][:12], "rubric": rubric_hash, "measures": hashlib.sha256(body).hexdigest()[:12]}


def keep(
    got: Mapping[str, Any], rubric_path: Path, prov: Mapping[str, str], kept: Path = KEPT, on_main: bool = False
) -> None:
    (kept / "measures").mkdir(parents=True, exist_ok=True)
    body: dict[str, Any] = {k: got[k] for k in ("commit", "window", "measures", "recent") if k in got}
    # why: R62: only a clean-tree run at the origin/main tip clears a cached drop (report_cards_cadence.beaten);
    # why: provenance hashes the commit and measures alone, so the mark leaves the file name and verify as they were
    if on_main:
        body["on_main"] = True
    (kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").write_text(
        json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    keep_rubric(rubric_path, kept)


# why: a score names its rubric by hash and verify reads it back, so each version of the rubric is kept under its hash
KEEP_RUBRIC = "python3 factory/agent/report_cards_v2.py rubric"


def keep_rubric(rubric_path: Path = RUBRIC, kept: Path = KEPT) -> Path | None:
    _, digest = load(rubric_path)
    rubric_copy = kept / "rubrics" / f"{digest}.toml"
    if rubric_copy.exists():
        return None
    rubric_copy.parent.mkdir(parents=True, exist_ok=True)
    rubric_copy.write_bytes(rubric_path.read_bytes())
    return rubric_copy


def append(scores_text: str, card: str, point: Mapping[str, Any]) -> str:
    start = scores_text.index(f'"id": "{card}"')
    open_at = scores_text.index('"scores": [', start)
    close_at = scores_text.index("\n      ],", open_at)
    line = "\n        " + json.dumps(point, ensure_ascii=False)
    before = scores_text[:close_at]
    return before + ("," if not before.rstrip().endswith("[") else "") + line + scores_text[close_at:]


def span(scores_text: str, card: str) -> tuple[int, int]:
    start = scores_text.index(f'"id": "{card}"')
    open_at = scores_text.index('"scores": [', start) + len('"scores": [')
    return open_at, scores_text.index("\n      ],", open_at)


def points_of(scores_text: str, card: str) -> list[dict[str, Any]]:
    open_at, close_at = span(scores_text, card)
    return json.loads("[" + scores_text[open_at:close_at] + "]")


def rescaled(scores_text: str, card: str, now: float, rubric_hash: str) -> tuple[str, float | None]:
    # why: owner 12-13: a rubric that lowers a card scales its earlier points by now over the series high, so the new
    # why: point is the high and neither the ratchet nor the R59 gate sees a drop (D1213-d0cd A); from keeps the first
    open_at, close_at = span(scores_text, card)
    points = points_of(scores_text, card)
    # why: R65: the high is the scripted series's; a one-off adjustment above it is scaled with it but never sets it
    high, now = adjust.scripted_high(points), round(now, 3)
    if now >= high:
        return scores_text, None
    factor = now / high
    lines = []
    for p in points:
        was, prior = (p["scaled"]["from"], p["scaled"]["factor"]) if "scaled" in p else (p["value"], 1.0)
        step = {"factor": prior * factor, "from": was, "rubric": rubric_hash}
        lines.append("\n        " + json.dumps({**p, "value": round(was * step["factor"], 3), "scaled": step},
                                              ensure_ascii=False))  # fmt: skip
    return scores_text[:open_at] + ",".join(lines) + scores_text[close_at:], factor


def rescale(rec: Mapping[str, Any], label: str, only: Sequence[str]) -> list[str]:
    got = {k: rec[k] for k in ("commit", "window", "measures", "recent") if k in rec}
    text, done = SCORES.read_text(encoding="utf-8"), []
    on_main = cadence.off_main(ROOT, str(rec["provenance"].get("commit") or "")) is None
    for card in only:
        value = rec["cards"][card]["value"]
        if value is None:
            done.append(f"{card}: incomplete ({', '.join(rec['cards'][card]['incomplete'])}), no point")
            continue
        before = text
        # why: R65: the last scripted point, not a one-off adjustment after it, sets the rubric and the floor
        last = adjust.last_scripted(points_of(text, card))
        # why: a rescale follows a rubric change only; a lower run under the card's own rubric is a drop (review #2579)
        if (last.get("provenance") or {}).get("rubric") == rec["provenance"]["rubric"]:
            done.append(f"{card}: its last point is already under rubric {rec['provenance']['rubric']}, no rescale")
            continue
        # why: R64: the rubric never takes a card under the floor its last point earned; the gap goes in the rubric
        # why: review #2585: a lift is exactly the gap to the floor, so a mistyped or stale one is refused too
        floor = report_cards_page.cutoff(last["value"], 10)
        raw = rec["cards"][card].get("raw", value)
        need = max(math.ceil(round((floor - raw) * 1000, 6)) / 1000, 0.0)
        if abs((value - raw) - need) > 1e-6:
            done.append(f"{card} {round(value, 3)}: its floor is {floor}; set [options.lift] {card} = {need}")
            continue
        text, factor = rescaled(text, card, value, rec["provenance"]["rubric"])
        # why: a card the new rubric leaves at or above its series high takes its point unscaled, as record would
        if factor is None and round(value, 3) <= adjust.scripted_high(points_of(before, card)):
            done.append(f"{card} {round(value, 3)}: equal to its series high, no point")
            continue
        point = {"date": date.today().isoformat(), "value": round(value, 3), "label": label, "method": "v2",
                 "provenance": dict(rec["provenance"])}  # fmt: skip
        text = append(text, card, point)
        done.append(f"{card} {point['value']}: " + ("above its series high, not scaled" if factor is None
                                                     else f"earlier points scaled by {factor:.6f}"))  # fmt: skip
    if text != SCORES.read_text(encoding="utf-8"):
        SCORES.write_text(text, encoding="utf-8")
        keep(got, RUBRIC, rec["provenance"], KEPT, on_main=on_main)
        tables.refresh(SCORES, scored_for, recent_for)
    return done


def adjusted(ask: adjust.Ask, scores: Path | None = None) -> str:
    # why: R65: the one hand path into scores.json; record, rescale and the gate never take the point as a baseline
    scores = scores or SCORES
    text = scores.read_text(encoding="utf-8")
    point = adjust.adjustment(points_of(text, ask.card), ask)
    scores.write_text(append(text, ask.card, point), encoding="utf-8")
    adj = point["adjusted"]
    return (f"{ask.card} {point['value']}: adjusted from {adj['from']} by {adj['by']} under rubric {adj['rubric']} "
            f"({adj['reason']}); a one-off, no later record or rescale reads it")  # fmt: skip


def fallen(
    card: str, last: Mapping[str, Any], got: Mapping[str, Any], rubric: Mapping[str, Any]
) -> tuple[str, ...] | None:
    # why: both sides scored by today's rubric, so a measure counts as fallen only when its own table score fell
    prov = last.get("provenance") or {}
    if last.get("method") != "v2" or "scaled" in last:
        return None
    try:
        base = json.loads((KEPT / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        before, now = ({k: round(v, 3) for a in score(flat(m), rubric)[card]["areas"] for k, v in a["parts"].items()}
                       for m in (base, got))  # fmt: skip
    except (KeyError, OSError, ValueError):
        return None
    return tuple(sorted(k for k, v in now.items() if k in before and v < before[k]))


@dataclass(frozen=True)
class Recorded:
    points: list[str]
    drops: list[ratchet.Drop]


def record_points(
    got: Mapping[str, Any], cards: Mapping[str, Any], prov: Mapping[str, str], label: str, today: date | None = None
) -> Recorded:
    # why: owner ruling: a point only on improvement; a drop is recorded only once decided (report_cards_ratchet)
    today = today or date.today()
    text = SCORES.read_text(encoding="utf-8")
    # why: R65: an adjustment is a one-off; the ratchet compares with the last scripted point, never with it
    last = {c["id"]: adjust.last_scripted(c["scores"]) for c in json.loads(text)["categories"]}
    rubric, _ = load(RUBRIC)
    seen_path = OUT / "drops-seen.json"
    seen = ratchet.read_seen(seen_path)
    ledger = ratchet.Ledger(ratchet.read_rows(KEPT / "drops.csv"), today, dict(seen))
    done, rows, drops = [], [], []
    for card, c in cards.items():
        if c["value"] is None:
            continue
        fell = fallen(card, last[card], got, rubric) if round(c["value"], 3) < last[card]["value"] else ()
        # why: owner ruling: a UX drop counts as caused by code, so the 7-day rule never records one
        code = (
            card == "ux" or not fell or any(k in got["measures"].get("tree", {}) or k.startswith("ux_") for k in fell)
        )
        revoked = m2.REVOKES in (fell or ())
        verdict = ratchet.decide(ratchet.Measured(card, c["value"], fell, code, revoked), last[card], ledger, label)
        if isinstance(verdict, ratchet.Drop):
            drops.append(verdict)
        elif verdict is not None:
            point = {"date": today.isoformat(), "value": verdict.value, "label": verdict.label, "method": "v2",
                     "provenance": dict(prov)}  # fmt: skip
            text = append(text, card, point)
            rows += [verdict.row] if verdict.row else []
            done.append(f"{card} {point['value']}")
    if done:
        SCORES.write_text(text, encoding="utf-8")
        ratchet.append_rows(KEPT / "drops.csv", rows)
    # why: first-seen days are kept for the drops still open and for cards not scored this run
    kept_seen = {
        k: v for k, v in ledger.seen.items() if k.split(" ")[0] not in cards or cards[k.split(" ")[0]]["value"] is None
    }
    ratchet.write_seen(seen_path, kept_seen | {f"{d.card} {d.baseline}": d.seen for d in drops})
    return Recorded(done, drops)


def unscaled(s: Mapping[str, Any], where: str, kept: Path = KEPT) -> tuple[float | None, str | None]:
    if "scaled" not in s:
        return s["value"], None
    try:
        factor, was = float(s["scaled"]["factor"]), float(s["scaled"]["from"])
    except (KeyError, TypeError, ValueError) as err:
        return None, f"{where}: scaled needs a factor and a from value: {err}"
    # why: a rescale names the rubric that caused it (D1213-d0cd A), and that rubric must be kept
    by = s["scaled"].get("rubric")
    if by and not (kept / "rubrics" / f"{by}.toml").is_file():
        return None, f"{where}: scaled for rubric {by}, which is not kept under {kept / 'rubrics'}"
    if round(was * factor, 3) != s["value"]:
        return None, f"{where}: stored {s['value']}, scaled from {was} by {factor} gives {round(was * factor, 3)}"
    return was, None


def verify(
    scores: Mapping[str, Any],
    kept: Path = KEPT,
    history: Mapping[str, Sequence[tuple[str, float]]] | None = None,
) -> list[str]:
    problems: list[str] = []
    left = adjust.history_left(history)
    for cat in scores.get("categories", []):
        for i, s in enumerate(cat["scores"]):
            where = f"{cat['id']} {s.get('date')}"
            # why: a point scored under an earlier rubric is rescaled to the new one (Website UX, ux-1 to ux-2)
            was, problem = unscaled(s, where, kept)
            if problem:
                problems.append(problem)
                continue
            # why: R65: a point comes from a script, is a recorded one-off adjustment or is pinned history
            problems += adjust.untraced(adjust.Seen(cat["id"], s, float(was or 0.0), cat["scores"][:i]), kept, left)
            if s.get("method") != "v2":
                continue
            prov = s.get("provenance") or {}
            try:
                got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
                rubric, digest = load(kept / "rubrics" / f"{prov['rubric']}.toml")
            except (KeyError, OSError, ValueError) as err:
                problems.append(f"{where}: no measures or rubric kept for {prov}: {err}")
                continue
            if provenance(got, digest) != prov:
                problems.append(f"{where}: the kept measures or rubric do not match the provenance {prov}")
                continue
            card = score(flat(got), rubric).get(cat["id"])
            if card is None:
                problems.append(f"{where}: {cat['id']} is not one of the v2 cards {CARDS}")
                continue
            # why: a point recorded under a rubric with [options.lift] (R64, before D1221-e3ce) was scored with it added
            value = None if card["value"] is None else min(card["value"] + lift(rubric, cat["id"]), 10.0)
            if value is None or round(value, 3) != was:
                problems.append(f"{where}: stored {was}, the kept measures and rubric give {value}")
            if "rebaseline" in s:
                problems += rebaselined_from(cat["id"], s, where, kept)
    return problems


def rebaselined_from(card: str, s: Mapping[str, Any], where: str, kept: Path) -> list[str]:
    # why: a rebaseline (a measure's method changed) keeps the value first recorded; its own kept files must give it
    old = s["rebaseline"]
    try:
        prov = old["provenance"]
        got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        rubric, digest = load(kept / "rubrics" / f"{prov['rubric']}.toml")
        value = score(flat(got), rubric)[card]["value"]
    except (KeyError, OSError, TypeError, ValueError) as err:
        return [f"{where}: rebaseline needs from and the provenance it was first scored with: {err}"]
    if provenance(got, digest) != prov:
        return [f"{where}: the rebaseline's kept measures or rubric do not match {prov}"]
    if not old.get("method"):
        return [f"{where}: rebaseline names no method"]
    if value is None or round(value, 3) != old.get("from"):
        return [f"{where}: rebaselined from {old.get('from')}, its first measures and rubric give {value}"]
    return []


def scored_for(card: str, kept: Path = KEPT) -> Any:
    def scored(point: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, Any]]:
        prov = point["provenance"]
        got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        rubric, _ = load(kept / "rubrics" / f"{prov['rubric']}.toml")
        measures = flat(got)
        return measures, score(measures, rubric)[card]

    return scored


def recent_for(kept: Path = KEPT) -> Any:
    def recent_of(point: Mapping[str, Any]) -> Mapping[str, Any]:
        prov = point["provenance"]
        got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        return got.get("recent") or {}

    return recent_of


def shared_areas(card: str, before: Mapping[str, Any], now: Mapping[str, Any], kept: Path = KEPT) -> dict[str, Any]:
    # why: both points scored by the newer rubric, areas measured in full on both sides only: a rubric change is no slip
    rubric, _ = load(kept / "rubrics" / f"{now['provenance']['rubric']}.toml")
    sides = []
    for point in (before, now):
        prov = point["provenance"]
        got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        areas = score(flat(got), rubric)[card]["areas"]
        sides.append({a["area"]: a["score"] for a in areas if a["score"] is not None and not a["not_measured"]})
    names = sorted(sides[0].keys() & sides[1].keys())
    weight = weights(rubric, card)
    mean = [round(weighted_mean({n: s[n] for n in names}, weight), 3) if names else None for s in sides]
    return {"areas": names, "before": mean[0], "now": mean[1]}


def show(cards: Mapping[str, Any]) -> None:
    for card, c in cards.items():
        value = "-" if c["value"] is None else f"{c['value']:.3f}"
        print(f"{card}: {c['letter']} {value}")
        for a in c["areas"]:
            s = "n/a" if a["score"] is None else f"{a['score']:.2f}"
            parts = ", ".join(f"{k} {v:.1f}" for k, v in a["parts"].items())
            print(
                f"  {a['area']}: {s} ({parts}){' not measured: ' + ', '.join(a['not_measured']) if a['not_measured'] else ''}"
            )


def file_grades(root: Path) -> dict[str, tuple[float, dict[str, float]]]:
    rubric = cc.load_rubric()
    meas = cc.commit_files(root, "HEAD", cc.ruff_binary(root))
    seen = cc.stems_seen(meas)
    return {
        p: (cc.file_grade(p, m, seen, rubric), cc.file_penalties(p, m, seen, rubric))
        for p, m in meas.items()
        if cc.is_graded(p, rubric)
    }


def handcheck() -> None:
    grades = file_grades(ROOT)
    month = date.today().strftime("%Y-%m")
    print(f"Monthly hand check, {month}: grade each file by hand on the 0-4 scale, then compare with the grader's.")
    for path, grade in cadence.hand_sample({p: g for p, (g, _) in grades.items()}, month):
        pen = {k: round(v, 2) for k, v in grades[path][1].items() if v > 0}
        print(f"  {grade:.2f}  {path}  {pen or 'no penalties'}")
    print("Then look at a few UX pages on a real phone. Add a row to " + cadence.HAND_LOG + " ("
          + ",".join(cadence.HAND_COLUMNS) + "); a disagreement changes the rubric, never a score.")  # fmt: skip


def measured(args: argparse.Namespace) -> dict[str, Any]:
    rubric, rubric_hash = load()
    if args.command == "score" or (args.command == "rescale" and args.file):
        got = json.loads(Path(args.file).read_text(encoding="utf-8"))
    else:
        got = measure(args, rubric)
    cards = score(flat(got), rubric)
    rec = {**got, "provenance": provenance(got, rubric_hash), "cards": cards}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"v2-{rec['provenance']['commit']}-{rec['provenance']['measures']}.json"
    path.write_text(json.dumps(rec, indent=1, sort_keys=True), encoding="utf-8")
    show(cards)
    print(f"wrote {path}; provenance {rec['provenance']}")
    return rec


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "command",
        choices=(
            "measure",
            "score",
            "record",
            "rescale",
            "verify",
            "tables",
            "daily",
            "handcheck",
            "rubric",
            "kept",
            "breakdown",
            "adjust",
        ),  # fmt: skip
        help="kept: score the kept measures files given as JSON on stdin (report_cards_cadence.score_kept); "
        "breakdown: each {card, measures, rubric} on stdin as its areas and measures (factory/status/cards_detail.py); "
        "rescale: after a rubric change lowers a --card, scale its earlier points so the new point is the high; "
        "adjust: a one-off point set by hand for one --card, --to or --by, with --reason (R65); no later run reads it",
    )
    ap.add_argument("--to", type=float, help="adjust: the card's value")
    ap.add_argument("--by", type=float, help="adjust: added to the card's last scripted value")
    ap.add_argument("--reason", help="adjust: why (a new rubric, a wrong finding), kept with the point")
    ap.add_argument("--label", help="record: what changed, for the score's label")
    ap.add_argument(
        "--daily", action="store_true", help="record: the scheduled daily run, the one run that records a drop (R62)"
    )
    ap.add_argument("file", nargs="?")
    ap.add_argument("--skip-window", action="store_true")
    ap.add_argument("--skip-machine", action="store_true")
    ap.add_argument("--result", help="record: write the cards, the points recorded and the drops here as JSON")
    ap.add_argument(
        "--ux-file",
        help="score UX from this make ux-measure result (the path its last line names), not the newest in the cache; "
        "a missing file, a --pages run or another rubric's run stops the command",
    )
    ap.add_argument(
        "--card", action="append", choices=CARDS, help="record: add points to this card only (repeat for more)"
    )
    return ap


def score_kept(items: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    # why: R62: each item is a kept measures file with the rubric text its point names; a card with a measure
    # why: missing scores None (a partial run), so it never clears a drop (report_cards_cadence.beaten)
    out = {}
    for item in items:
        scored = score(flat(item["measures"]), tomllib.loads(item["rubric"]))
        cards = {c: (None if s["incomplete"] else s["value"]) for c, s in scored.items()}
        kept = item["measures"]
        out[item["path"]] = {
            "commit": str(kept.get("commit") or ""),
            "cards": cards,
            "on_main": kept.get("on_main") is True,
        }
    return out


def breakdown_kept(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any] | None]:
    # why: the status portal's build (factory/status/cards_detail.py) runs this once for every card's latest point
    return [breakdown(i["card"], i["measures"], tomllib.loads(i["rubric"])) for i in items]


def check_args(ap: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.command in ("record", "rescale") and not args.label:
        ap.error(f"{args.command} needs --label")
    if args.command == "rescale" and not args.card:
        ap.error("rescale needs --card")
    if args.ux_file and args.skip_machine:
        ap.error("--ux-file is a machine measure; drop --skip-machine")


def in_main_checkout(root: Path = ROOT) -> bool:
    # why: main_checkout answers root itself when git cannot say, so a tree it cannot place counts as main (fails closed)
    return main_checkout(root).resolve() == root.resolve()


def adjust_command(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if len(args.card or ()) != 1:
        ap.error("adjust needs one --card")
    # why: review of R65: an adjustment ships in a PR like any change; the main checkout is read-only
    if in_main_checkout():
        print(
            "report_cards_v2: adjust: run it in a worktree (make wt TOPIC=...), not the main checkout", file=sys.stderr
        )
        return 2
    ask = adjust.Ask(args.card[0], args.reason or "", args.label or f"adjusted: {args.reason}", date.today(),
                     args.to, args.by)  # fmt: skip
    try:
        print(adjusted(ask))
    except adjust.AdjustError as err:
        print(f"report_cards_v2: adjust: {err}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    if args.command == "verify":
        problems = verify(json.loads(SCORES.read_text(encoding="utf-8")))
        print("\n".join(problems) or "v2 scores: each one matches its kept measures and rubric")
        return 1 if problems else 0
    if args.command == "tables":
        done = tables.refresh(SCORES, scored_for, recent_for)
        print("area tables rebuilt: " + (", ".join(done) or "none changed"))
        return 0
    plain = {
        "handcheck": handcheck,
        "breakdown": lambda: print(json.dumps(breakdown_kept(json.loads(sys.stdin.read())))),
        "kept": lambda: print(json.dumps(score_kept(json.loads(sys.stdin.read())))),
    }
    if args.command in plain:
        plain[args.command]()
        return 0
    if args.command == "rubric":
        wrote = keep_rubric()
        print(f"kept the rubric as {wrote.relative_to(ROOT)}" if wrote else "the rubric is kept under its hash")
        return 0
    if args.command == "daily":
        flags = [f for f, on in (("--skip-window", args.skip_window), ("--skip-machine", args.skip_machine)) if on]
        print(cadence.daily(OUT, lambda: cadence.measure_and_ship(ROOT, OUT, flags)))
        return 0
    if args.command == "adjust":
        return adjust_command(ap, args)
    check_args(ap, args)
    try:
        rec = measured(args)
    except UxFileError as err:
        print(f"report_cards_v2: --ux-file {err}", file=sys.stderr)
        return 2
    if args.command == "record":
        record(rec, args.label, Path(args.result) if args.result else None, args.card or (), args.daily)
    if args.command == "rescale":
        print("\n".join(rescale(rec, args.label, args.card)))
    return 0


def record(
    rec: Mapping[str, Any], label: str, result: Path | None, only: Sequence[str] = (), daily: bool = False
) -> None:
    got = {k: rec[k] for k in ("commit", "window", "measures", "recent") if k in rec}
    # why: a rescore records only the cards it measured; the others keep their points (lane F2 review)
    cards = {c: v for c, v in rec["cards"].items() if not only or c in only}
    # why: R62: the tree is checked before record_points writes scores.json into it, so its own point is not a change
    off = cadence.off_main(ROOT, str(rec["provenance"].get("commit") or ""))
    # why: R62: a run during work below its day value (or, with none, its last point) records nothing (cadence.held)
    held = {} if daily else cadence.held(OUT, cards, cadence.below_point(SCORES, cards))
    done = record_points(got, {c: v for c, v in cards.items() if c not in held}, rec["provenance"], label)
    if done.points:
        keep(got, RUBRIC, rec["provenance"], KEPT, on_main=off is None)
        tables.refresh(SCORES, scored_for, recent_for)
    print("recorded in scores.json: " + (", ".join(done.points) or "no point (none complete, or none higher)"))
    drops = [asdict(d) for d in done.drops]
    for d in drops:
        print(ratchet.drop_line(d))
    short = {c: {k: v.get(k) for k in ("value", "letter", "incomplete")} for c, v in cards.items()}
    body = {"provenance": rec["provenance"], "cards": short, "points": done.points, "drops": drops}
    if result:
        result.write_text(json.dumps(body, indent=1, sort_keys=True), encoding="utf-8")
    # why: R62: a same-day re-measure on main updates orient's drop line and the portal headline before the 00:10 run
    print(cadence.refresh(OUT, body, off, hold=held))


if __name__ == "__main__":
    sys.exit(main())
