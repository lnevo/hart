"""Device rows and lengths for the tables_build tests: wiki/decisions/ADR-029-tables-xml-is-an-output.md"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as D  # noqa: E402


def blank(**cells) -> dict:
    row = dict.fromkeys(D.COLUMNS, "")
    row.update({"level": "1", "description": "A device.", **cells})
    return row


def rows() -> list[dict]:
    """A small lower level: one turnout with its alias and feedback, a block and its detector, a wired and a virtual
    head, a head mast and a hidden mast."""
    return [
        blank(
            layer="turnout",
            role="turnout",
            id="switch:1",
            user_name="Switch 1",
            assignment="field",
            system_name="M2T408",
            jmri_name="M2T408",
            dcc="100",
            wiring="Node: 4 Turnout: 0 | OU: 1 Ports: 1,2",
        ),
        blank(
            layer="turnout",
            role="lcc_alias",
            id="dcc:1",
            user_name="DCC Switch 1",
            assignment="field",
            system_name="MTT100",
            jmri_name="MTT100",
            dcc="100",
            wiring="Node: 4 Turnout: 0 | OU: 1 Ports: 1,2",
        ),
        blank(
            layer="fb",
            role="fb",
            id="fb:1:N",
            user_name="FB Switch 1 N",
            assignment="field",
            system_name="M2S470",
            jmri_name="M2S470",
            wiring="Node: 4 Sensor: 3 | IN: 1 Ports: 1",
        ),
        blank(
            layer="fb",
            role="fb",
            id="fb:1:R",
            user_name="FB Switch 1 R",
            assignment="field",
            system_name="M2S471",
            jmri_name="M2S471",
            wiring="Node: 4 Sensor: 4 | IN: 1 Ports: 2",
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
            layer="occupancy",
            role="os",
            user_name="BS Switch 1",
            assignment="field",
            system_name="M2S401",
            jmri_name="M2S401",
            wiring="Node: 4 Block: 2",
            blocks="OS Switch 1",
        ),
        blank(
            layer="mast",
            role="home",
            user_name="Mast 2L",
            assignment="virtual",
            system_name="IF$shsm:basic:one-searchlight(IH:HART:C1:2L)",
            jmri_name="IF$shsm:basic:one-searchlight(IH:HART:C1:2L)",
            jmri_comment="Brick | Switch 1",
        ),
        blank(
            layer="mast",
            role="hidden",
            user_name="Mast 4LA",
            assignment="virtual",
            system_name="IF$vsm:basic:one-low($1001)",
            jmri_name="IF$vsm:basic:one-low($1001)",
            jmri_comment="Brick",
        ),
        blank(
            layer="head",
            role="head",
            user_name="Head 2L",
            assignment="virtual",
            system_name="IH:HART:C1:2L",
            jmri_name="IH:HART:C1:2L",
            jmri_comment="Brick | Switch 1",
        ),
        blank(
            layer="head",
            role="head",
            user_name="Head 6LB",
            assignment="field",
            system_name="IH432",
            jmri_name="IH432",
            wiring="Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3",
        ),
        blank(level="2", layer="block", role="track", user_name="Track 101-103", assignment="none"),
    ]


LENGTHS = {"OS Switch 1": 9.2}  # block name -> operating length in inches (block_lengths.operating_lengths)


STORE = b"""<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <signalmasts>
    <signalmast class="x">
      <systemName>IF$shsm:basic:one-searchlight(IH432)</systemName>
      <userName>Mast 6LB</userName>
      <properties>
        <property>
          <key>intermediateSignal</key>
          <value class="java.lang.Boolean">true</value>
        </property>
      </properties>
      <unlit allowed="no" />
    </signalmast>
    <virtualsignalmast class="y">
      <systemName>IF$vsm:basic:one-low($1001)</systemName>
      <userName>Mast 4LA</userName>
      <unlit allowed="yes" />
    </virtualsignalmast>
  </signalmasts>
  <signalmastlogics>
    <logicDelay>500</logicDelay>
    <signalmastlogic source="Mast 6LB">
      <sourceSignalMast>Mast 6LB</sourceSignalMast>
      <destinationMast destination="Mast 4LA">
        <destinationSignalMast>Mast 4LA</destinationSignalMast>
        <enabled>yes</enabled>
      </destinationMast>
    </signalmastlogic>
  </signalmastlogics>
  <filehistory />
  <!--Written by JMRI-->
</layout-config>
"""
