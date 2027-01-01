"""The beans of every level, which one process makes: hartlib.layout.tables_build.master_beans from the device master's
rows (naming-layers step 11; ADR-033 steps 1, 10 and 11).

- every main and upper device row has the beans its layer and role give, and every main and upper bean has a row;
- the startup LogixNG starts every main and upper turnout and detector, and their comments are in the lower level's form;
- the lower level's beans are the same made with or without the other levels, but for the helix blocks' sensor.

That the committed tables.xml holds these beans is build_tables.py --check's and check_device_master.py --check's.
What JMRI or discovery derives (block paths, mast properties) is left out: those change on a rediscovery."""

from __future__ import annotations

import copy
import dataclasses
import difflib
import sys
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import le_tables as lt  # noqa: E402
from hartlib.layout import block_lengths, railroad  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402
from hartlib.layout import devices, level_devices  # noqa: E402
from hartlib.layout import tables_build as tb  # noqa: E402
from schematic import jmri_xml  # noqa: E402

DERIVED = ("path", "properties")  # block paths (PanelPro) and mast properties (discovery): not a bean process's
LOGIXNG = ("LogixNG", "ConditionalNG", "DigitalMany", "ActionSensor", "ActionTurnout")
LEVELS = level_devices.LEVELS
HELIX = ("Track Helix Inner", "Track Helix Outer")  # lower level blocks with a row on every level they climb through


def committed() -> ET.Element:
    return tables.loads(paths.REPO_TABLES_XML.read_bytes()).root


def bean_text(el: ET.Element) -> str:
    """A bean on one line, without layout whitespace or what JMRI and discovery derive (DERIVED)."""
    e = copy.deepcopy(el)
    for tag in DERIVED:
        for c in e.findall(tag):
            e.remove(c)
    return lt.canon(e)


def section_of(sec: ET.Element) -> str:
    return f"{sec.tag} {(sec.get('class') or '').rsplit('.', 1)[-1]}".strip()


def diff(want: list[str], got: list[str]) -> str:
    lines = list(difflib.unified_diff(want, got, "alone", "every level", n=0, lineterm=""))
    return "\n".join(lines[:40] + ([f"... {len(lines) - 40} more lines"] if len(lines) > 40 else []))


class EveryLevelBeans(unittest.TestCase):
    def test_master_beans_makes_every_levels_beans(self) -> None:
        """No level is left to another process (GENERATED_LEVELS went in step 11): every main and upper row's names
        are among master_beans' beans."""
        rows = [r.cells() for r in devices.load()]
        made = {
            n
            for els in tb.master_beans(rows, block_lengths.operating_lengths(tb.BLOCK_LENGTHS)).values()
            for el in els
            for n in (tables.system_name(el), tables.user_name(el))
        }
        level = {
            n
            for r in rows
            if r["level"] in LEVELS and r["assignment"] != "none" and r["role"] != "lcc_alias"
            for n in (r["user_name"], tb.bean_name(r))
            if n
        }
        self.assertTrue(level)
        self.assertEqual(set(), level - made)


