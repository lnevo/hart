"""Build data/industries.json, the industries on the New Operator Primer and in the site search.

The id, public name, spot sheet anchor, blurb and logo come from ops/hart-ops/data/industries.csv, the waybill count and
commodities from HART_Spot_Waybills.csv beside it. industries_text.json, edited by hand, holds what neither has: the
title and lede, each industry's stripe colors and the interchange entry. The JSON is not committed (ADR-036): the site
build and the local preview make it with view() (site_package.py; make site-package).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartlib.core.errors import HartlibError  # noqa: E402
from hartops import operations, spot_waybills  # noqa: E402

OUT_REL = "data/industries.json"  # its path in the site (site_package.VIEWS)
TEXT = Path(__file__).with_name("industries_text.json")
LOGOS = "../ops/hart-ops/operator_logos/"


class IndustriesError(Exception):
    pass


def _cards(rows: Iterable[dict[str, str]]) -> dict[str, Any]:
    cards = list(rows)
    return {
        "commodities": sorted({r["commodity"] for r in cards if r["commodity"] != "EMPTY"}),
        "waybill_count": len(cards),
    }


def build() -> dict[str, Any]:
    try:
        text = json.loads(TEXT.read_text(encoding="utf-8"))
        rows = sorted(operations.read_industry_sheet(), key=lambda r: r.sheet_order)
        waybills = list(spot_waybills.read().values())
        industries: list[dict[str, Any]] = [
            {
                "industry_id": r.industry_id,
                "name": r.public_name,
                "blurb": r.blurb,
                **_cards(w for w in waybills if w["industry_id"] == r.industry_id),
                "logo": LOGOS + r.logo,
                "spot": r.slug,
                "stripes": text["stripes"][r.industry_id],
            }
            for r in rows
        ]
        between = text["interchange"]
        industries.append(
            {
                "category": "interchange",
                "name": between["name"],
                "blurb": between["blurb"],
                **_cards(w for w in waybills if w["traffic"] == "interchange"),
                "logo": between["logo"],
                "spot": between["spot"],
                "stripes": between["stripes"],
            }
        )
        return {"title": text["title"], "lede": text["lede"], "industries": industries}
    except KeyError as exc:
        raise IndustriesError(f"{TEXT.name} has no {exc} entry") from exc
    except (HartlibError, ValueError) as exc:
        raise IndustriesError(f"www/{OUT_REL}: {exc}") from exc


def view() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"
