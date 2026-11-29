"""Operations Pro roster files, read: the cars, engines and trains of an Operations*Roster.xml.

    from hartlib import operations
    for car in operations.cars(operations.ROSTERS["cars"]):    # <car> elements, attributes as JMRI wrote them
        car.get("id"), car.get("roadName"), car.get("outOfService")

The repo's Operations Pro files live in jmri/layouts/hart/operations/ (ADR-015, the copy the hosts load) and, for
the car pipeline, ops/hart-ops/data/; callers name the file. Each reader returns the elements of its section in file
order (./cars/car, ./engines/engine, ./trains/train), so a <car> elsewhere in the file is never counted. A missing
file raises FileNotFoundError and a broken one ET.ParseError, both naming the file (the ParseError keeps its
code and position). Nothing here writes: the tools that change a roster keep JMRI's header and layout themselves.

The roads and models the rosters and the car pipeline name are kept by hand in ops/hart-ops/data/roads.csv and
loco_models.csv; read_roads and read_loco_models are their one reader:

    r = operations.read_roads()   # Roads: codes, display, car_aliases, engine_aliases
    r.display["NW"]               # "N&W": the marks a card shows for a roster road
    r.car_aliases["N&W"]          # "NW": a spelling read off a car photo -> the roster road
    r.engine_aliases["CONRAIL"]   # "CR": a spelling in a loco row -> the roster road
    operations.read_loco_models() # {"GP38": "EMD", ...} in file order (the card pipeline's part match reads it in order)

roads.csv has one row per roster road code (`road`, the key, as the rosters and locos.csv give it: BO, CR, CSX). `marks`
is what a card shows (B&O); empty, a card shows the code. `car_spellings` and `engine_spellings` are the spellings, `;`
between them, that the car photo matcher (process_car_images) and the loco matcher (engine_lookup) turn into the
code; a spelling may be the code itself, which the car matcher needs to accept a road as written. A spelling names
one road only. loco_models.csv maps a model (as Operations Pro names it) to its builder (`mfg`).

The other hand-kept masters of ops/hart-ops/data/ have one reader each, typed rows in file order: the car master
image_metadata.csv (read_cars; road_mismatches checks roster_road against roads.csv), the card queues car_queue.csv
and loco_queue.csv (read_car_queue, read_loco_queue: what each step was done on, and what is open), and the four STS
masters (read_sts_stations, read_sts_locations, read_sts_shipments, read_sts_jobs; read_sts_masters reads them
together and checks the codes they share). The .columns.csv beside each file is its contract: the column lists here
follow it, and its required columns are the ones a reader stops on when blank. The loco master locos.csv (read_locos)
keeps its cells as text, and read_car_rows and queue_row give the car master and a queue row as text, for the card
pipeline scripts that edit a master and write it back.
"""
from __future__ import annotations

import datetime
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from . import paths
from .errors import HartlibError

OPERATIONS_DIR = paths.REPO_ROOT / "jmri" / "layouts" / "hart" / "operations"
HART_OPS_DATA = paths.REPO_ROOT / "ops" / "hart-ops" / "data"
ROSTERS = {
    "cars": OPERATIONS_DIR / "OperationsCarRoster.xml",
    "engines": OPERATIONS_DIR / "OperationsEngineRoster.xml",
    "trains": OPERATIONS_DIR / "OperationsTrainRoster.xml",
}
SECTIONS = {"cars": "car", "engines": "engine", "trains": "train"}


def root(path: Path | str) -> ET.Element:
    """The <operations-config> element of an Operations Pro file (its DOCTYPE and stylesheet lines are skipped)."""
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as err:
        named = ET.ParseError(f"{path}: {err}")
        named.code, named.position = err.code, err.position   # where the damage is, as the parser said
        raise named from err


def section(path: Path | str, name: str) -> list[ET.Element]:
    """The elements of one section, e.g. section(path, "cars") is every ./cars/car, in file order."""
    if name not in SECTIONS:
        raise ValueError(f"no Operations Pro section {name!r}: one of {', '.join(SECTIONS)}")
    return root(path).findall(f"./{name}/{SECTIONS[name]}")


def cars(path: Path | str = ROSTERS["cars"]) -> list[ET.Element]:
    return section(path, "cars")


def engines(path: Path | str = ROSTERS["engines"]) -> list[ET.Element]:
    return section(path, "engines")


def trains(path: Path | str = ROSTERS["trains"]) -> list[ET.Element]:
    return section(path, "trains")


def ids(elements: list[ET.Element]) -> list[str]:
    """Each element's id attribute ("" for none), in order."""
    return [e.get("id", "") for e in elements]


ROADS_CSV = HART_OPS_DATA / "roads.csv"
LOCO_MODELS = HART_OPS_DATA / "loco_models.csv"
ROAD_COLUMNS = ["road", "marks", "car_spellings", "engine_spellings"]


