"""The CC/WB label inputs read from the STS REST API v1 (GET only), and the waybills a session still needs.

``shipments_from_api`` builds the shipment rows ``generate_cc_waybill_labels.py`` prints from ``GET /shipments``
and ``GET /locations``, with the station, commodity and car-code names from ``GET /stations``, ``GET /commodities``
and ``GET /car-codes``. Each row has the fields the old PHP export (``sts_cc_shipments.php``) wrote. ``to_print``
counts the open waybills of ``GET /car-orders`` per shipment code, subtracts the pairs on hand in
``HART_CC_Waybill_Inventory.csv``, and adds one pair for each shipment the inventory has none of.

The client is ``external/sts-helpers/lib/sts_api.py`` (``HART_STS_HELPERS`` names another sts-helpers checkout).
A stack is named (``live`` is the Pi); its ``/health`` must answer with that name before anything is read.
"""

from __future__ import annotations

import csv
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

from card_errors import CardPipelineError  # noqa: E402

BASE = REPO_ROOT / "ops/hart-ops"
HART_ROOT = REPO_ROOT
INVENTORY = BASE / "docs" / "print" / "waybills" / "HART_CC_Waybill_Inventory.csv"

# The STS stacks by name: live is the Pi (the default), uat the Mac's container, sandbox the Mac's scratch stack.
STACK_URLS = {
    "live": "http://RPi-JMRI.local:8980/sts/api/v1",
    "uat": "http://localhost:8980/sts/api/v1",
    "sandbox": "http://localhost:8981/sts/api/v1",
}

GetAll = Callable[[str], list[dict[str, Any]]]


class ToPrint(NamedTuple):
    """One shipment that needs labels: its open waybills, the pairs on hand and the pairs to print."""

    code: str
    open_waybills: int
    on_hand: int
    pairs: int  # the shortfall, or 1 for a shipment with no pair on hand and no open waybill


def helpers_root() -> Path:
    env = os.environ.get("HART_STS_HELPERS", "").strip()
    return Path(env) if env else HART_ROOT / "external" / "sts-helpers"


def load_client(root: Path | None = None) -> ModuleType:
    """The sts-helpers API client, imported from <root>/lib the way ops/hart-ops/sts/sts_snapshot.py does."""
    root = root or helpers_root()
    client = root / "lib" / "sts_api.py"
    if not client.is_file():
        raise CardPipelineError(
            f"{client} does not exist: set HART_STS_HELPERS to an sts-helpers checkout "
            "(the main checkout's external/sts-helpers), or run make submodules"
        )
    use("lib", root=root)
    import sts_api

    return sts_api


def connect(stack: str, client: Any = None) -> GetAll:
    """A GET-all reader on the named stack, after its /health says it is that stack; ``client`` stands in for sts_api."""
    if stack not in STACK_URLS:
        raise CardPipelineError(f"unknown STS stack {stack!r}: one of {', '.join(STACK_URLS)}")
    os.environ["STS_API_URL"] = STACK_URLS[stack]
    os.environ["STS_EXPECT_STACK"] = stack
    client = client or load_client()
    try:
        client.guard()
    except (OSError, ValueError, AttributeError, client.ApiError) as exc:  # ValueError: a body that is not JSON
        raise CardPipelineError(f"cannot reach the {stack} STS at {STACK_URLS[stack]}: {exc}") from exc

    def get_all(path: str) -> list[dict[str, Any]]:
        try:
            return client.get_all(path)
        except (OSError, ValueError, AttributeError, client.ApiError) as exc:  # ValueError: a body that is not JSON
            raise CardPipelineError(f"GET {path} on the {stack} STS failed: {exc}") from exc

    return get_all


def _id(row: Mapping[str, Any], key: str) -> int | None:
    value = row.get(key)
    return None if value is None or value == "" else int(value)


def _str(value: Any) -> str:
    return "" if value is None else str(value)


def _names(rows: Iterable[Mapping[str, Any]], field: str) -> dict[int, str]:
    return {int(r["id"]): _str(r.get(field)) for r in rows}


def shipments_from_api(get_all: GetAll) -> list[dict[str, str]]:
    """Every shipment, by code, as the label script reads it: codes, names and both ends (load_* and unload_*)."""
    stations = _names(get_all("/stations"), "name")
    commodities = _names(get_all("/commodities"), "description")
    car_codes = _names(get_all("/car-codes"), "code")
    locations = {int(r["id"]): r for r in get_all("/locations")}

    def end(prefix: str, loc_id: int | None) -> dict[str, str]:
        loc = locations.get(loc_id, {}) if loc_id is not None else {}
        sta_id = _id(loc, "station_id")
        station = stations.get(sta_id, "") if sta_id is not None else ""
        return {
            f"{prefix}_loc": _str(loc.get("code")),
            f"{prefix}_sta": station,
            f"{prefix}_trk": _str(loc.get("track")),
            f"{prefix}_spot": _str(loc.get("spot")),
            f"{prefix}_rpt": _str(loc.get("rpt_station")) or station,  # the export's NULLIF(rpt_station, "")
            f"{prefix}_color": _str(loc.get("color")),
        }

    rows: list[dict[str, str]] = []
    for ship in get_all("/shipments"):
        commodity_id, car_code_id = _id(ship, "commodity_id"), _id(ship, "car_code_id")
        rows.append(
            {
                "code": _str(ship.get("code")),
                "consignment": commodities.get(commodity_id, "") if commodity_id is not None else "",
                "car_code": car_codes.get(car_code_id, "") if car_code_id is not None else "",
                "description": _str(ship.get("description")),
                "special": _str(ship.get("special_instructions")),
                **end("load", _id(ship, "loading_location_id")),
                **end("unload", _id(ship, "unloading_location_id")),
            }
        )
    return sorted(rows, key=lambda r: r["code"])


