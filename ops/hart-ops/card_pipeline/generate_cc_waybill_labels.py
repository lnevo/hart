#!/usr/bin/env python3
"""Print STS CC/WB shipment waybills as car-card-sized labels.

Source: same data as Reports → CC/WB Waybills based on Shipments
(``printable_ccwaybill.php``), which pairs an empty-car bill with a freight
bill. Here each half is one label the size of a car card, nine to a page,
drawn by the car-cards plugin (card_plugin.py).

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

import card_plugin
import cc_waybill_api as api
import crew_master  # car_paths, which card_plugin imports, puts publications/ on sys.path
from card_errors import CardPipelineError
from hartlib.root import REPO_ROOT

BASE = REPO_ROOT / "ops/hart-ops"
OUTPUT = BASE / "archive" / "docs" / "HART_CC_Waybill_Labels.docx"
LOGO_MAP = BASE / "operator_logos" / "party_logo_map.json"
HART_LOGO = BASE / "operator_logos" / "hart.png"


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

# STS location colour names → RRGGBB, as the STS shipment-label palette has them. The names the crew master
# (ops/hart-ops/data/crew.json) also has take its fill; STS's mediumblue is the master's blue. The rest are STS-only.
_STS_NAME_TO_MASTER_ID: dict[str, str] = {
    "pink": "pink",
    "red": "red",
    "orange": "orange",
    "yellow": "yellow",
    "green": "green",
    "mediumblue": "blue",
    "purple": "purple",
    "black": "black",
}
_STS_ONLY_HEX: dict[str, str] = {"lightblue": "ADD8E6", "lightgrey": "D3D3D3", "white": "FFFFFF"}


@functools.cache
def party_logos() -> dict[str, str]:
    """party_logo_map.json's by_party table (party name to a path under ops/hart-ops), read once; empty with no file."""
    if not LOGO_MAP.exists():
        return {}
    data = json.loads(LOGO_MAP.read_text(encoding="utf-8"))
    return dict(data.get("by_party") or {})


@functools.cache
def sts_color_hex() -> dict[str, str]:
    """STS location colour name → RRGGBB fill, the master's fills first."""
    swatch = crew_master.swatches(crew_master.load())
    return {**{name: swatch[cid].fill for name, cid in _STS_NAME_TO_MASTER_ID.items()}, **_STS_ONLY_HEX}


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


def _color(shipment: Mapping[str, object], end: Literal["load", "unload"]) -> str:
    """The STS colour of an end of the shipment; a name with no colour here reads as blank, which prints grey."""
    name = _text(shipment, f"{end}_color").lower()
    return name if name in sts_color_hex() else ""


def waybill_row(s: Shipment) -> dict[str, str]:
    """A shipment in the plugin's waybill columns."""
    return {
        "code": _text(s, "code"),
        "commodity": _text(s, "consignment"),
        "car_type": _text(s, "car_code"),
        "description": _text(s, "description"),
        "load_location": _text(s, "load_loc"),
        "load_station": _station(s, "load"),
        "load_track": _text(s, "load_trk"),
        "load_spot": _text(s, "load_spot"),
        "load_color": _color(s, "load"),
        "unload_location": _text(s, "unload_loc"),
        "unload_station": _station(s, "unload"),
        "unload_track": _text(s, "unload_trk"),
        "unload_spot": _text(s, "unload_spot"),
        "unload_color": _color(s, "unload"),
    }


def waybill_settings() -> dict[str, object]:
    """The plugin's [waybills] settings. A party whose logo file is missing gets the HART logo, as one with none does."""
    return {
        "form": "Form HART-CCWB-001",
        "logo": str(HART_LOGO) if HART_LOGO.is_file() else "",
        "logos": {party: str(BASE / logo) for party, logo in party_logos().items() if (BASE / logo).is_file()},
        "colors": sts_color_hex(),
        "staging_in_out": True,
    }


def generate(shipments: Sequence[Shipment], output: Path = OUTPUT) -> None:
    """Write an empty and a freight bill for each shipment to ``output``, the last page filled with blank bills."""
    card_plugin.write_waybills([waybill_row(s) for s in shipments], waybill_settings(), output)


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
    generate(shipments, args.output)
    count = len(shipments)
    print(f"Wrote {args.output}")
    print(
        f"  {count} shipments → {count} empty + {count} freight labels · {card_plugin.page_count(2 * count)} "
        "sticker pages (9/page)"
    )
    if args.record:
        api.record_printed([s["code"] for s in shipments], args.inventory)
        print(f"Recorded {len(shipments)} pairs in {args.inventory}")


if __name__ == "__main__":
    try:
        main()
    except CardPipelineError as exc:
        raise SystemExit(str(exc)) from exc
