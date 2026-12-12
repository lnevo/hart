"""Read the lettering on a light-box car photo and match it to the roster.

``bin/cars`` intake calls ``ocr_lettering``, ``load_roster`` and the road-mark finders here.
The batch run that wrote ``image_metadata.csv`` from ``Images/`` is gone; ``car_repo.write_rows`` is the writer.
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

import numpy as np  # noqa: E402
import pytesseract  # noqa: E402
from PIL import Image, ImageFilter, ImageOps  # noqa: E402

from car_paths import DATA  # noqa: E402
from road_names import ROAD_ALIASES, norm_text  # noqa: E402

ROSTER_XML = DATA / "OperationsCarRoster.xml"

WEIGHT_LABELS = re.compile(
    r"(CAPY|LD\s*LMT|LT\s*WT|LY\s*WT|LIGHT\s*WT|LOAD\s*LIMIT|CU\s*FT|CUFT|CAPACITY)\s*",
    re.I,
)

INVALID_MARKS = {
    "LT",
    "WT",
    "LTWT",
    "LYWT",
    "LD",
    "LMT",
    "LDLMT",
    "CAPY",
    "NEW",
    "BLT",
    "WI",
    "LR",
    "MJ",
    "LIKE",
    "LIGHT",
    "LOAD",
    "LRWT",
    "LY",
    "LO",
    "EXW",
    "EW",
}


class RosterCar(TypedDict):
    """One car of OperationsCarRoster.xml, under the image_metadata.csv column names."""

    roster_id: str
    roster_road: str
    road_number: str
    car_type: str
    roster_length_ft: str
    roster_weight_oz: str
    roster_weight_tons: str


def _is_weight_context(text: str, number: str) -> bool:
    for m in re.finditer(re.escape(number), text):
        start = max(0, m.start() - 35)
        snippet = text[start : m.end() + 5]
        if WEIGHT_LABELS.search(snippet):
            return True
    return False


def _valid_marks(marks: str) -> bool:
    mk = norm_text(marks)
    return bool(mk) and mk not in INVALID_MARKS and not any(bad in mk for bad in ("LTWT", "LDLMT", "LIGHT", "LOAD"))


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


def _ocr_band(img: Image.Image, bbox: tuple[int, int, int, int]) -> tuple[str, Image.Image]:
    """OCR the car-side band; return text and the upscaled OCR zoom image."""
    x0, y0, x1, y1 = bbox
    W, H = img.size
    pad_x = int(0.06 * (x1 - x0))
    pad_y = int(0.10 * (y1 - y0))
    rx0 = max(0, x0 - pad_x)
    ry0 = max(0, y0 - pad_y)
    rx1 = min(W, x1 + pad_x)
    ry1 = min(H, y1 + pad_y)
    band = img.crop((rx0, ry0, rx1, ry1))
    band = ImageOps.grayscale(band)
    band = band.point(lambda p: 255 if p > 175 else (0 if p < 110 else p))
    zoom = band.resize((band.width * 3, band.height * 3), Image.LANCZOS)

    # Reporting marks sit on the left third — OCR that band separately too.
    split = max(1, int(band.width * 0.42))
    left = band.crop((0, 0, split, band.height))
    left_zoom = left.resize((left.width * 4, left.height * 4), Image.LANCZOS)
    left_text = pytesseract.image_to_string(left_zoom, config="--psm 6")

    text = pytesseract.image_to_string(zoom, config="--psm 6")
    text = f"{left_text} {text}"
    text = text.upper()
    text = re.sub(r"\s+", " ", text).strip()
    return text, zoom


def _ocr_mask(window: Image.Image, scale: float) -> str:
    """Read stencilled lettering as solid black on white, from its colour not its tone.

    Gold-on-silver lettering has almost no brightness contrast, so plain OCR reads
    noise. The red-minus-blue difference isolates it cleanly.
    """
    a = np.asarray(window.convert("RGB")).astype(int)
    diff = a[..., 0] - a[..., 2]
    thr = max(15.0, float(np.percentile(diff, 97)) * scale)
    img = Image.fromarray(np.where(diff > thr, 0, 255).astype("uint8"))
    img = img.filter(ImageFilter.MedianFilter(3))
    img = ImageOps.expand(img.resize((img.width * 2, img.height * 2)), border=30, fill=255)
    return pytesseract.image_to_string(img, config="--psm 6")


def _digits(text: str) -> str:
    table = str.maketrans("OQDIlSB", "0001158")
    return re.sub(r"\D", "", text.upper().translate(table))


def ocr_lettering(crop: Image.Image) -> dict[str, str]:
    """Read reporting marks, road number and weights from a finished car crop.

    Looks at the left-centre of the car side, where the big lettering sits on the
    cars this was tuned on. Returns only what it read; an empty dict means no luck.
    """
    W, H = crop.size
    out: dict[str, str] = {}
    window = crop.crop((int(W * 0.15), int(H * 0.24), int(W * 0.42), int(H * 0.62)))
    for scale in (0.45, 0.35, 0.28):
        lines = [ln.strip() for ln in _ocr_mask(window, scale).upper().split("\n") if ln.strip()]
        for i, line in enumerate(lines[:-1]):
            marks = re.sub(r"[^A-Z]", "", line)
            number = _digits(lines[i + 1])
            if 3 <= len(marks) <= 5 and len(number) >= 4:
                out.update(reporting_marks=marks, road_number=number, ocr_text=" ".join(lines))
                break
        if out:
            break
    blue = ImageOps.autocontrast(crop.convert("RGB").split()[2], cutoff=1)
    wt = blue.crop((int(W * 0.22), int(H * 0.60), int(W * 0.42), int(H * 0.84)))
    wt = wt.resize((wt.width * 3, wt.height * 3), Image.LANCZOS)
    text = pytesseract.image_to_string(wt, config="--psm 6").upper()
    m = re.search(r"LD\s*LMT\D{0,6}(\d{6})", text)
    if m:
        out["ld_lmt_lbs"] = m.group(1)
    m = re.search(r"(?:LT|LIGHT)\s*WT\D{0,6}(\d{5})", text)
    if m:
        out["lt_wt_lbs"] = m.group(1)
    return out


def _parse_markings(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    m = re.search(r"CAPY\s*([0-9,]+)", text)
    if m:
        out["capy_lbs"] = m.group(1).replace(",", "")
    m = re.search(r"LD\s*LMT\s*([0-9,]+)", text)
    if m:
        out["ld_lmt_lbs"] = m.group(1).replace(",", "")
    m = re.search(r"(?:LT|LIGHT)\s*WT\s*([0-9,]+)", text)
    if m:
        out["lt_wt_lbs"] = m.group(1).replace(",", "")
    for pat in (r"NEW\s*([0-9-]+)", r"BLT\s*([0-9-]+)", r"BUILT\s*([0-9-]+)"):
        m = re.search(pat, text)
        if m:
            out["built"] = m.group(1)
            break
    m = re.search(r"\b(LO|XM|GB|HT|F3|HTS)\b", text)
    if m:
        out["car_class"] = m.group(1)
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
        if _is_weight_context(text, num):
            continue
        if re.search(rf"(?<![0-9]){re.escape(num)}(?![0-9])", text):
            return display_marks, num
        if len(num) >= 5 and norm_text(num) in norm_text(text):
            return display_marks, num
    return "", ""


SPELLED_MARKS = (
    ("N&W", r"N\s*[&]?\s*W\s*(\d{4,6})"),
    ("KSMX", r"K\s*S\s*M\s*X?\s*(\d{2,4})"),
    ("KSMX", r"KSMX\s*(\d{2,4})"),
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
        return (marks, f"{m.group(2)}{m.group(3)}" if spaced_number else m.group(3)) if _valid_marks(marks) else None
    return (m.group(1), m.group(2)) if _valid_marks(m.group(1)) else None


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


def _match_by_number(text: str, roster: list[RosterCar], marks: str, number: str) -> tuple[RosterCar, str] | None:
    if not number or _is_weight_context(text, number):
        return None
    hits = [c for c in roster if c["road_number"] == number]
    if len(hits) == 1:
        return hits[0], "road_number"
    if len(hits) > 1 and marks and _valid_marks(marks):
        mk = norm_text(marks)
        alias = ROAD_ALIASES.get(mk) or ROAD_ALIASES.get(mk.replace("AND", ""))
        for c in hits:
            if alias and c["roster_road"] == alias:
                return c, "road_number+marks"
        return hits[0], "road_number_ambiguous"
    return None


def _match_in_text(text: str, roster: list[RosterCar], excluded: set[str]) -> tuple[RosterCar, str] | None:
    text_compact = norm_text(text)
    for car in sorted(roster, key=lambda c: len(c["road_number"]), reverse=True):
        num = car["road_number"]
        if not num or num in excluded or len(num) < 4:
            continue
        if _is_weight_context(text, num):
            continue
        if re.search(rf"(?<![0-9]){re.escape(num)}(?![0-9])", text):
            return car, "road_number_in_text"
        if len(num) >= 5 and norm_text(num) in text_compact:
            return car, "road_number_in_text"
    return None