def open_waybills(orders: Iterable[Mapping[str, Any]], session: int | None = None) -> Counter[str]:
    """The open car orders per shipment code; with a session, only waybill numbers that start with its NNN-.

    An empty-car order (is_empty_move, waybill NNN-E##) has no shipment and needs no CCWB label: it is left out.
    """
    prefix = f"{session:03d}-" if session is not None else ""
    return Counter(
        _str(o.get("shipment"))
        for o in orders
        if not o.get("is_empty_move") and _str(o.get("waybill_number")).startswith(prefix)
    )


def read_inventory(path: Path = INVENTORY) -> dict[str, int]:
    """{shipment_code: on_hand_pairs} of the inventory."""
    try:
        with path.open(newline="", encoding="utf-8") as f:
            return {r["shipment_code"]: int(r["on_hand_pairs"] or 0) for r in csv.DictReader(f)}
    except (OSError, KeyError, ValueError) as exc:
        raise CardPipelineError(f"cannot read the waybill inventory {path}: {exc}") from exc


def to_print(waybills: Mapping[str, int], on_hand: Mapping[str, int], codes: Iterable[str]) -> list[ToPrint]:
    """The shipments short of pairs, and those with none on hand, in code order.

    ``codes`` are every shipment STS has; a code of an open waybill is added when STS no longer lists it.
    """
    rows = []
    for code in sorted(set(codes) | set(waybills)):
        need, have = waybills.get(code, 0), on_hand.get(code, 0)
        pairs = max(need - have, 1 if have == 0 else 0)
        if pairs:
            rows.append(ToPrint(code, need, have, pairs))
    return rows


def print_list(rows: Sequence[ToPrint]) -> list[str]:
    """The shipment codes to print, each once per pair."""
    return [row.code for row in rows for _ in range(row.pairs)]


# The inventory's columns its rule derives from on_hand_pairs and the two needs (inventory_rule)
RULE_COLUMNS = ("need_through_s5", "need_peak_s1_s20", "short_through_s5", "short_peak_s20", "status")


def inventory_rule(on_hand: int, need_s5: int, need_peak: int) -> tuple[int, int, str]:
    """(short_through_s5, short_peak_s20, status) of an inventory row: the pairs still short of each need, and
    not_printed with none on hand, fully_covered_s20 at the peak need, ok_s5_short_later at the Session 5 need,
    else short_s5."""
    if on_hand == 0:
        status = "not_printed"
    elif on_hand >= need_peak:
        status = "fully_covered_s20"
    elif on_hand >= need_s5:
        status = "ok_s5_short_later"
    else:
        status = "short_s5"
    return max(0, need_s5 - on_hand), max(0, need_peak - on_hand), status


def record_printed(codes: Iterable[str], path: Path = INVENTORY) -> None:
    """Add one on-hand pair per printed code to the inventory. In a file with the rule's columns (RULE_COLUMNS) a
    printed row's short_* and status are recomputed by inventory_rule; in one without them a not_printed status
    becomes printed.

    The new file goes to a temp file beside it and replaces it only once every row is written.
    """
    printed = Counter(codes)
    try:
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise CardPipelineError(f"cannot read the waybill inventory {path}: {exc}") from exc
    if "shipment_code" not in fields or "on_hand_pairs" not in fields:
        raise CardPipelineError(f"{path} has no shipment_code or on_hand_pairs column")
    long_rows = [r["shipment_code"] for r in rows if None in r]
    if long_rows:
        raise CardPipelineError(f"{path}: rows with more cells than the header: {', '.join(long_rows)}")
    missing = sorted(set(printed) - {r["shipment_code"] for r in rows})
    if missing:
        raise CardPipelineError(f"{path} has no row for {', '.join(missing)}: add it before recording a print")
    ruled = all(c in fields for c in RULE_COLUMNS)
    before = sum(_pairs(r, path) for r in rows)
    for row in rows:
        n = printed.get(row["shipment_code"], 0)
        if n:
            row["on_hand_pairs"] = str(_pairs(row, path) + n)
            if ruled:
                s5, peak, status = inventory_rule(
                    _pairs(row, path), _pairs(row, path, "need_through_s5"), _pairs(row, path, "need_peak_s1_s20")
                )
                row["short_through_s5"], row["short_peak_s20"], row["status"] = str(s5), str(peak), status
            elif row.get("status") == "not_printed":
                row["status"] = "printed"
    after = sum(_pairs(r, path) for r in rows)
    if after - before != sum(printed.values()):
        raise CardPipelineError(f"{path}: recording {sum(printed.values())} pairs added {after - before}")
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
    except (OSError, ValueError) as exc:
        tmp.unlink(missing_ok=True)
        raise CardPipelineError(f"cannot write the waybill inventory {path}: {exc}") from exc


def _pairs(row: Mapping[str, Any], path: Path, column: str = "on_hand_pairs") -> int:
    try:
        return int(row[column] or 0)
    except ValueError as exc:
        raise CardPipelineError(f"{path}: {row['shipment_code']} has {column} {row[column]!r}") from exc
