"""Small tables for the store_split tests; the rules: wiki/decisions/ADR-029-tables-xml-is-an-output.md"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as D  # noqa: E402
from hartlib.layout import store_split as ss  # noqa: E402
from hartlib.layout import tables_build as tb  # noqa: E402
from master_edit import fixture_id  # noqa: E402

TURNOUTS = 'class="jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml"'
MEMORIES = 'class="jmri.managers.configurexml.DefaultMemoryManagerXml"'
BLOCKS = 'class="jmri.configurexml.BlockManagerXml"'
LBLOCKS = 'class="jmri.jmrit.display.layoutEditor.configurexml.LayoutBlockManagerXml"'
LOGICS = 'class="jmri.managers.configurexml.DefaultSignalMastLogicManagerXml"'
TIMEBASE = 'class="jmri.jmrit.simpleclock.configurexml.SimpleTimebaseXml"'
ISENSORS = 'class="jmri.jmrix.internal.configurexml.InternalSensorManagerXml"'


def blank(**cells) -> dict:
    row = dict.fromkeys(D.COLUMNS, "")
    row.update({"level": "1", "description": "A device.", **cells})
    if row["level"] and "id" not in cells:  # check_rows wants one on every row with a level
        row["id"] = fixture_id(row)
    return row


ROWS = [
    blank(
        layer="turnout",
        role="lcc_alias",
        user_name="DCC Switch 1",
        assignment="field",
        system_name="MTT100",
        jmri_name="MTT100",
        wiring="Node: 4 Turnout: 0",
    ),
    blank(
        layer="turnout",
        role="turnout",
        user_name="Switch 1",
        assignment="field",
        system_name="M2T408",
        jmri_name="Switch 1",
        jmri_comment="bound by its user name",
    ),
    blank(
        layer="block",
        role="os",
        user_name="OS Switch 1",
        assignment="field",
        system_name="IB:AUTO:0033",
        jmri_name="IB:AUTO:0033",
        layout_block="ILB33",
        jmri_comment="Brick CP, Switch 1",
    ),
    blank(
        layer="block",
        role="track",
        user_name="Track 5",
        assignment="field",
        system_name="IB:AUTO:0040",
        jmri_name="IB:AUTO:0040",
        layout_block="ILB40",
        jmri_comment="Track 5",
        written_by="build_device_map.py",
    ),
]


def bean(tag: str, system: str, user: str = "", comment: str = "", **attrs) -> str:
    a = "".join(f' {k}="{v}"' for k, v in attrs.items())
    kids = f"<systemName>{system}</systemName>" + (f"<userName>{user}</userName>" if user else "")
    kids += f"<comment>{comment}</comment>" if comment else ""
    return f"<{tag}{a}>{kids}</{tag}>"


def doc(
    memories: str = "",
    timebase_rate: str = "1.0",
    turnouts: str | None = None,
    blocks: str | None = None,
    logic_enabled: str = "yes",
    panel_x: str = "10",
    extra: str = "",
    isensors: str = "",
    template: bool = False,
) -> ET.Element:
    """A small tables root: a known section of each kind the tests need; `template` leaves out the build's part."""
    if turnouts is None:
        turnouts = bean("turnout", "MTT100", "DCC Switch 1", "Node: 4 Turnout: 0") + bean(
            "turnout", "M2T408", "Switch 1", "bound by its user name"
        )
    if blocks is None:
        blocks = bean("block", "IB:AUTO:0033", "OS Switch 1", "Brick CP, Switch 1", systemName="IB:AUTO:0033")
    mem = bean("memory", "IMCURRENTTIME", "Current time") + memories
    build = not template
    text = (
        "<layout-config>"
        "<jmriversion><major>5</major></jmriversion>"
        f"<sensors {ISENSORS}><defaultInitialState>unknown</defaultInitialState>"
        + (bean("sensor", "IS:HART:C3:B:101", "BS 101") if build else "")
        + isensors
        + "</sensors>"
        f"<turnouts {TURNOUTS}><operations automate='false'/>" + (turnouts if build else "") + "</turnouts>"
        f"<memories {MEMORIES}>{mem}</memories>"
        f"<blocks {BLOCKS}><defaultspeed>Normal</defaultspeed>" + (blocks if build else "") + "</blocks>"
        f"<layoutblocks {LBLOCKS}>"
        + (bean("layoutblock", "ILB33", "OS Switch 1", systemName="ILB33") if build else "")
        + "</layoutblocks>"
        f"<signalmastlogics {LOGICS}><logicDelay>500</logicDelay>"
        + (
            f'<signalmastlogic source="Mast 2L"><sourceSignalMast>Mast 2L</sourceSignalMast>'
            f"<enabled>{logic_enabled}</enabled></signalmastlogic>"
            if build
            else ""
        )
        + "</signalmastlogics>"
        f'<timebase {TIMEBASE} rate="{timebase_rate}" />'
        + extra
        + (f'<LayoutEditor name="HART Railroad"><positionablelabel x="{panel_x}" /></LayoutEditor>' if build else "")
        + "</layout-config>"
    )
    root = ET.fromstring(text)
    tb.finish(root)
    return root


def plan(base, repo, store, template=None, rows=ROWS):
    template = template if template is not None else doc(template=True)
    return ss.plan(base, repo, store, template, rows)


def kinds(p: ss.Plan) -> dict[str, list[str]]:
    return {k: [i.where for i in p.of(k)] for k in ss.KINDS if p.of(k)}
