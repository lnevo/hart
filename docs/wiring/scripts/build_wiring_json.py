#!/usr/bin/env hart-python
"""Build the public wiring viewer data (behind/wiring.html) from the wiring model.

Reads the inventory sheets docs/wiring/scripts/write_inventory.py builds in memory (never the saved workbook) and
writes data/wiring-inventory.json: the levels, lowest first, nodes with their DNOU8 / DNIN8 / block-detector port maps, signal heads with their
R/Y/G pins, masts, turnouts and block sensors. The JSON is not committed (ADR-036): the site build makes it with view()
(site_package.py). A cell that looks like a network detail or a secret is dropped whole before it reaches the JSON.

  python3 docs/wiring/scripts/build_wiring_json.py           # www/data/wiring-inventory.json (--out-dir for another folder)
  python3 docs/wiring/scripts/build_wiring_json.py --check   # build in memory, write nothing
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import build_time  # noqa: E402
from hartlib.layout import levels  # noqa: E402

PORTAL = hartlib.root.REPO_ROOT / "www"
OUT_INV = PORTAL / "data" / "wiring-inventory.json"
OUT_REL = OUT_INV.relative_to(PORTAL).as_posix()  # its path in the site (site_package.VIEWS)
hartlib.root.use("docs/wiring/scripts")
import write_inventory  # noqa: E402
from wiring_inventory import build_inventory  # noqa: E402

WiringDataError = write_inventory.FactsError  # what site_package.py catches when the model cannot be read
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
    data["levels"] = [levels.SHORT_NAMES[n] for n in levels.ALL_LEVELS]
    return Built(data)


# Lists every wiring model fills; an empty one means the model or the reader is broken.
REQUIRED = ("nodes", "signals", "masts", "turnouts", "blocks")


def _strings(x: object) -> Iterator[str]:
    """Every key and string value in x, at any depth."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)
    elif isinstance(x, str):
        yield x


def problems(inv: Mapping[str, Any]) -> list[str]:
    """What is wrong with built viewer data: no source, a required list that is empty, a node id empty or twice, or a
    string that still looks like a network detail or a secret (clean() should have dropped it)."""
    out = []
    if not (inv.get("source") or {}).get("file"):
        out.append("source.file is empty")
    for key in REQUIRED:
        if not isinstance(inv.get(key), list) or not inv[key]:
            out.append(f"{key!r} has no entries")
    ids = [n.get("id") for n in inv.get("nodes") or []]
    twice = sorted({i for i in ids if ids.count(i) > 1})
    if twice or not all(ids):
        out.append(f"node ids are not one each: {twice or 'an empty id'}")
    leaks = sorted({s for s in _strings(inv) if any(p.search(s) for p in UNSAFE)})
    if leaks:
        out.append(f"{len(leaks)} string(s) look like network details or secrets: {leaks[:3]}")
    return out


def data_text(inv: dict) -> str:
    """The checked wiring-inventory.json text of built viewer data. WiringDataError when it fails a check."""
    bad = problems(inv)
    if bad:
        raise WiringDataError("www/%s fails its checks:\n  %s" % (OUT_REL, "\n  ".join(bad)))
    return json.dumps(prune(inv), indent=1, ensure_ascii=False) + "\n"


def view() -> str:
    """wiring-inventory.json's text, for the site build and the local preview (site_package.VIEWS)."""
    return data_text(build().data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", type=Path, default=PORTAL / "data", help="where the JSON goes")
    ap.add_argument("-q", "--quiet", action="store_true", help="kept for callers; there are no warnings to list")
    ap.add_argument(
        "--check",
        action="store_true",
        help="write nothing; build the JSON in memory and exit 1 when it fails a check, 2 when the model cannot be read",
    )
    args = ap.parse_args()
    try:
        inv = build().data
    except WiringDataError as exc:  # the model cannot be read: 2
        print(f"{Path(__file__).name}: {exc}", file=sys.stderr)
        return 2
    try:
        text = data_text(inv)
    except WiringDataError as exc:  # built, but fails a check
        print(f"{Path(__file__).name}: {exc}", file=sys.stderr)
        return 1
    if args.check:
        print(f"www/{OUT_REL} builds from the wiring model and passes its checks (not committed, ADR-036)")
        return 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    p = args.out_dir / OUT_INV.name
    p.write_text(text, encoding="utf-8")
    print(f"wrote {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
