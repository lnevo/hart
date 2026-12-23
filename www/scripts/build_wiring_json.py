#!/usr/bin/env hart-python
"""Build the public wiring viewer data (behind/wiring.html) from the wiring model.

Reads the inventory sheets docs/wiring/scripts/write_inventory.py builds in memory (never the saved workbook) and
writes data/wiring-inventory.json: nodes with their DNOU8 / DNIN8 / block-detector port maps, signal heads with their
R/Y/G pins, masts, turnouts and block sensors. The JSON is not committed (ADR-036): the site build makes it with view()
(site_views.py). A cell that looks like a network detail or a secret is dropped whole before it reaches the JSON.

  python3 www/scripts/build_wiring_json.py           # www/data/wiring-inventory.json (--out-dir for another folder)
  python3 www/scripts/build_wiring_json.py --check   # build in memory, write nothing
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import build_time  # noqa: E402

PORTAL = hartlib.root.REPO_ROOT / "www"
OUT_INV = PORTAL / "data" / "wiring-inventory.json"
OUT_REL = OUT_INV.relative_to(PORTAL).as_posix()  # its path in the site (site_views.VIEWS)
hartlib.root.use("www/scripts", "docs/wiring/scripts")
import write_inventory  # noqa: E402
from wiring_inventory import build_inventory  # noqa: E402

WiringDataError = write_inventory.FactsError  # what site_views.py catches when the model cannot be read
UNSAFE = [
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),  # IPv4
    re.compile(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", re.I),  # MAC
    re.compile(r"\b[\w-]+\.(?:local|lan|home|internal)\b", re.I),  # mDNS / LAN hosts
    re.compile(r"\b(?:mqtt|tcp|ws|wss|http|https)://", re.I),
    re.compile(r"\bCOM\d+\b"),
    re.compile(r"/dev/(?:tty|cu)\S*"),
    re.compile(r"(?:/Users/|/home/|[A-Z]:\\)"),
    re.compile(r"\b(?:password|passwd|pwd|secret|token|api[_ -]?key|ssid|wi-?fi|psk|credential)s?\b", re.I),
    re.compile(r"\bbroker\b", re.I),
]


class Built(NamedTuple):
    data: dict


def clean(v: object) -> str:
    """A cell as one line of text; one that looks like a network detail or a secret is dropped whole."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (dt.datetime, dt.date)):
        v = v.isoformat()[:10]
    s = re.sub(r"\s+", " ", str(v)).strip()
    return "" if any(p.search(s) for p in UNSAFE) else s


def prune(x: object) -> object:
    """Drop empty-string fields so the JSON only carries what a cell actually says."""
    if isinstance(x, dict):
        return {k: prune(v) for k, v in x.items() if v != ""}
    return [prune(v) for v in x] if isinstance(x, list) else x


def build(wb=None) -> Built:
    """The viewer data from the wiring model, dated with its build date."""
    wb = wb if wb is not None else write_inventory.workbook()
    sheets = {
        ws.title: [c for c in ([clean(v) for v in row] for row in ws.iter_rows(values_only=True)) if any(c)]
        for ws in wb.worksheets
    }
    data = build_inventory(sheets, write_inventory.OUT.name)
    data["source"]["built"] = build_time().date().isoformat()
    return Built(data)


def view() -> str:
    """wiring-inventory.json's text, for the site build and the local preview (site_views.VIEWS)."""
    return json.dumps(prune(build().data), indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", type=Path, default=PORTAL / "data", help="where the JSON goes")
    ap.add_argument("-q", "--quiet", action="store_true", help="kept for callers; there are no warnings to list")
    ap.add_argument("--check", action="store_true", help="build the JSON in memory and write nothing")
    args = ap.parse_args()
    text = view()
    if not args.check:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / OUT_INV.name).write_text(text, encoding="utf-8")
    print(f"{'built' if args.check else 'wrote'} {args.out_dir / OUT_INV.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
