"""The modules split out of analyze.py and gen_ctc_track_plan.py; docs/jmri/speedmatching/README.md"""

from __future__ import annotations

import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts", "jmri/layouts/hart/scripts/speedmatch")
import analyze  # noqa: E402
import analyze_log  # noqa: E402
import analyze_report  # noqa: E402
import ctc_plan_edit  # noqa: E402
import ctc_plan_icons  # noqa: E402
import ctc_plan_xml  # noqa: E402
import gen_ctc_track_plan as gen  # noqa: E402

ANALYZE_LOG = ("CFG_KEYS", "STATES", "_LogParser", "check_names", "parse_pass_log")
ANALYZE_REPORT = (
    "EVENT_FIELDS",
    "PROFILE_FIELDS",
    "Comparison",
    "Drift",
    "Key",
    "compare",
    "first_by_step",
    "fmt",
    "latest_runs",
    "pairings",
    "step_label",
    "top_drift",
    "write_events",
    "write_outputs",
)
CTC_EDIT = ("fix_brick_signal_levers", "patch_brick_sidi", "store_format", "_set_sidi_lists", "_ctc_uid_block")
CTC_ICONS = ("RAIL", "PTS_N", "PTS_R", "_save_gif", "_bresenham", "_punch_black")


class StillImportable(unittest.TestCase):
    def assert_same(self, script, module, names) -> None:
        for name in names:
            with self.subTest(name=name):
                self.assertIs(getattr(script, name), getattr(module, name))

    def test_analyze_names(self) -> None:
        self.assert_same(analyze, analyze_log, ANALYZE_LOG)
        self.assert_same(analyze, analyze_report, ANALYZE_REPORT)

    def test_gen_names(self) -> None:
        templates = [n for n in vars(ctc_plan_xml) if n.isupper()]
        self.assertGreaterEqual(len(templates), 20)
        self.assert_same(gen, ctc_plan_xml, templates)
        self.assert_same(gen, ctc_plan_edit, CTC_EDIT)
        self.assert_same(gen, ctc_plan_icons, CTC_ICONS)


class AnalyzeParts(unittest.TestCase):
    def test_a_pass_log_reads_from_analyze_log(self) -> None:
        lines = [
            "1.000 RUN loco=CSX 2121 direction=forward",
            "1.500 PATH BS A,BS B",
            "2.000 PASS step=24 from=BS A to=BS B",
            "3.000 SENS BS A ACTIVE",
            "4.000 SENS BS B ACTIVE",
            "5.000 PASSDONE reason=passed",
        ]
        (one,) = analyze_log.parse_pass_log(lines, "p.log")
        self.assertEqual((one["step"], one["path"], one["reason"]), (24, ["BS A", "BS B"], "passed"))
        self.assertEqual([e.sensor for e in one["events"]], ["BS A", "BS B"])

    def test_fmt_and_step_label(self) -> None:
        self.assertEqual((analyze_report.fmt(None), analyze_report.fmt(1.26)), ("", 1.3))
        row = {"step": 96, "occurrence": 2}
        self.assertEqual(analyze_report.step_label(row), "96#2")  # type: ignore[arg-type]


class CtcParts(unittest.TestCase):
    LEVER = '<sensoricon sensor="IS7:LEVER" x="12" y="379" />'

    def test_reposition_levers_takes_the_slots_given(self) -> None:
        self.assertIn('x="142"', ctc_plan_edit.reposition_levers(self.LEVER, {7: 2}))
        self.assertEqual(ctc_plan_edit.reposition_levers(self.LEVER, {}), self.LEVER)

    def test_gen_reposition_levers_passes_its_uid_slot(self) -> None:
        with mock.patch.object(gen, "UID_SLOT", {7: 1}):
            self.assertIn('x="77"', gen.reposition_levers(self.LEVER))

    def test_gen_write_cell_icons_writes_into_its_thin_dir(self) -> None:
        with tempfile.TemporaryDirectory() as t, warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            thin = Path(t) / "icons"
            with mock.patch.object(gen, "THIN_DIR", thin), mock.patch.object(gen, "JMRI_RES", Path(t) / "none"):
                gen.write_cell_icons()
            self.assertIn("cell-us.gif", {p.name for p in thin.glob("*.gif")})

    def test_gen_install_preference_icons_copies_from_its_folders(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            home, thin, gui = Path(t) / "home", Path(t) / "thin", Path(t) / "GUIObjects.xml"
            (home / "JMRI_UserFiles").mkdir(parents=True)
            thin.mkdir()
            (thin / "a.gif").write_bytes(b"GIF")
            gui.write_text("<x/>", encoding="utf-8")
            with (
                mock.patch.object(Path, "home", return_value=home),
                mock.patch.object(gen, "THIN_DIR", thin),
                mock.patch.object(gen, "GUI_XML", gui),
                mock.patch("builtins.print"),
            ):
                written = gen.install_preference_icons()
            ctc = home / "JMRI_UserFiles/ctc"
            self.assertEqual(written, [ctc / "icons/a.gif", ctc / "GUIObjects.xml"])


if __name__ == "__main__":
    unittest.main()