class OpsDataError(HartlibError, ValueError):
    """A hand-kept car pipeline file (roads, loco models, the operator sheet's industries, notes and usages) cannot be
    read or is not in its shape; the message names the file, and the line for a bad row."""


@dataclass(frozen=True)
class Roads:
    codes: tuple[str, ...]                                          # every road code, in file order
    display: dict[str, str] = field(default_factory=dict)          # code -> marks, for the codes that have marks
    car_aliases: dict[str, str] = field(default_factory=dict)      # spelling -> code (process_car_images)
    engine_aliases: dict[str, str] = field(default_factory=dict)   # spelling -> code (engine_lookup)


def _rows(path: Path, required: list[str], optional: tuple[str, ...] = ()) -> list[tuple[int, dict[str, str]]]:
    """(line, row) of a CSV: the `required` columns, then `optional` and notes ("" when the header has none)."""
    from .railroad_facts import FactsError, read_rows   # here, so reading a roster loads no layout modules
    try:
        return read_rows(path, required, optional=[*optional, "notes"])
    except FactsError as exc:
        raise OpsDataError(str(exc)) from exc


def _spellings(cell: str) -> list[str]:
    return [s for s in (p.strip() for p in cell.split(";")) if s]


def read_roads(path: Path = ROADS_CSV) -> Roads:
    """The roads of roads.csv. Stops on an empty or repeated road, marks two roads show (a road with no marks shows
    its code; marks_road could not tell them apart), or a spelling given to two roads."""
    codes: list[str] = []
    display: dict[str, str] = {}
    shown: dict[str, str] = {}                                      # marks a road shows -> its code
    aliases: dict[str, dict[str, str]] = {"car_spellings": {}, "engine_spellings": {}}
    for line, row in _rows(path, ROAD_COLUMNS):
        code = row["road"]
        if not code:
            raise OpsDataError(f"{path}:{line}: road is empty")
        if code in codes:
            raise OpsDataError(f"{path}:{line}: road {code} is listed twice")
        codes.append(code)
        marks = row["marks"] or code
        if marks in shown:
            raise OpsDataError(f"{path}:{line}: marks {marks} are already road {shown[marks]}'s")
        shown[marks] = code
        if row["marks"]:
            display[code] = row["marks"]
        for col, table in aliases.items():
            for s in _spellings(row[col]):
                if s != s.upper():   # the matchers upper-case what they look up, so a lower-case spelling never matches
                    raise OpsDataError(f"{path}:{line}: {col} {s!r} must be in capitals ({s.upper()!r})")
                if table.get(s, code) != code:
                    raise OpsDataError(f"{path}:{line}: {col} {s!r} is already road {table[s]}'s")
                table[s] = code
    return Roads(tuple(codes), display, aliases["car_spellings"], aliases["engine_spellings"])


def read_loco_models(path: Path = LOCO_MODELS) -> dict[str, str]:
    """{model: builder} of loco_models.csv, in file order. Stops on an empty or repeated model or an empty builder."""
    out: dict[str, str] = {}
    for line, row in _rows(path, ["model", "mfg"]):
        if not row["model"] or not row["mfg"]:
            raise OpsDataError(f"{path}:{line}: model and mfg are needed")
        if row["model"] in out:
            raise OpsDataError(f"{path}:{line}: model {row['model']} is listed twice")
        out[row["model"]] = row["mfg"]
    return out


# ---------------------------------------------------------------- the operator sheet's industry tables

INDUSTRIES = HART_OPS_DATA / "industries.csv"
INDUSTRY_NOTES = HART_OPS_DATA / "industry_notes.csv"
INDUSTRY_HISTORY = HART_OPS_DATA / "industry_history.csv"
HISTORY_VERIFIED = ("yes", "sts only", "unverified")
SPOT_USAGES = HART_OPS_DATA / "spot_usages.csv"
INDUSTRY_NAMES = ("name", "public_name", "slug", "blurb")


@dataclass(frozen=True)
class IndustrySheet:
    """One industry of the operator sheet and the retired waybill decks (industries.csv)."""
    industry_id: str      # industries.csv's key
    sts_name: str         # the spelling STS prints, which the sheet and the waybills key it by (spot_assignments.csv's)
    sheet_order: int      # its place among the sheet's island industries
    waybill_order: int | None   # its place in the retired waybill deck; only test_industry_sheet_data.py reads it; None: no waybills (Shenango)
    logo: str             # a file in ops/hart-ops/operator_logos/
    logo_width: float     # the logo's width on the page, in inches
    name: str = ""        # the company name every output that need not match STS prints
    public_name: str = "" # the name the website shows
    slug: str = ""        # the anchor of its spot sheet on the site (crew/industries/#slug)
    blurb: str = ""       # the short public description


