"""The lower level's rows of devices.csv (level 1) against tables.xml: the public names and hardware ADR-005 fixes. The
name map that once held them (public_name_map.csv, then the pnm_ columns) is gone (R9e, ADR-029)."""

from __future__ import annotations

import re
import sys
import unittest
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

HART_ROOT = hartlib.root.REPO_ROOT / "jmri/layouts/hart"
from hartlib.layout import devices  # noqa: E402
from hartlib.layout import railroad  # noqa: E402

CSV_PATH = HART_ROOT / "data" / devices.MASTER_FILE
TABLES_PATH = HART_ROOT / "output" / "tables.xml"

# ADR-024 adds milepost intermediates (Mast 67, Mast A84): a bare number, lettered by level off the lower level.
MAST_PROPOSED_RE = re.compile(r"^(?:Mast (?:\d{1,3}[LR][ABC]?|\d{4}|[A-Z]?\d{2,3})|Bumper [A-Z0-9][\w -]*)$")
HEAD_PROPOSED_RE = re.compile(r"^Head (?:\d{1,3}[LR][AB]?|\d{4}|[A-Z]?\d{2,3})(?:\s+(Top|Bottom))?$")


def load_csv_rows() -> list[dict[str, str]]:
    """The lower level's rows of devices.csv in the device layers, each with its JMRI comment
    (hartlib.layout.devices.comment_of)."""
    return [
        {**row.cells(), "comment": devices.comment_of(row)}
        for row in devices.load(CSV_PATH)
        if row.level_cell == railroad.LOWER_LEVEL and row.layer != "sensor"
    ]


def turnout_user_names_by_system() -> dict[str, str]:
    root = ET.parse(TABLES_PATH).getroot()
    by_system: dict[str, str] = {}
    for turnout in root.iter("turnout"):
        system_name = (turnout.findtext("systemName") or "").strip()
        user_name = (turnout.findtext("userName") or "").strip()
        if system_name.startswith("M2T") and user_name.startswith("Switch "):
            by_system[system_name] = user_name
    return by_system


class StagingDeviceNamesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = load_csv_rows()
        cls.by_layer = defaultdict(list)
        for row in cls.rows:
            cls.by_layer[row["layer"]].append(row)

    def test_live_mqtt_turnouts_have_rows(self) -> None:
        turnouts = {row["user_name"]: row for row in self.by_layer["turnout"]}
        xml_turnouts = turnout_user_names_by_system()
        missing = [f"{system} {name}" for system, name in sorted(xml_turnouts.items()) if name not in turnouts]
        self.assertEqual(missing, [])
        self.assertEqual(
            {system: turnouts[name]["system_name"] for system, name in xml_turnouts.items()},
            {system: system for system in xml_turnouts},
        )
        self.assertTrue(turnouts["Switch 1"]["comment"].startswith("Node:"), turnouts["Switch 1"])

    def test_mast_and_head_names_match_adr_grammar(self) -> None:
        violations: list[str] = []
        for row in self.by_layer["mast"]:
            if not MAST_PROPOSED_RE.match(row["user_name"]):
                violations.append(f"mast {row['user_name']!r}")
        for row in self.by_layer["head"]:
            # IH9990 is the panel's turnout-mode lamp, not a field head.
            if row["role"] != "panel_status" and not HEAD_PROPOSED_RE.match(row["user_name"]):
                violations.append(f"head {row['user_name']!r}")
        self.assertEqual(violations, [])

    def test_live_tables_usernames_are_staging_rows(self) -> None:
        """Every live public userName of a lower level bean is a lower level row's user name. The main and upper levels'
        objects stand on internal system names (blocks IB:C3:, masts and heads on IH:HART:C3: heads;
        build_layout_le.py, hartlib.layout.level_masts): their rows are their level's."""
        from hartlib.layout import level_masts

        by_name = {(row["layer"], row["user_name"]) for row in self.rows}
        missing: list[str] = []

        root = ET.parse(TABLES_PATH).getroot()

        def child(el: ET.Element, tag: str) -> str:
            value = el.findtext(tag)
            return value.strip() if value else ""

        for turnout in root.iter("turnout"):
            user_name = child(turnout, "userName")
            system_name = child(turnout, "systemName")
            if user_name.startswith("Switch ") and system_name.startswith("M2T"):
                if ("turnout", user_name) not in by_name:
                    missing.append(f"turnout {user_name!r}")

        seen_blocks: set[str] = set()
        for block in root.iter("block"):
            system_name = (block.get("systemName") or child(block, "systemName")).strip()
            if not system_name.startswith("IB") or system_name.startswith("IB:C3:") or system_name in seen_blocks:
                continue
            seen_blocks.add(system_name)
            user_name = child(block, "userName")
            if user_name and ("block", user_name) not in by_name:
                missing.append(f"block {user_name!r}")

        for tag in ("signalmast", "virtualsignalmast"):
            for mast in root.iter(tag):
                user_name = child(mast, "userName")
                system_name = child(mast, "systemName")
                if level_masts.is_level_mast(system_name) or level_masts.is_level_virtual(system_name):
                    continue  # main and upper masts, visible or hidden, are named by their level's rule
                if user_name and ("mast", user_name) not in by_name:
                    missing.append(f"mast {user_name!r}")

        for head in root.iter("signalhead"):
            system_name = child(head, "systemName")
            user_name = child(head, "userName")
            if level_masts.is_level_head(system_name):
                continue
            if system_name.startswith("IH") and user_name and ("head", user_name) not in by_name:
                missing.append(f"head {user_name!r}")

        self.assertEqual(missing, [])

    def test_wired_hardware_carries_its_wiring_comment(self) -> None:
        """MQTT occupancy, feedback, head and turnout rows carry their wiring comment."""
        missing = [
            f"{row['layer']} {row['user_name']!r}"
            for row in self.rows
            if row["layer"] in {"occupancy", "fb", "head", "turnout"}
            # the lower level's internal heads (IH:HART:C1:*; ADR-024) are not wired, so they carry no port comment
            and re.match(r"^(?:M2T|M2S|IH|MTT)\d", row["system_name"])
            and not row["comment"].strip()
        ]
        self.assertEqual(missing, [])

    def test_mast_comments_name_the_protected_switch(self) -> None:
        by_name = {row["user_name"]: row for row in self.by_layer["mast"]}
        self.assertEqual(by_name["Mast 2L"]["comment"], "Brick | Switch 1")
        self.assertEqual(by_name["Mast 82"]["comment"], "Princess")


if __name__ == "__main__":
    unittest.main()
