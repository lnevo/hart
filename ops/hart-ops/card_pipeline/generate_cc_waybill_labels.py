#!/usr/bin/env python3
"""Print STS CC/WB shipment waybills as slim poker-sticker labels.

Source: same data as Reports → CC/WB Waybills based on Shipments
(``printable_ccwaybill.php``), which pairs an empty-car bill with a freight
bill. Here each half is one car-card-sized label on the Apostrophe sticker
sheet (same template as equipment cards).

Form HART-CCWB-001. Data: the STS REST API of a named stack, the Pi (``--stack live``) by default, read
by cc_waybill_api.py; ``--json`` reads a saved list instead. ``--shipments`` prints only the codes it
lists, a pair for each time a code is named. ``--to-print`` prints what the session still needs: its
open waybills per shipment less the pairs on hand in HART_CC_Waybill_Inventory.csv, plus a pair for
each shipment never printed.
"""

from __future__ import annotations

import argparse
import functools
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal, TypedDict, cast

from docx.table import _Cell

import car_paths
import cc_waybill_api as api
import card_template_sheet
import generate_card_template as g
from card_errors import CardPipelineError
from card_template_records import CcLabelRecord
from hartlib.root import REPO_ROOT

BASE = REPO_ROOT / "ops/hart-ops"
OUTPUT = BASE / "archive" / "docs" / "HART_CC_Waybill_Labels.docx"
LOGO_MAP = BASE / "operator_logos" / "party_logo_map.json"
HART_LOGO = BASE / "operator_logos" / "hart.png"
CARDS_PER_PAGE = card_template_sheet.CARDS_PER_PAGE

BillKind = Literal["empty", "freight"]


class Shipment(TypedDict):
    """One STS shipment as cc_waybill_api.shipments_from_api builds it: its codes and both ends (load_* and unload_*).

    A null field reads as blank.
    """

    code: str
    consignment: str
    car_code: str
    description: str
    special: str
    load_loc: str
    load_sta: str
    load_trk: str
    load_spot: str
    load_rpt: str
    load_color: str
    unload_loc: str
    unload_sta: str
    unload_trk: str
    unload_spot: str
    unload_rpt: str
    unload_color: str


SHIPMENT_FIELDS = tuple(Shipment.__annotations__)

# A blank freight label that fills the last sticker page.
FILLER: CcLabelRecord = {
    "BillKind": "freight",
    "ShipmentCode": "",
    "ToLocation": "",
    "Station": "",
    "Track": "",
    "Spot": "",
    "CarCode": "",
    "Consignment": "",
    "FromLocation": "",
    "FromStation": "",
    "Color": "lightgrey",
}


@functools.cache
def party_logos() -> dict[str, str]:
    """party_logo_map.json's by_party table (party name to a path under ops/hart-ops), read once; empty with no file."""
    if not LOGO_MAP.exists():
        return {}
    data = json.loads(LOGO_MAP.read_text(encoding="utf-8"))
    return dict(data.get("by_party") or {})


def logo_for_party(party: str) -> str:
    """The party's logo file, else the HART logo, else the card logo; blank when none of them exists."""
    rel = party_logos().get(party.strip(), "")
    if rel:
        path = BASE / rel
        if path.exists():
            return str(path)
    if HART_LOGO.exists():
        return str(HART_LOGO)
    if g.LOGO.exists():
        return str(g.LOGO)
    return ""


def normalize_staging(track: str, spot: str, *, bill_kind: str) -> tuple[str, str, str]:
    """Keep STS staging IN/OUT aligned with empty vs freight flow.

    Empty bill → car goes to the *loading* spot (STAGING IN offline).
    Freight bill → car goes to the *unloading* spot (STAGING OUT offline).
    Non-staging tracks (INBOUND/OUTBOUND/island) are left unchanged.
    """
    track = (track or "").strip()
    spot = (spot or "").strip()
    flow = ""
    if track.lower() == "staging":
        track = "STAGING"
        if bill_kind == "empty":
            spot = "IN"
            flow = "IN"
        elif bill_kind == "freight":
            spot = "OUT"
            flow = "OUT"
        else:
            flow = spot.upper() if spot.upper() in {"IN", "OUT"} else ""
    elif spot.upper() in {"IN", "OUT"}:
        flow = spot.upper()
    return track, spot, flow