def _whole(path: Path, line: int, col: str, cell: str) -> int:
    if not re.fullmatch(r"[0-9]+", cell):
        raise OpsDataError(f"{path}:{line}: {col} {cell!r} is not a whole number")
    return int(cell)


def read_industry_sheet(path: Path = INDUSTRIES) -> list[IndustrySheet]:
    """The operator sheet columns of industries.csv, in file order, with its names (name, public_name, slug, blurb:
    "" when the header has none). Stops on a repeated industry_id or sts_name or a bad number."""
    out: list[IndustrySheet] = []
    cols = ["industry_id", "sts_name", "sheet_order", "waybill_order", "logo", "logo_width"]
    for line, row in _rows(path, cols, INDUSTRY_NAMES):
        if not row["industry_id"] or not row["sts_name"] or not row["logo"]:
            raise OpsDataError(f"{path}:{line}: industry_id, sts_name and logo are needed")
        if any(r.industry_id == row["industry_id"] or r.sts_name == row["sts_name"] for r in out):
            raise OpsDataError(f"{path}:{line}: {row['industry_id']} ({row['sts_name']}) is listed twice")
        width = _number(path, line, "logo_width", row["logo_width"])
        waybill = row["waybill_order"]
        for col in ("sheet_order", "waybill_order"):
            if row[col] and any(str(getattr(r, col)) == row[col] for r in out):
                raise OpsDataError(f"{path}:{line}: {col} {row[col]} is another industry's too")
        out.append(IndustrySheet(row["industry_id"], row["sts_name"],
                                 _whole(path, line, "sheet_order", row["sheet_order"]),
                                 _whole(path, line, "waybill_order", waybill) if waybill else None,
                                 row["logo"], width, *(row[c] for c in INDUSTRY_NAMES)))
    return out


def read_industry_notes(path: Path = INDUSTRY_NOTES) -> dict[str, list[str]]:
    """{industry_id: its paragraphs, by line} of industry_notes.csv. Stops on an empty text or a repeated line."""
    out: dict[str, dict[int, str]] = {}
    for line, row in _rows(path, ["industry_id", "line", "text"]):
        n = _whole(path, line, "line", row["line"])
        if not row["industry_id"] or not row["text"]:
            raise OpsDataError(f"{path}:{line}: industry_id and text are needed")
        if n in out.setdefault(row["industry_id"], {}):
            raise OpsDataError(f"{path}:{line}: {row['industry_id']} line {n} is listed twice")
        out[row["industry_id"]][n] = row["text"]
    return {k: [v[n] for n in sorted(v)] for k, v in out.items()}


@dataclass(frozen=True)
class IndustryHistory:
    """One era of an industry's history (industry_history.csv; ruling 7 of 2026-11-28)."""
    industry_id: str
    line: int
    era_from: int
    era_to: int | None    # None: to the present (an empty cell)
    owner_name: str
    text: str
    source: str
    verified: str         # one of HISTORY_VERIFIED


def read_industry_history(path: Path = INDUSTRY_HISTORY,
                          industries: Path = INDUSTRIES) -> dict[str, list[IndustryHistory]]:
    """{industry_id: its rows, by line} of industry_history.csv. Stops on an industry not in `industries`, an
    industry of `industries` with no row, a repeated line, an empty cell (era_to may be empty: to the present), a
    year that is not four digits, an era that ends before it starts, or a verified value outside HISTORY_VERIFIED.
    check_data.py holds the file to its sidecar; these rules are the ones a sidecar cannot state."""
    cols = ["industry_id", "line", "era_from", "era_to", "owner_name", "text", "source", "verified"]
    known = [row["industry_id"] for _, row in _rows(industries, ["industry_id"])]
    out: dict[str, dict[int, IndustryHistory]] = {}
    for line, row in _rows(path, cols):
        if empty := [c for c in cols if not row[c] and c != "era_to"]:
            raise OpsDataError(f"{path}:{line}: every column but era_to needs a value ({', '.join(empty)})")
        if row["industry_id"] not in known:
            raise OpsDataError(f"{path}:{line}: industry {row['industry_id']!r} is not in {industries.name}")
        for col in ("era_from", "era_to"):
            if (row[col] or col == "era_from") and not re.fullmatch(r"[0-9]{4}", row[col]):
                raise OpsDataError(f"{path}:{line}: {col} {row[col]!r} is not a four-digit year")
        start, end = int(row["era_from"]), int(row["era_to"]) if row["era_to"] else None
        if end is not None and end < start:
            raise OpsDataError(f"{path}:{line}: the era ends ({end}) before it starts ({start})")
        if row["verified"] not in HISTORY_VERIFIED:
            raise OpsDataError(f"{path}:{line}: verified {row['verified']!r} is not one of {', '.join(HISTORY_VERIFIED)}")
        n = _whole(path, line, "line", row["line"])
        if n in out.setdefault(row["industry_id"], {}):
            raise OpsDataError(f"{path}:{line}: {row['industry_id']} line {n} is listed twice")
        out[row["industry_id"]][n] = IndustryHistory(row["industry_id"], n, start, end, row["owner_name"],
                                                     row["text"], row["source"], row["verified"])
    if missing := [i for i in known if i not in out]:
        raise OpsDataError(f"{path}: no history row for {', '.join(missing)} ({industries.name})")
    return {i: [v[n] for n in sorted(v)] for i, v in out.items()}


