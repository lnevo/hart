"""What the lettering read off a car photo means for HART: the road, matched to the roster, and the stencils.

The car-cards plugin reads the lettering (``card_plugin.ocr``).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations  # noqa: E402

from card_plugin import ocr  # noqa: E402
from car_paths import DATA  # noqa: E402
from road_names import norm_text  # noqa: E402

ROSTER_XML = DATA / "OperationsCarRoster.xml"


class RosterCar(TypedDict):
    """One car of OperationsCarRoster.xml, under the image_metadata.csv column names."""

    roster_id: str
    roster_road: str
    road_number: str
    car_type: str
    roster_length_ft: str
    roster_weight_oz: str
    roster_weight_tons: str


def load_roster() -> list[RosterCar]:
    """Every car of OperationsCarRoster.xml; a missing attribute reads as ""."""
    return [
        RosterCar(
            roster_id=el.get("id", ""),
            roster_road=el.get("roadName", ""),
            road_number=el.get("roadNumber", ""),
            car_type=el.get("type", ""),
            roster_length_ft=el.get("length", ""),
            roster_weight_oz=el.get("weight", ""),
            roster_weight_tons=el.get("weightTons", ""),
        )
        for el in operations.cars(ROSTER_XML)
    ]


def read_stencil(text: str) -> dict[str, str]:
    """Weights, build date and class as the plugin reads them, and the scale test car's type."""
    out: dict[str, str] = ocr._parse_markings(text)
    if "SCALE TEST" in text:
        out["car_type"] = "Scale Test Car"
    return out


def _find_in_road_context(
    text: str,
    roster: list[RosterCar],
    road_code: str,
    display_marks: str,
    context_pat: str,
) -> tuple[str, str]:
    if not re.search(context_pat, text, re.I):
        return "", ""
    for car in sorted(
        [c for c in roster if c["roster_road"] == road_code],
        key=lambda c: len(c["road_number"]),
        reverse=True,
    ):
        num = car["road_number"]
        if not num or len(num) < 4:
            continue
        if ocr._is_weight_context(text, num):
            continue
        if re.search(rf"(?<![0-9]){re.escape(num)}(?![0-9])", text):
            return display_marks, num
        if len(num) >= 5 and norm_text(num) in norm_text(text):
            return display_marks, num
    return "", ""


SPELLED_MARKS = (
    ("N&W", r"N\s*[&]?\s*W\s*(\d{4,6})"),
    ("KSMX", r"K\s*S\s*M\s*X?\s*(\d{2,4})"),
)
LETTERING_PATTERNS = (
    r"\b(UN\s*ION|UNION|PENNSYLVANIA(?:\s*LINES)?)\s+(\d{3}\s*\d{3}|\d{4,6})\b",
    r"\b([A-Z]{1,4})\s+([A-Z]{1,2})\s+(\d{2,6})\b",
    r"\b([A-Z&]{2,6})\s+(\d{2,6})\b",
    r"\b([A-Z&]{2,4})\s+(\d{3})\s+(\d{3})\b",  # B&O 600 409
)


def _spelled_road_mark(text: str) -> tuple[str, str] | None:
    for marks, pat in SPELLED_MARKS:
        m = re.search(pat, text)
        if m:
            return marks, m.group(1)
    return None


def _road_context_mark(text: str, roster: list[RosterCar]) -> tuple[str, str] | None:
    for road_code, marks, pat in (
        ("BO", "B&O", r"BALTIMORE|B\s*&?\s*O"),
        ("PRR", "PRR", r"PENNSY|PEN\s*NSY|PRR"),
        ("SHPX", "SHPX", r"SHPX|SHIPPERS\s*CAR"),
        ("CO", "C&O", r"CHESAPEAKE|C\s*&?\s*O|CONRAIL"),
        ("CBQ", "CBQ", r"BURLING|CBQ|C\s*B\s*&?\s*Q"),
    ):
        found = _find_in_road_context(text, roster, road_code, marks, pat)
        if found[1]:
            return found
    return None


def _roster_mark_in_text(compact: str, roster: list[RosterCar]) -> tuple[str, str] | None:
    for car in sorted(roster, key=lambda c: len(c["road_number"]), reverse=True):
        num = norm_text(car["road_number"])
        if not num:
            continue
        road = car["roster_road"]
        for mark in (road, "N&W" if road == "NW" else road, "B&O" if road == "BO" else road):
            if norm_text(f"{mark}{num}") in compact:
                return mark, car["road_number"]
    return None


def _lettering_match_mark(pat: str, m: re.Match[str]) -> tuple[str, str] | None:
    if pat.startswith(r"\b(UN"):
        return "UNION", m.group(2).replace(" ", "")
    if len(m.groups()) == 3:
        marks = f"{m.group(1)} {m.group(2)}"
        spaced_number = m.group(3).isdigit() and len(m.group(2)) == 3
        return (
            (marks, f"{m.group(2)}{m.group(3)}" if spaced_number else m.group(3)) if ocr._valid_marks(marks) else None
        )
    return (m.group(1), m.group(2)) if ocr._valid_marks(m.group(1)) else None


def _lettering_pattern_mark(text: str) -> tuple[str, str] | None:
    for pat in LETTERING_PATTERNS:
        m = re.search(pat, text)
        found = _lettering_match_mark(pat, m) if m else None
        if found:
            return found
    return None


def _find_road_mark(text: str, roster: list[RosterCar]) -> tuple[str, str]:
    return (
        _spelled_road_mark(text)
        or _road_context_mark(text, roster)
        or _roster_mark_in_text(norm_text(text), roster)
        or _lettering_pattern_mark(text)
        or ("", "")
    )
