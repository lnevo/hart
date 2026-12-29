"""Master rows and the writer fixture for the hartlib.layout.devices tests: wiki/decisions/ADR-039-data-masters-in-git.md"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import device_schema, devices as D  # noqa: E402
from master_edit import fixture_id  # noqa: E402

REAL = D.Files.here()
# A second writer for the writer rules' fixtures: build_masts.py held the lower level masts until naming-layers step 12,
# and now build_device_map.py writes every mast, so these tests add one of their own to devices.WRITERS
OTHER = "test_writer.py"
_WRITERS = None


def setUpModule():
    """devices.WRITERS (and device_schema's, which the code reads) with OTHER last, for this and importing modules."""
    global _WRITERS
    if _WRITERS is None:
        _WRITERS = D.WRITERS
        D.WRITERS = device_schema.WRITERS = (*D.WRITERS, OTHER)


def tearDownModule():
    global _WRITERS
    if _WRITERS is not None:
        D.WRITERS, device_schema.WRITERS, _WRITERS = _WRITERS, _WRITERS, None


def blank(**cells) -> dict:
    """A master row of `cells`, the rest empty; a row with a level gets a test id from its layer and name unless
    `cells` gives one (check_rows wants one on every row with a level)."""
    row = dict.fromkeys(D.COLUMNS, "")
    row.update(cells)
    if row["level"] and "id" not in cells:
        row["id"] = fixture_id(row)
    return row


def turnout(user="Switch 1", **cells) -> dict:
    return blank(
        **{
            **dict(
                level="1",
                layer="turnout",
                role="turnout",
                user_name=user,
                assignment="field",
                system_name="M2T408",
                jmri_name="M2T408",
                dcc="100",
                wiring="Node: 4 Turnout: 0 | OU: 1 Ports: 1,2",
                description="Turnout.",
            ),
            **cells,
        }
    )


def mast(user="Mast 2L", **cells) -> dict:
    return blank(
        **{
            **dict(
                level="1",
                layer="mast",
                role="home",
                user_name=user,
                assignment="virtual",
                system_name="IF$vsm:basic:one-low($1)",
                jmri_name="IF$vsm:basic:one-low($1)",
                written_by=OTHER,
                description="Mast.",
            ),
            **cells,
        }
    )


def problems(rows) -> str:
    with unittest.TestCase().assertRaises(D.DevicesError) as cm:
        D.check_rows(rows)
    return str(cm.exception)


BEAN = (
    '{"beans":[{"section":["turnouts","jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml"],'
    '"element":{"tag":"turnout","attrs":{"feedback":"MONITORING"},"children":[{"tag":"systemName","attrs":{},'
    '"text":"MTT999"},{"tag":"userName","column":"user_name"}]}}]}'
)


def unplaced(user="Test 999", **cells) -> dict:
    return blank(
        **{
            **dict(
                level="",
                layer="turnout",
                user_name=user,
                assignment="field",
                system_name="MTT999",
                jmri_name="MTT999",
                jmri_bean=BEAN,
                description="Added in PanelPro.",
            ),
            **cells,
        }
    )
