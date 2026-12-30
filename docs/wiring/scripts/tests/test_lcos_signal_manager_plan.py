"""build_lcos_signal_manager_plan.load_live_ids: the detectors and turnouts are devices.csv's by layer and role, never by
name (hand-off row 8); a tables.xml bean with no devices.csv row is left out with a warning naming it."""

from __future__ import annotations

import contextlib
import datetime
import importlib.util
import io
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location(
    "build_lcos_signal_manager_plan", ROOT / "docs/wiring/scripts/build_lcos_signal_manager_plan.py"
)
PLAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PLAN)
from hartlib.layout.device_rows import MasterRow  # noqa: E402  on sys.path once the script has loaded


class LiveIds(unittest.TestCase):
    def test_an_unlisted_bean_is_named_and_left_out(self) -> None:
        doc = ET.parse(PLAN.TABLES)
        root = doc.getroot()
        sensors = next(s for s in root.iter("sensors") if "Mqtt" in (s.get("class") or ""))
        sensors.append(
            ET.fromstring(
                '<sensor inverted="false"><systemName>M2S9998</systemName>'
                "<userName>BS Ghost</userName><comment>Node: 99 Block: 8</comment></sensor>"
            )
        )
        turnouts = next(s for s in root.iter("turnouts") if "Mqtt" in (s.get("class") or ""))
        turnouts.append(
            ET.fromstring(
                '<turnout inverted="false"><systemName>M2T9998</systemName>'
                "<userName>Switch 998</userName><comment>Node: 99 Turnout: 8</comment>"
                "</turnout>"
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            tables = Path(tmp) / "tables.xml"
            doc.write(tables, encoding="utf-8", xml_declaration=True)
            err = io.StringIO()
            with mock.patch.object(PLAN, "TABLES", tables), contextlib.redirect_stderr(err):
                blocks, switches = PLAN.load_live_ids()
        self.assertNotIn("BS Ghost", blocks)
        self.assertNotIn("Switch 998", switches)
        self.assertIn("Switch 1", switches)
        self.assertTrue(blocks)
        self.assertIn("sensor M2S9998 (BS Ghost)", err.getvalue())
        self.assertIn("turnout M2T9998 (Switch 998)", err.getvalue())

    def test_the_committed_tables_warn_of_nothing(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            PLAN.load_live_ids()
        self.assertEqual(err.getvalue(), "")


class HandFilesByMastId(unittest.TestCase):
    """lcos_signal_logic.csv and lcos_signal_plan_notes.csv key a head by its mast's device ID and the head; the
    builder meets wiring.csv's heads by the user name the device master holds for that ID."""

    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "hand.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_an_id_reads_as_the_masters_name(self) -> None:
        path = self.write("mast,head,notes\nmast:5:B:west,S,a\n")
        got = PLAN.load_keyed(path, {"mast:5:B:west": "Mast West"})
        self.assertEqual(list(got), [("Mast West", "S")])
        self.assertEqual(got[("Mast West", "S")]["notes"], "a")

    def test_a_name_or_unknown_id_stops_naming_the_line(self) -> None:
        for cell in ("Mast 6LB", "mast:99:A:west"):
            with self.subTest(cell=cell):
                path = self.write(f"mast,head\nmast:5:B:west,S\n{cell},S\n")
                with self.assertRaisesRegex(PLAN.SignalPlanError, f"hand.csv:3: '{cell}' is no mast ID"):
                    PLAN.load_keyed(path, {"mast:5:B:west": "Mast 6LB"})

    def test_the_line_is_the_file_line_past_a_cell_of_two_lines(self) -> None:
        path = self.write('mast,head,notes\nmast:5:B:west,S,"two\nlines"\nmast:99:A:west,S,x\n')
        with self.assertRaisesRegex(PLAN.SignalPlanError, "hand.csv:4: 'mast:99:A:west' is no mast ID"):
            PLAN.load_keyed(path, {"mast:5:B:west": "Mast 6LB"})

    def test_mast_names_are_the_mast_rows(self) -> None:
        names = PLAN.mast_names()
        self.assertEqual(names["mast:5:B:west"], "Mast 6LB")
        self.assertNotIn("mast:5:B:west:single", names)  # the head row, not the mast

    def test_a_mast_id_on_two_levels_stops(self) -> None:
        rows = [
            MasterRow(1, "mast", "Mast 6LB", "home", id="mast:5:B:west"),
            MasterRow(2, "mast", "Mast 106LB", "home", id="mast:5:B:west"),
        ]
        with self.assertRaisesRegex(PLAN.SignalPlanError, "mast:5:B:west names Mast 6LB and Mast 106LB on two levels"):
            PLAN.mast_names(rows)

    def test_the_repo_files_meet_the_wired_heads(self) -> None:
        names = PLAN.mast_names()
        heads = set(PLAN.load_heads())
        self.assertEqual(set(PLAN.load_keyed(PLAN.LOGIC, names)), heads)
        self.assertEqual(set(PLAN.load_keyed(PLAN.NOTES, names)), heads)


class Legend(unittest.TestCase):
    def test_legend_follows_the_pin_rule_and_covers_ou5(self) -> None:
        text = "\n".join(PLAN.LEGEND)
        self.assertIn("OU5 → 32–39", text)
        self.assertIn("they need not be consecutive", text)
        self.assertNotIn("consecutive increasing", text)


class PlanErrors(unittest.TestCase):
    def test_a_malformed_port_id_raises_the_plan_error(self) -> None:
        with self.assertRaisesRegex(PLAN.SignalPlanError, "bad port_id nonsense"):
            PLAN.port_index("nonsense")

    def test_main_exits_with_the_plan_error(self) -> None:
        with (
            mock.patch.object(PLAN, "load_live_ids", return_value=({}, {})),
            mock.patch.object(PLAN, "signal_rows", side_effect=PLAN.SignalPlanError("signals differ: ['X']")),
            self.assertRaises(SystemExit) as stop,
        ):
            PLAN.main()
        self.assertEqual(stop.exception.code, "signals differ: ['X']")


class SameTreeSameFile(unittest.TestCase):
    def build(self, tmp: Path, name: str, clock: datetime.datetime) -> dict[str, bytes]:
        out = tmp / name
        wall = mock.MagicMock()
        wall.datetime.now.return_value.replace.return_value = clock
        with (
            mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "946684800"}),
            mock.patch("openpyxl.packaging.core.datetime", wall),
            mock.patch("openpyxl.writer.excel.datetime", wall),
            mock.patch.object(PLAN, "PLAN", out),
            mock.patch.object(PLAN, "ROOT", tmp),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(PLAN.main(), 0)
        with zipfile.ZipFile(out) as z:
            return {n: z.read(n) for n in z.namelist()}

    def test_two_builds_at_different_wall_clocks_hold_the_same_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = self.build(Path(tmp), "a.xlsx", datetime.datetime(2026, 12, 13, 12, 2, 37))
            second = self.build(Path(tmp), "b.xlsx", datetime.datetime(2026, 12, 13, 12, 2, 39))
        self.assertEqual(first, second)
        core = first["docProps/core.xml"].decode()
        self.assertIn(">2000-01-01T00:00:00Z</dcterms:created>", core)
        self.assertIn(">2000-01-01T00:00:00Z</dcterms:modified>", core)


if __name__ == "__main__":
    unittest.main()