class MainUpperBeans(unittest.TestCase):
    """The main and upper beans as the committed tables.xml holds them."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.root = committed()
        cls.names = lt.level_bean_names()

    def test_every_main_and_upper_row_has_its_beans_and_every_bean_its_row(self) -> None:
        """The row-to-bean map: a switch one internal turnout, its LCC alias and feedback rows
        none (DIRECT feedback); a block (part or not) a names-only and a full block and a layout block, except a
        helix block, which is the lower level's bean; a detector one internal sensor; a head and a mast one bean
        each."""
        rows = [r for r in devices.load() if r.level_cell in LEVELS]
        got = Counter()
        for sec in tables.elements(self.root):
            for el in tables.elements(sec):
                if lt.is_level_bean(el, self.names) and el.tag not in LOGIXNG:
                    got[(el.tag, tables.user_name(el))] += 1
        want = Counter()
        for r in rows:
            layer, user = r.layer, r.user_name
            if layer == "turnout" and r.role == "turnout":
                want[("turnout", user)] += 1
            elif layer == "block" and user not in HELIX:
                want[("block", user)] += 2
                want[("layoutblock", user)] += 1
            elif layer == "occupancy":
                want[("sensor", user)] += 1
            elif layer == "head":
                want[("signalhead", user)] += 1
            elif layer == "mast":
                tag = "virtualsignalmast" if r.jmri_name.startswith("IF$vsm:") else "signalmast"
                want[(tag, user)] += 1
        self.assertEqual(sorted((want - got).items()), [], "rows with no bean")
        self.assertEqual(sorted((got - want).items()), [], "beans with no row")

    def test_every_turnout_and_detector_starts_clear_or_set(self) -> None:
        """The startup LogixNG: one ActionTurnout per main and upper turnout and one ActionSensor per block sensor."""
        beans = Counter(
            section_of(sec) if sec.tag != "LogixNGDigitalActions" else el.tag
            for sec in tables.elements(self.root)
            for el in tables.elements(sec)
            if lt.is_level_bean(el, self.names)
        )
        self.assertTrue(beans["ActionTurnout"] and beans["ActionSensor"])
        self.assertEqual(beans["ActionTurnout"], beans["turnouts InternalTurnoutManagerXml"])
        self.assertEqual(beans["ActionSensor"], beans["sensors InternalSensorManagerXml"])

    def test_a_main_or_upper_bean_is_found_by_its_row_not_its_name(self) -> None:
        """is_level_bean reads the rows: a turnout row bound to a physical name (a swap, ADR-028) is still a main or
        upper bean, and a lower level bean is not one."""
        rows = [
            dataclasses.replace(r, jmri_name="M2T3308", assignment="field", start="")
            if r.id == "switch:107" and r.level == 2
            else r
            for r in devices.load()
        ]
        names = lt.level_bean_names(rows=rows)
        turnout = ET.fromstring("<turnout><systemName>M2T3308</systemName><userName>Switch 107</userName></turnout>")
        self.assertTrue(lt.is_level_bean(turnout, names))
        lower_level = ET.fromstring("<turnout><systemName>M2T408</systemName><userName>Switch 1</userName></turnout>")
        self.assertFalse(lt.is_level_bean(lower_level, names))


class Comments(unittest.TestCase):
    def test_the_comments_are_in_stagings_form(self) -> None:
        """The lower level's words: no main and upper comment names a build script or the old
        "virtual (device map)" note; a bean no field device drives says level_devices.VIRTUAL_NOTE, as a lower level
        head on an internal name does; a block names its detector first."""
        for r in (r.cells() for r in devices.load() if r.level_cell in LEVELS):
            c = r["bean_comment"]
            if not c:
                continue
            with self.subTest(row=r["user_name"]):
                self.assertNotIn(".py", c)
                self.assertNotIn("device map", c)
                if r["layer"] in ("turnout", "occupancy", "head"):
                    self.assertIn(
                        f"| {level_devices.VIRTUAL_NOTE}" if r["layer"] != "occupancy" else level_devices.VIRTUAL_NOTE,
                        c,
                    )
                if r["layer"] == "block":
                    self.assertRegex(c, r"^BS .+ / IS:HART:C3:B:")


class StagingAlone(unittest.TestCase):
    """The lower level's beans made with the other levels are the ones made alone, but for the helix blocks' sensor (the
    main or upper helix detector binds the lower level's helix block)."""

    def test_staging_beans_are_the_same_but_the_helix_blocks_sensor(self) -> None:
        rows = devices.load()
        cells = [r.cells() for r in rows]
        lengths = block_lengths.operating_lengths(tb.BLOCK_LENGTHS)
        every = tb.master_beans(cells, lengths)
        alone = tb.master_beans(cells, lengths, (railroad.LOWER_LEVEL,))
        names = lt.level_bean_names(rows=rows)
        for key, els in alone.items():
            with self.subTest(section=key):
                level = [bean_text(el) for el in every[key] if not lt.is_level_bean(el, names)]
                mine = [bean_text(el) for el in els]
                helix = [i for i, (a, b) in enumerate(zip(mine, level)) if a != b]
                self.assertEqual(len(mine), len(level))
                got = {tables.user_name(els[i]) for i in helix}
                self.assertLessEqual(got, set(HELIX), diff(mine, level))
                if key in (jmri_xml.BLOCKS, jmri_xml.LAYOUT_BLOCKS):
                    self.assertEqual(set(HELIX), got)


if __name__ == "__main__":
    unittest.main()
