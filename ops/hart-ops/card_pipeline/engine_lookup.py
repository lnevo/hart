"""Engine roster helpers for locomotive card descriptions."""

from __future__ import annotations

import dataclasses
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations  # noqa: E402
from locos import ops_id  # noqa: E402

LOCOS_CSV = operations.LOCOS_CSV  # the loco master (ADR-039): maker, model and length of every loco card


class EngineRecord(TypedDict, total=False):
    """One locomotive as the card description reads it, from a row of locos.csv."""

    engine_roster_id: str
    roster_road: str
    road_number: str
    engine_type: str
    model: str
    length_ft: str
    manufacturer: str


# (roster road, road number), the key of an engine table.
EngineKey = tuple[str, str]

# The roads and models the cards name: ops/hart-ops/data/roads.csv and loco_models.csv (hartops.operations).
_ROADS = operations.read_roads()
ROAD_DISPLAY: dict[str, str] = _ROADS.display  # JMRI roster road code -> the marks a card shows
ENGINE_ROAD_ALIASES: dict[str, str] = _ROADS.engine_aliases  # a loco row's road spelling -> the roster road code
MODEL_MANUFACTURER: dict[str, str] = operations.read_loco_models()  # model -> builder (EMD, GE, ALCO), in file order


def manufacturer_for_model(model: str) -> str:
    """The maker of a model (EMD, GE, ALCO), by the table, then a part match, then the model's prefix; else blank."""
    model = model.strip()
    if not model:
        return ""
    if model in MODEL_MANUFACTURER:
        return MODEL_MANUFACTURER[model]
    upper = model.upper()
    for key, mfr in MODEL_MANUFACTURER.items():
        if key.upper() in upper or upper in key.upper():
            return mfr
    if model.startswith(("GP", "SW", "NW", "F", "SD", "E")):
        return "EMD"
    if model.startswith(("U", "B23", "ES", "C", "AC")):
        return "GE"
    return ""


def engine_record(row: Mapping[str, str]) -> EngineRecord:
    """The engine record of a locos.csv row: its maker is the mfg column, else the model's (manufacturer_for_model)."""
    road, number, model = row["road_name"], row["road_number"], row.get("model", "")
    return {
        "engine_roster_id": ops_id(road, number),
        "roster_road": road,
        "road_number": number,
        "engine_type": row.get("loco_type", ""),
        "model": model,
        "length_ft": row.get("length_ft", ""),
        "manufacturer": row.get("mfg") or manufacturer_for_model(model),
    }


def load_engine_roster(path: Path = LOCOS_CSV) -> tuple[dict[str, EngineRecord], dict[EngineKey, EngineRecord]]:
    """The locos of locos.csv by Operations Pro id (BO2235) and by (road, number)."""
    by_id: dict[str, EngineRecord] = {}
    by_key: dict[EngineKey, EngineRecord] = {}
    for loco in operations.read_locos(path).values():
        rec = engine_record(dataclasses.asdict(loco))
        by_id[rec["engine_roster_id"]] = rec
        by_key[(rec["roster_road"], rec["road_number"])] = rec
    return by_id, by_key


def match_engine(row: Mapping[str, str], by_key: Mapping[EngineKey, EngineRecord]) -> EngineRecord | None:
    """The engine a repository row names by its marks (or road name) and number, the road spelled as roads.csv allows."""
    marks = (row.get("reporting_marks") or row.get("road_name") or "").strip()
    number = (row.get("road_number") or "").strip()
    if not number:
        return None
    norm_marks = re.sub(r"[^A-Z0-9&]", "", marks.upper())
    candidates = [norm_marks, marks.upper()]
    alias = ENGINE_ROAD_ALIASES.get(marks.upper()) or ENGINE_ROAD_ALIASES.get(norm_marks)
    if alias:
        candidates.append(alias)
    for road in candidates:
        hit = by_key.get((road, number))
        if hit:
            return hit
    return None


def is_locomotive_row(row: Mapping[str, str]) -> bool:
    ctype = (row.get("car_type") or "").strip().lower()
    return ctype in ("locomotive", "diesel", "engine", "switcher", "electric")


def build_locomotive_description(engine: EngineRecord | None, row: Mapping[str, str] | None = None) -> str:
    """Maker · model · length, from the engine record, else from the row's notes and roster length."""
    if engine:
        mfr = engine.get("manufacturer") or manufacturer_for_model(engine.get("model", ""))
        model = engine.get("model", "")
        length = engine.get("length_ft", "")
    elif row:
        mfr = ""
        model = ""
        length = row.get("roster_length_ft", "")
        notes = row.get("notes", "")
        m = re.search(r"\b(GP\d+|SW\d+|B23-7|ES44AH|NW2|U\d+B)\b", notes, re.I)
        if m:
            model = m.group(1).upper() if m.group(1).upper().startswith("B") else m.group(1)
            if model.lower() == "gp-38":
                model = "GP38"
            mfr = manufacturer_for_model(model)
    else:
        return ""

    parts: list[str] = []
    if mfr:
        parts.append(mfr)
    if model:
        parts.append(model)
    if length:
        parts.append(f"{length}'")
    return " · ".join(parts)