def read_spot_usages(path: Path = SPOT_USAGES) -> dict[str, str]:
    """{usage, lower case: the label the sheet prints} of spot_usages.csv, in file order."""
    out: dict[str, str] = {}
    for line, row in _rows(path, ["usage", "label"]):
        if not row["usage"] or not row["label"]:
            raise OpsDataError(f"{path}:{line}: usage and label are needed")
        if row["usage"] != row["usage"].lower() or row["usage"] in out:
            raise OpsDataError(f"{path}:{line}: usage {row['usage']!r} must be lower case and listed once")
        out[row["usage"]] = row["label"]
    return out


# ---------------------------------------------------------------- the train master

TRAINS_CSV = HART_OPS_DATA / "trains.csv"
TRAIN_COLUMNS = ["train_symbol", "train_name", "road_name", "card_number", "on_desks"]
TRAIN_MORE = ("engine", "font", "runs_job", "opspro_name")   # "" when the header has none, unless a caller needs them


@dataclass(frozen=True)
class Train:
    """A train of trains.csv (ADR-039), the columns the train cards read."""
    symbol: str           # train_symbol, the key (R23A, D749)
    name: str             # train_name, the CATS desk name; empty on a staging train
    road: str             # road_name, the railroad that runs it (CSX, POHC, PRC, HART)
    card_number: str      # the number its train card shows; empty: it has no card of its own
    on_desks: bool
    engine: str = ""      # the lead engine's locos.csv roster_id (PRC 4678); "" for none
    font: str = ""        # the CATS label font: East, West or FONT_TRAIN
    runs_job: str = ""    # true or false, as CATS writes it
    opspro_name: str = "" # the Operations Pro name when it is not the symbol
    notes: str = ""


def read_trains(path: Path = TRAINS_CSV, need: tuple[str, ...] = ()) -> dict[str, Train]:
    """{train_symbol: Train} of trains.csv in file order. Stops on an empty or repeated symbol, an on_desks that is not
    yes or no, a train on the desks with no road_name, and a card_number given to two trains. `need`: the columns of
    TRAIN_MORE the caller needs, which the header must then hold."""
    out: dict[str, Train] = {}
    cards: dict[str, str] = {}
    for line, row in _rows(path, TRAIN_COLUMNS + [c for c in TRAIN_MORE if c in need],
                           tuple(c for c in TRAIN_MORE if c not in need)):
        symbol = row["train_symbol"]
        if not symbol:
            raise OpsDataError(f"{path}:{line}: train_symbol is empty")
        if symbol in out:
            raise OpsDataError(f"{path}:{line}: train {symbol} is listed twice")
        if row["on_desks"] not in ("yes", "no"):
            raise OpsDataError(f"{path}:{line}: on_desks {row['on_desks']!r} is not yes or no")
        if row["on_desks"] == "yes" and not row["road_name"]:
            raise OpsDataError(f"{path}:{line}: {symbol} is on the desks and has no road_name")
        card = row["card_number"]
        if card and cards.setdefault(card, symbol) != symbol:
            raise OpsDataError(f"{path}:{line}: card_number {card} is {cards[card]}'s too")
        out[symbol] = Train(symbol, row["train_name"], row["road_name"], card, row["on_desks"] == "yes",
                            *(row[c] for c in (*TRAIN_MORE, "notes")))
    return out


# ---------------------------------------------------------------- the car master and the two queues

CARS_CSV = HART_OPS_DATA / "image_metadata.csv"
CAR_QUEUE = HART_OPS_DATA / "car_queue.csv"
LOCO_QUEUE = HART_OPS_DATA / "loco_queue.csv"
# Each list is its file's columns in the order of the .columns.csv beside it; test_ops_masters holds them to it.
CAR_COLUMNS = ["source_image", "cropped_image", "ocr_zoom_image", "crop_status", "duplicate_of", "reporting_marks",
               "road_number", "full_name", "car_type", "car_class", "color", "capy_lbs", "ld_lmt_lbs", "lt_wt_lbs",
               "built", "roster_id", "roster_road", "roster_length_ft", "roster_weight_oz", "roster_weight_tons",
               "ocr_text", "match_confidence", "notes", "out_of_service"]