def read_shipments(path: Path) -> list[Shipment]:
    """The shipments JSON: a list of objects, each with every field a label reads (SHIPMENT_FIELDS)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CardPipelineError(f"cannot read the shipments {path}: {exc}") from exc
    if not isinstance(data, list):
        raise CardPipelineError(f"{path}: expected a list of shipments, found {type(data).__name__}")
    for i, shipment in enumerate(data):
        if not isinstance(shipment, dict):
            raise CardPipelineError(f"{path}: shipment {i} is {type(shipment).__name__}, not an object")
        missing = [f for f in SHIPMENT_FIELDS if f not in shipment]
        if missing:
            raise CardPipelineError(f"{path}: shipment {i} ({shipment.get('code')}) has no {', '.join(missing)}")
    return data


def _text(shipment: Mapping[str, object], field: str) -> str:
    """A shipment field stripped; a null reads as blank."""
    value = shipment[field]
    if value is None:
        return ""
    if not isinstance(value, str):
        raise CardPipelineError(f"shipment {shipment.get('code')}: {field} is {value!r}, not text")
    return value.strip()


def _station(shipment: Mapping[str, object], end: Literal["load", "unload"]) -> str:
    """The party an end of the shipment names: its reporting station, else its routing station."""
    return _text(shipment, f"{end}_rpt") or _text(shipment, f"{end}_sta")


def empty_label(s: Shipment) -> CcLabelRecord:
    """The empty bill (STS mtybill): the empty car goes to the loading location."""
    party = _station(s, "load")
    track, spot, flow = normalize_staging(s["load_trk"], s["load_spot"], bill_kind="empty")
    return {
        "BillKind": "empty",
        "ShipmentCode": _text(s, "code"),
        "ToLocation": _text(s, "load_loc"),
        "Station": party,
        "Track": track,
        "Spot": spot,
        "Flow": flow,
        "CarCode": _text(s, "car_code"),
        "Consignment": _text(s, "consignment"),
        "Color": _text(s, "load_color"),
        "Description": _text(s, "description"),
        "LogoParty": party,
        "LogoPath": logo_for_party(party),
    }


def freight_label(s: Shipment) -> CcLabelRecord:
    """The freight bill (STS waybill): the load goes from the loading to the unloading location."""
    party = _station(s, "unload")
    track, spot, flow = normalize_staging(s["unload_trk"], s["unload_spot"], bill_kind="freight")
    return {
        "BillKind": "freight",
        "ShipmentCode": _text(s, "code"),
        "ToLocation": _text(s, "unload_loc"),
        "Station": party,
        "Track": track,
        "Spot": spot,
        "Flow": flow,
        "CarCode": _text(s, "car_code"),
        "Consignment": _text(s, "consignment"),
        "FromLocation": _text(s, "load_loc"),
        "FromStation": _station(s, "load"),
        "Color": _text(s, "unload_color"),
        "Description": _text(s, "description"),
        "Special": _text(s, "special"),
        "LogoParty": party,
        "LogoPath": logo_for_party(party),
    }


def labels_from_shipments(shipments: Sequence[Shipment]) -> list[CcLabelRecord]:
    """Two labels per shipment: empty (mtybill) then freight (waybill).

    STS is the source of truth for locations/commodities/car codes. Staging
    spots are normalized so empty bills are Staging IN and freight bills are
    Staging OUT (matching CC/WB flow).
    """
    labels: list[CcLabelRecord] = []
    for s in shipments:
        labels.append(empty_label(s))
        labels.append(freight_label(s))
    return labels


def pad_to_page(deck: list[CcLabelRecord]) -> list[CcLabelRecord]:
    """The deck with blank FILLER labels added until the last page is full."""
    need = (CARDS_PER_PAGE - len(deck) % CARDS_PER_PAGE) % CARDS_PER_PAGE
    return deck + [FILLER.copy() for _ in range(need)]


def _fill_slot(cell: _Cell, idx: int, record: CcLabelRecord) -> None:
    g.build_cc_waybill_label(cell, idx=idx, record=record)


def generate(labels: list[CcLabelRecord], output: Path = OUTPUT) -> None:
    """Write the labels to ``output``, nine to a sticker page, the last page filled with blanks."""
    sticker_sheet = car_paths.require_sticker_sheet()
    card_template_sheet.write_sticker_deck(pad_to_page(labels), _fill_slot, sticker_sheet=sticker_sheet, output=output)


def count_kind(labels: Sequence[CcLabelRecord], kind: BillKind) -> int:
    """How many of the labels are ``kind`` bills."""
    return sum(1 for label in labels if label["BillKind"] == kind)


def select_shipments(shipments: Sequence[Shipment], codes: Sequence[str]) -> list[Shipment]:
    """The shipments ``codes`` names, in its order, once for each time a code is named."""
    by_code = {s["code"]: s for s in shipments}
    unknown = [c for c in dict.fromkeys(codes) if c not in by_code]
    if unknown:
        raise CardPipelineError(f"no STS shipment {', '.join(unknown)}")
    return [by_code[c] for c in codes]


def _codes(text: str) -> list[str]:
    """--shipments' value: codes split on commas and white space."""
    return [c for c in text.replace(",", " ").split() if c]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """The command line: the source (--stack or --json), the shipments (--shipments or --to-print) and --output."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--stack",
        choices=tuple(api.STACK_URLS),
        default="live",
        help="STS stack to read through the API (default: live, the Pi)",
    )
    parser.add_argument("--json", type=Path, help="Read the shipments from this saved JSON list, not the API")
    pick = parser.add_mutually_exclusive_group()
    pick.add_argument(
        "--shipments",
        type=_codes,
        metavar="CODE,CODE,...",
        help="Print only these shipment codes, a pair each time a code is named",
    )
    pick.add_argument(
        "--to-print",
        action="store_true",
        help="Print the open waybills (GET /car-orders) less the pairs on hand, plus shipments never printed",
    )
    parser.add_argument(
        "--session", type=int, help="With --to-print: count only the waybill numbers NNN- of this session"
    )
    parser.add_argument(
        "--inventory", type=Path, default=api.INVENTORY, help=f"Pairs on hand (default: {api.INVENTORY})"
    )
    parser.add_argument("--list-only", action="store_true", help="With --to-print: list the shortfall, write no docx")
    parser.add_argument("--record", action="store_true", help="After writing the docx, add its pairs to the inventory")
    parser.add_argument("--output", type=Path, default=OUTPUT, help=f"Output docx (default: {OUTPUT})")
    args = parser.parse_args(argv)
    if args.to_print and args.json:
        parser.error("--to-print reads the car orders from the API: drop --json")
    if (args.session is not None or args.list_only) and not args.to_print:
        parser.error("--session and --list-only go with --to-print")
    if args.record and args.list_only:
        parser.error("--record writes the inventory after a docx: it cannot go with --list-only")
    return args


def report_to_print(rows: Sequence[api.ToPrint]) -> None:
    """The shortfall table: open waybills, pairs on hand and pairs to print, per shipment code."""
    print(f"{'shipment':<32} {'open':>4} {'on hand':>7} {'print':>5}")
    for row in rows:
        note = "  (never printed)" if row.on_hand == 0 else ""
        print(f"{row.code:<32} {row.open_waybills:>4} {row.on_hand:>7} {row.pairs:>5}{note}")
    print(f"{sum(r.pairs for r in rows)} pairs for {len(rows)} shipments")


def main(argv: Sequence[str] | None = None, get_all: api.GetAll | None = None) -> None:
    """Read the shipments, pick those to print, write the docx; ``get_all`` stands in for the API in tests."""
    args = parse_args(argv)
    if args.json:
        shipments = read_shipments(args.json)
    else:
        get_all = get_all or api.connect(args.stack)
        shipments = cast(list[Shipment], api.shipments_from_api(get_all))  # the same keys, built from the API
    if args.to_print:
        assert get_all is not None  # parse_args refuses --to-print with --json
        rows = api.to_print(
            api.open_waybills(get_all("/car-orders"), args.session),
            api.read_inventory(args.inventory),
            (s["code"] for s in shipments),
        )
        report_to_print(rows)
        if args.list_only:
            return
        known = {s["code"] for s in shipments}
        orphans = [r for r in rows if r.code not in known]
        for r in orphans:
            print(
                f"Not printed: {r.code or '(blank shipment)'} has {r.open_waybills} open car orders but no STS shipment"
            )
        shipments = select_shipments(shipments, api.print_list([r for r in rows if r.code in known]))
    elif args.shipments:
        shipments = select_shipments(shipments, args.shipments)
    if not shipments:
        print("Nothing to print")
        return
    if args.record:  # before the docx, so a print is never made that cannot be recorded
        unknown = sorted({s["code"] for s in shipments} - set(api.read_inventory(args.inventory)))
        if unknown:
            raise CardPipelineError(f"{args.inventory} has no row for {', '.join(unknown)}: add it, then print")
    labels = labels_from_shipments(shipments)
    generate(labels, args.output)
    pages = card_template_sheet.page_count(len(labels))
    print(f"Wrote {args.output}")
    print(
        f"  {len(shipments)} shipments → {count_kind(labels, 'empty')} empty + {count_kind(labels, 'freight')} freight "
        f"labels · {pages} sticker pages (9/page)"
    )
    if args.record:
        api.record_printed([s["code"] for s in shipments], args.inventory)
        print(f"Recorded {len(shipments)} pairs in {args.inventory}")


if __name__ == "__main__":
    try:
        main()
    except CardPipelineError as exc:
        raise SystemExit(str(exc)) from exc
