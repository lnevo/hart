#!/usr/bin/env python3
"""Report cards scored by script alone, with how each score was made: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/audit")

import report_cards as rc  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
RUBRIC = ROOT / "tools/agent/report_cards_v2.toml"
CONTENT = ROOT / "tools/agent/ux_content_answers.csv"
OUT = Path.home() / ".cache/hart/report-cards"
CARDS = ("project", "code", "data", "ux", "ax")


def load(path: Path = RUBRIC) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    return tomllib.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()[:12]


def table_score(x: float, points: list[list[float]]) -> float:
    return min(max(rc.interp(x, points, flat_start=False), 0.0), 10.0)


def score(measures: Mapping[str, float], rubric: Mapping[str, Any]) -> dict[str, Any]:
    cards = {}
    for card in CARDS:
        areas = []
        for area, spec in rubric.get(card, {}).items():
            parts = {k: table_score(measures[k], v) for k, v in spec.items() if k in measures}
            missing = sorted(k for k in spec if k not in measures)
            value = sum(parts.values()) / len(parts) if parts else None
            areas.append({"area": area, "score": value, "parts": parts, "not_measured": missing})
        scored = [a["score"] for a in areas if a["score"] is not None]
        # why: a measure that did not run must not lift the card by leaving its area out of the mean
        incomplete = sorted(k for a in areas for k in a["not_measured"])
        value = sum(scored) / len(scored) if scored and not incomplete else None
        letter = rc.report_cards_page.letter(value, 10) if value is not None else "incomplete"
        cards[card] = {"value": value, "letter": letter, "areas": areas, "incomplete": incomplete}
    return cards


def measure(args: argparse.Namespace, rubric: Mapping[str, Any]) -> dict[str, Any]:
    commit = m2.run(["git", "rev-parse", "HEAD"], ROOT).strip()
    since = date.today() - timedelta(days=int(rubric["options"]["window_days"]) - 1)
    tree: dict[str, float] = {
        "broken_md_links": m2.broken_md_links(ROOT),
        "stale_project_pages": m2.stale_project_pages(ROOT),
        **m2.rulings(ROOT),
        **m2.instructions(ROOT),
        **m2.code(ROOT, commit),
        "tested_share": m2.tested_share(ROOT),
        **m2.data(ROOT, ROOT / "ops/hart-ops/.venv/bin/python"),
    }
    left_out = rubric["options"]["spreadsheet_readers_left_out"]
    tree["spreadsheet_readers"] -= sum(1 for p in left_out if (ROOT / p).is_file())
    window: dict[str, float] = {}
    if not args.skip_window:
        window = {**m2.ci(ROOT), **m2.merges(ROOT, int(rubric["options"]["window_days"])), **m2.outcomes(ROOT, since)}
    machine = {} if args.skip_machine else {**m2.machine(ROOT), **m2.ux(Path.home() / ".cache/hart/ux-measure")}
    answers = m2.content(Path(args.content)) if args.content else m2.content(CONTENT)
    return {
        "commit": commit,
        "window": {"since": since.isoformat(), "until": date.today().isoformat()} if window else None,
        "measures": {"tree": tree, "window": window, "machine": {**machine, **answers}},
    }


def flat(got: Mapping[str, Any]) -> dict[str, float]:
    return {k: float(v) for part in got["measures"].values() for k, v in part.items()}


def provenance(got: Mapping[str, Any], rubric_hash: str) -> dict[str, str]:
    body = json.dumps(got["measures"], sort_keys=True).encode()
    return {"commit": got["commit"][:12], "rubric": rubric_hash, "measures": hashlib.sha256(body).hexdigest()[:12]}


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("measure", "score"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--skip-window", action="store_true")
    ap.add_argument("--skip-machine", action="store_true")
    ap.add_argument("--content")
    args = ap.parse_args(argv)
    rubric, rubric_hash = load()
    if args.command == "score":
        got = json.loads(Path(args.file).read_text(encoding="utf-8"))
    else:
        got = measure(args, rubric)
    cards = score(flat(got), rubric)
    record = {**got, "provenance": provenance(got, rubric_hash), "cards": cards}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"v2-{record['provenance']['commit']}-{record['provenance']['measures']}.json"
    path.write_text(json.dumps(record, indent=1, sort_keys=True), encoding="utf-8")
    show(cards)
    print(f"wrote {path}; provenance {record['provenance']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