CAR_WHOLE = ("capy_lbs", "ld_lmt_lbs", "lt_wt_lbs")
CAR_REAL = ("roster_length_ft", "roster_weight_oz", "roster_weight_tons")
MATCH_CONFIDENCE = ("visual_review", "operations-pro", "intake", "questionnaire")
CAR_QUEUE_COLUMNS = ["roster_id", "reason", "queued", "card_built", "card_printed", "sts", "ops"]
LOCO_QUEUE_COLUMNS = ["roster_id", "queued", "published", "card_built", "card_printed", "jmri_roster", "cs105",
                      "traininfo"]
NOT_NEEDED = "n/a"   # loco_queue.csv traininfo: the step has nothing to do per loco


@dataclass(frozen=True)
class Car:
    """A row of the car master image_metadata.csv: a car photo, a roster car, or both. A blank number is None."""
    line: int
    source_image: str          # the photo; "" on a roster car with no photo yet
    cropped_image: str
    ocr_zoom_image: str
    crop_status: str           # "ok" when the photo was cropped, else ""
    duplicate_of: str
    reporting_marks: str       # as painted on the car (N&W)
    road_number: str
    full_name: str
    car_type: str              # Operations Pro's car type; Locomotive and Streetcar rows are loco photos
    car_class: str
    color: str
    capy_lbs: int | None
    ld_lmt_lbs: int | None
    lt_wt_lbs: int | None
    built: str
    roster_id: str             # roster_road + road_number (NW32800); "" on a photo with no roster car
    roster_road: str           # roads.csv's code for reporting_marks; "" with roster_id
    roster_length_ft: float | None
    roster_weight_oz: float | None
    roster_weight_tons: float | None
    ocr_text: str
    match_confidence: str      # one of MATCH_CONFIDENCE
    notes: str
    out_of_service: bool


def _number(path: Path, line: int, col: str, cell: str) -> float:
    try:
        value = float(cell)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise OpsDataError(f"{path}:{line}: {col} {cell!r} is not a number")
    return value


def _yes_no(path: Path, line: int, col: str, cell: str) -> bool:
    """yes or no; blank reads as no."""
    if cell not in ("yes", "no", ""):
        raise OpsDataError(f"{path}:{line}: {col} {cell!r} is not yes or no")
    return cell == "yes"


def _needed(path: Path, line: int, row: dict[str, str], cols: list[str]) -> None:
    empty = [c for c in cols if not row[c]]
    if empty:
        raise OpsDataError(f"{path}:{line}: {' and '.join(empty)} {'is' if len(empty) == 1 else 'are'} needed")


def read_cars(path: Path = CARS_CSV) -> list[Car]:
    """The rows of image_metadata.csv in file order. Stops on a blank reporting_marks, road_number, car_type or
    match_confidence; a crop_status other than ok or blank; a photo row (ok) with no source_image, or a row with crop_status
    blank and no roster_id; a repeated source_image or roster_id; a roster_id without a roster_road or the other way
    round, or one that is not roster_road and road_number run together; and a bad number, match_confidence or
    out_of_service. Whether roster_road is roads.csv's road for the marks is road_mismatches' question."""
    out: list[Car] = []
    seen: dict[str, dict[str, int]] = {"source_image": {}, "roster_id": {}}
    for line, row in _rows(path, CAR_COLUMNS):
        _needed(path, line, row, ["reporting_marks", "road_number", "car_type", "match_confidence"])
        if row["crop_status"] not in ("ok", ""):
            raise OpsDataError(f"{path}:{line}: crop_status {row['crop_status']!r} is not ok or blank")
        _needed(path, line, row, ["source_image"] if row["crop_status"] == "ok" else ["roster_id"])
        for col, firsts in seen.items():
            if row[col] and firsts.setdefault(row[col], line) != line:
                raise OpsDataError(f"{path}:{line}: {col} {row[col]} is on line {firsts[row[col]]} too")
        rid, road = row["roster_id"], row["roster_road"]
        if bool(rid) != bool(road):
            raise OpsDataError(f"{path}:{line}: roster_id and roster_road go together")
        if rid and rid != road + row["road_number"]:
            raise OpsDataError(f"{path}:{line}: roster_id {rid} is not roster_road {road} and road_number "
                               f"{row['road_number']} run together")
        if row["match_confidence"] not in MATCH_CONFIDENCE:
            raise OpsDataError(f"{path}:{line}: match_confidence {row['match_confidence']!r} is not one of "
                               f"{', '.join(MATCH_CONFIDENCE)}")
        whole = {c: _whole(path, line, c, row[c]) if row[c] else None for c in CAR_WHOLE}
        real = {c: _number(path, line, c, row[c]) if row[c] else None for c in CAR_REAL}
        text = {c: row[c] for c in CAR_COLUMNS if c not in CAR_WHOLE + CAR_REAL and c != "out_of_service"}
        out.append(Car(line=line, **text, **whole, **real,   # type: ignore[arg-type]
                       out_of_service=_yes_no(path, line, "out_of_service", row["out_of_service"])))
    return out


def read_car_rows(path: Path = CARS_CSV, check: bool = True) -> list[dict[str, str]]:
    """The rows of image_metadata.csv as text ({column of CAR_COLUMNS: its cell, stripped}), in file order, for a
    caller that edits rows and writes the file back. `check`: read_cars' rules hold (it stops where read_cars does);
    False for the card pipeline, whose intake writes rows those rules do not take yet (crop_status review) and must
    read them back."""
    if check:
        read_cars(path)
    return [{c: row[c] for c in CAR_COLUMNS} for _, row in _rows(path, CAR_COLUMNS)]


def marks_road(roads: Roads, marks: str) -> str:
    """roads.csv's road code for reporting marks as painted: the road whose marks they are, a road code itself, or the
    road whose car_spellings hold them (in capitals); "" for none."""
    for code in roads.codes:
        if roads.display.get(code, code) == marks:
            return code
    if marks in roads.codes:
        return marks
    return roads.car_aliases.get(marks.upper(), "")


def road_mismatches(cars: list[Car], roads: Roads) -> list[Car]:
    """The roster cars whose roster_road is not marks_road of their reporting_marks (ruling 15 of the data review),
    in file order. A road missing from roads.csv shows here too."""
    return [c for c in cars if c.roster_id and c.roster_road != marks_road(roads, c.reporting_marks)]


@dataclass(frozen=True)
class QueueItem:
    """A row of car_queue.csv or loco_queue.csv: the steps a car or loco owes and the date each was done."""
    line: int
    roster_id: str
    queued: str                # YYYY-MM-DD
    reason: str                # car_queue.csv only (new car, photo added); "" for a loco
    steps: dict[str, str]      # step column -> its date, "" while open, NOT_NEEDED for none; in column order

    @property
    def open_steps(self) -> list[str]:
        """The steps not done yet, in column order."""
        return [step for step, done in self.steps.items() if not done]


_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _is_date(cell: str) -> bool:
    """YYYY-MM-DD and a day the calendar has (not 2026-11-31)."""
    if not _DATE.fullmatch(cell):
        return False
    try:
        datetime.date.fromisoformat(cell)
    except ValueError:
        return False
    return True


def _queue(path: Path, cols: list[str], may_be_not_needed: tuple[str, ...]) -> list[QueueItem]:
    out: list[QueueItem] = []
    steps = cols[cols.index("queued") + 1:]
    for line, row in _rows(path, cols):
        _needed(path, line, row, [c for c in ("roster_id", "reason", "queued") if c in cols])
        for col in ["queued", *steps]:
            cell = row[col]
            if col in steps and (not cell or (cell == NOT_NEEDED and col in may_be_not_needed)):
                continue
            if not _is_date(cell):
                also = f" or {NOT_NEEDED}" if col in may_be_not_needed else ""
                raise OpsDataError(f"{path}:{line}: {col} {cell!r} is not a date (YYYY-MM-DD){also}")
        out.append(QueueItem(line, row["roster_id"], row["queued"], row.get("reason", ""),
                             {c: row[c] for c in steps}))
    return out


def read_car_queue(path: Path = CAR_QUEUE) -> list[QueueItem]:
    """The rows of car_queue.csv in file order. A car is queued again once its card is printed, so a roster_id may
    repeat, but only one of its rows may be without card_printed. Stops on a blank roster_id, reason or queued, and
    a date that is not YYYY-MM-DD."""
    out = _queue(path, CAR_QUEUE_COLUMNS, ())
    unprinted: dict[str, int] = {}
    for item in out:
        if not item.steps["card_printed"] and unprinted.setdefault(item.roster_id, item.line) != item.line:
            raise OpsDataError(f"{path}:{item.line}: {item.roster_id} is queued without card_printed on line "
                               f"{unprinted[item.roster_id]} too")
    return out


def read_loco_queue(path: Path = LOCO_QUEUE) -> dict[str, QueueItem]:
    """{roster_id: QueueItem} of loco_queue.csv in file order. Stops on a blank roster_id or queued, a repeated
    roster_id, and a date that is not YYYY-MM-DD (traininfo may be n/a)."""
    out: dict[str, QueueItem] = {}
    for item in _queue(path, LOCO_QUEUE_COLUMNS, ("traininfo",)):
        if item.roster_id in out:
            raise OpsDataError(f"{path}:{item.line}: {item.roster_id} is on line {out[item.roster_id].line} too")
        out[item.roster_id] = item
    return out


def queue_row(item: QueueItem, cols: list[str]) -> dict[str, str]:
    """A queue row as text again, {column of `cols`: its cell} (CAR_QUEUE_COLUMNS or LOCO_QUEUE_COLUMNS), for a caller
    that edits the queue and writes it back."""
    cells = {"roster_id": item.roster_id, "reason": item.reason, "queued": item.queued, **item.steps}
    return {c: cells[c] for c in cols}


# ---------------------------------------------------------------- the loco master

LOCOS_CSV = HART_OPS_DATA / "locos.csv"
# locos.columns.csv's columns in its order; test_ops_masters holds the list to it.
LOCO_COLUMNS = ["roster_id", "road_name", "road_number", "dcc_address", "long_address", "mfg", "model", "loco_type",
                "length_ft", "weight_tons", "hp", "decoder", "sound", "source_image", "notes"]


@dataclass(frozen=True)
class Loco:
    """A row of the loco master locos.csv. Every cell stays text as the file gives it (NWR 06 keeps its zero, a
    length of 59 stays 59): the card pipeline writes the rows back."""
    roster_id: str        # road_name, a space, road_number (CSX 2121); tools/ops/check_locos.py checks the form
    road_name: str
    road_number: str
    dcc_address: str      # whole, or ""
    long_address: str     # yes, no or ""
    mfg: str
    model: str
    loco_type: str        # Diesel, Steam or Electric
    length_ft: str        # a number, or ""
    weight_tons: str      # a number, or ""
    hp: str               # whole, or ""
    decoder: str
    sound: str            # yes, no or ""
    source_image: str
    notes: str


def read_locos(path: Path = LOCOS_CSV) -> dict[str, Loco]:
    """{roster_id: Loco} of locos.csv in file order. Stops on a blank or repeated roster_id only: a new loco's row is
    filled in over the intake, so its other cells are held by publish (ops/hart-ops/card_pipeline/locos.py) and by
    check_data.py against locos.columns.csv, not here."""
    out: dict[str, Loco] = {}
    for line, row in _rows(path, LOCO_COLUMNS):
        _needed(path, line, row, ["roster_id"])
        if row["roster_id"] in out:
            raise OpsDataError(f"{path}:{line}: roster_id {row['roster_id']} is listed twice")
        out[row["roster_id"]] = Loco(**{c: row[c] for c in LOCO_COLUMNS})
    return out


# ---------------------------------------------------------------- the STS masters (ADR-039)

STS_STATIONS = HART_OPS_DATA / "sts_stations.csv"
STS_LOCATIONS = HART_OPS_DATA / "sts_locations.csv"
STS_SHIPMENTS = HART_OPS_DATA / "sts_shipments.csv"
STS_JOBS = HART_OPS_DATA / "sts_jobs.csv"
STS_STATION_COLUMNS = ["name", "station_nbr", "sort_seq", "color1", "color2", "instructions"]
STS_LOCATION_COLUMNS = ["code", "station_name", "track", "spot", "rpt_station", "color", "remarks"]
STS_SHIPMENT_COLUMNS = ["code", "description", "commodity", "car_code", "loading_location", "unloading_location",
                        "min_interval", "max_interval", "min_amount", "max_amount", "min_load_time", "max_load_time",
                        "min_unload_time", "max_unload_time", "special_instructions", "remarks", "consignment_id"]
STS_JOB_COLUMNS = ["name", "description"]
SHIPMENT_WHOLE = ("min_amount", "max_amount", "consignment_id")
SHIPMENT_TIMES = ("min_load_time", "max_load_time", "min_unload_time", "max_unload_time")   # blank: STS holds none


@dataclass(frozen=True)
class StsStation:
    name: str             # the key (South Yard, Mckeesport-PA)
    station_nbr: int      # two stations may share one
    sort_seq: int
    color1: int
    color2: int
    instructions: str     # may run over several lines


@dataclass(frozen=True)
class StsLocation:
    code: str             # the key (ARIS-PELLETS)
    station_name: str     # an sts_stations.csv name
    track: str
    spot: str
    rpt_station: str      # the shipper or receiver STS prints on a waybill
    color: str            # a CSS colour name, or ""
    remarks: str


@dataclass(frozen=True)
class StsShipment:
    code: str                  # the key; interchange shipments start IX-
    description: str
    commodity: str
    car_code: str
    loading_location: str      # an sts_locations.csv code
    unloading_location: str    # an sts_locations.csv code
    min_interval: float
    max_interval: float
    min_amount: int
    max_amount: int
    min_load_time: int | None  # None: STS holds none
    max_load_time: int | None
    min_unload_time: int | None
    max_unload_time: int | None
    special_instructions: str
    remarks: str
    consignment_id: int


@dataclass(frozen=True)
class StsJob:
    name: str             # the key, a trains.csv train_symbol
    description: str      # may run over several lines


def _keyed(path: Path, cols: list[str], needed: list[str]) -> list[tuple[int, dict[str, str]]]:
    """The rows of an STS master, whose first column is its key: stops on a needed column left blank or a repeated
    key. Each row holds the columns of `cols` only."""
    rows = [(line, {c: row[c] for c in cols}) for line, row in _rows(path, cols)]
    firsts: dict[str, int] = {}
    for line, row in rows:
        _needed(path, line, row, needed)
        key = row[cols[0]]
        if firsts.setdefault(key, line) != line:
            raise OpsDataError(f"{path}:{line}: {cols[0]} {key} is on line {firsts[key]} too")
    return rows


def read_sts_stations(path: Path = STS_STATIONS) -> dict[str, StsStation]:
    """{name: StsStation} of sts_stations.csv in file order. Stops on a blank name or number, a repeated name and a
    number that is not whole."""
    out: dict[str, StsStation] = {}
    for line, row in _keyed(path, STS_STATION_COLUMNS, STS_STATION_COLUMNS[:5]):
        n = [_whole(path, line, c, row[c]) for c in STS_STATION_COLUMNS[1:5]]
        out[row["name"]] = StsStation(row["name"], n[0], n[1], n[2], n[3], row["instructions"])
    return out


def read_sts_locations(path: Path = STS_LOCATIONS) -> dict[str, StsLocation]:
    """{code: StsLocation} of sts_locations.csv in file order. Stops on a blank code or station_name and a repeated
    code; read_sts_masters checks station_name against the stations."""
    return {row["code"]: StsLocation(**row) for _, row in _keyed(path, STS_LOCATION_COLUMNS, STS_LOCATION_COLUMNS[:2])}


def read_sts_shipments(path: Path = STS_SHIPMENTS) -> dict[str, StsShipment]:
    """{code: StsShipment} of sts_shipments.csv in file order. Stops on a blank needed column, a repeated code, an
    interval that is not a number, and an amount, time or consignment_id that is not whole; read_sts_masters checks
    the two locations against sts_locations.csv."""
    out: dict[str, StsShipment] = {}
    for line, row in _keyed(path, STS_SHIPMENT_COLUMNS, STS_SHIPMENT_COLUMNS[:10] + ["consignment_id"]):
        intervals = {c: _number(path, line, c, row[c]) for c in ("min_interval", "max_interval")}
        whole = {c: _whole(path, line, c, row[c]) for c in SHIPMENT_WHOLE}
        times = {c: _whole(path, line, c, row[c]) if row[c] else None for c in SHIPMENT_TIMES}
        text = {c: v for c, v in row.items() if c not in intervals and c not in whole and c not in times}
        out[row["code"]] = StsShipment(**text, **intervals, **whole, **times)   # type: ignore[arg-type]
    return out


def read_sts_jobs(path: Path = STS_JOBS) -> dict[str, StsJob]:
    """{name: StsJob} of sts_jobs.csv in file order. Stops on a blank name or description and a repeated name;
    read_sts_masters checks each name against trains.csv."""
    return {row["name"]: StsJob(**row) for _, row in _keyed(path, STS_JOB_COLUMNS, STS_JOB_COLUMNS)}


@dataclass(frozen=True)
class StsMasters:
    stations: dict[str, StsStation]
    locations: dict[str, StsLocation]
    shipments: dict[str, StsShipment]
    jobs: dict[str, StsJob]


def read_sts_masters(data: Path = HART_OPS_DATA) -> StsMasters:
    """The four STS masters in `data`, read together: each location's station is a station, each shipment's two
    locations are locations, and each job is a train of the trains.csv in `data`."""
    stations = read_sts_stations(data / STS_STATIONS.name)
    locations = read_sts_locations(data / STS_LOCATIONS.name)
    shipments = read_sts_shipments(data / STS_SHIPMENTS.name)
    jobs = read_sts_jobs(data / STS_JOBS.name)
    trains = read_trains(data / TRAINS_CSV.name)
    for loc in locations.values():
        if loc.station_name not in stations:
            raise OpsDataError(f"{data / STS_LOCATIONS.name}: location {loc.code}'s station_name "
                               f"{loc.station_name!r} is not in {STS_STATIONS.name}")
    for ship in shipments.values():
        for col, code in (("loading_location", ship.loading_location), ("unloading_location", ship.unloading_location)):
            if code not in locations:
                raise OpsDataError(f"{data / STS_SHIPMENTS.name}: shipment {ship.code}'s {col} {code!r} is not in "
                                   f"{STS_LOCATIONS.name}")
    for name in jobs:
        if name not in trains:
            raise OpsDataError(f"{data / STS_JOBS.name}: job {name} is not a train of {TRAINS_CSV.name}")
    return StsMasters(stations, locations, shipments, jobs)
