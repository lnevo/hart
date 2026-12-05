"""Car queue and Operations Pro merge rules."""

import argparse
import contextlib
import io
import sys
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

import car_compare  # noqa: E402
import car_fields  # noqa: E402
import car_ops_roster  # noqa: E402
import car_repo  # noqa: E402
import cars  # noqa: E402

LIVE = """<operations-config><roads><road name="PRR" /></roads><types /><colors />
<cars><car id="PRR1" roadName="PRR" roadNumber="1" locationId="9" moves="7" /></cars>
</operations-config>"""
MERGED = """<operations-config><cars>
<car id="PRR1" roadName="PRR" roadNumber="1" moves="0" />
<car id="NW2" roadName="NW" roadNumber="2" type="Flatcar" color="Black" />
</cars></operations-config>"""


class QueueTests(unittest.TestCase):
    def test_new_car_needs_every_step(self):
        queue = []
        car_repo.enqueue(queue, "NW2", "new car")
        self.assertEqual((queue[0]["sts"], queue[0]["ops"]), ("", ""))

    def test_photo_only_needs_a_card(self):
        queue = []
        car_repo.enqueue(queue, "NW2", "photo added")
        self.assertTrue(queue[0]["sts"] and queue[0]["ops"])
        self.assertEqual(queue[0]["card_built"], "")

    def test_requeue_resets_unprinted_card(self):
        queue = []
        car_repo.enqueue(queue, "NW2", "new car")
        queue[0]["card_built"] = "2026-10-31"
        car_repo.enqueue(queue, "NW2", "photo added")
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["card_built"], "")
        self.assertEqual(queue[0]["sts"], "")


class OpsMergeTests(unittest.TestCase):
    def test_adds_car_and_keeps_session_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            live = tmp / "live.xml"
            live.write_text(LIVE)
            merged = tmp / "merged.xml"
            merged.write_text(MERGED)
            self.assertEqual(car_ops_roster.merge_ops(live, ["PRR1", "NW2"], merged), ["NW2"])
            root = ET.parse(live).getroot()
            found = {c.get("id"): c for c in root.findall("./cars/car")}
            self.assertEqual(found["PRR1"].get("locationId"), "9")
            self.assertEqual(found["PRR1"].get("moves"), "7")
            self.assertIn("NW", [r.get("name") for r in root.find("roads")])

    def test_keeps_header(self):
        live_text = '<?xml version="1.0"?>\n<!DOCTYPE operations-config SYSTEM "x.dtd">\n' + LIVE
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            live = tmp / "live.xml"
            live.write_text(live_text)
            merged = tmp / "merged.xml"
            merged.write_text(MERGED)
            self.assertEqual(car_ops_roster.merge_ops(live, ["NW2"], merged), ["NW2"])
            self.assertIn("DOCTYPE", live.read_text())


class OutOfServiceTests(unittest.TestCase):
    def merge(self, live_text, out):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            live = tmp / "live.xml"
            live.write_text(live_text)
            merged = tmp / "merged.xml"
            merged.write_text(MERGED)
            car_ops_roster.merge_ops(live, [], merged, out_of_service=out)
            return ET.parse(live).getroot().find("cars/car")

    def test_flag_set_and_session_state_kept(self):
        car = self.merge(LIVE, {"PRR1"})
        self.assertEqual(car.get("outOfService"), "true")
        self.assertEqual(car.get("moves"), "7")

    def test_flag_cleared_when_repository_clears_it(self):
        car = self.merge(LIVE.replace('moves="7"', 'moves="7" outOfService="true"'), set())
        self.assertIsNone(car.get("outOfService"))

    def test_ids_come_from_the_column(self):
        rows = [{"roster_id": "NW2", "out_of_service": "yes"}, {"roster_id": "PRR1"}]
        self.assertEqual(car_repo.out_of_service_ids(rows), {"NW2"})


class SeedCopyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.data = tmp / "data"
        self.inputs = tmp / "inputs"
        self.data.mkdir()
        self.inputs.mkdir()
        self.masters = (self.data / "a.csv", self.data / "b.xml")
        for m in self.masters:
            m.write_text("master " + m.name)
            (self.inputs / m.name).write_text("master " + m.name)

    def test_same(self):
        lines = car_compare.seed_copy_report(self.inputs, self.masters)
        self.assertEqual(lines, ["  a.csv: same", "  b.xml: same"])

    def test_differs_names_the_fix(self):
        (self.inputs / "b.xml").write_text("old")
        lines = car_compare.seed_copy_report(self.inputs, self.masters)
        self.assertEqual(lines[0], "  a.csv: same")
        self.assertEqual(lines[1], "  b.xml: differs")
        self.assertIn("bin/cars seed-copy", lines[-1])

    def test_missing_copy_differs(self):
        (self.inputs / "a.csv").unlink()
        lines = car_compare.seed_copy_report(self.inputs, self.masters)
        self.assertIn("differs", lines[0])

    def test_submodule_missing_is_said(self):
        lines = car_compare.seed_copy_report(self.inputs / "nope", self.masters)
        self.assertEqual(len(lines), 1)
        self.assertIn("submodule", lines[0])

    def test_missing_master_is_reported_and_compare_continues(self):
        self.masters[0].unlink()
        lines = car_compare.seed_copy_report(self.inputs, self.masters)
        self.assertEqual(lines[0], "  a.csv: master is missing")
        self.assertEqual(lines[1], "  b.xml: same")

    def test_hint_names_the_narrow_command(self):
        (self.inputs / "b.xml").write_text("old")
        self.assertIn("bin/cars seed-copy", car_compare.seed_copy_report(self.inputs, self.masters)[-1])

    def test_sync_copies_only_the_masters(self):
        (self.inputs / "b.xml").write_text("old")
        (self.inputs / "other.txt").write_text("keep")
        car_repo.sync_seed_copies(self.inputs, self.masters)
        self.assertEqual((self.inputs / "b.xml").read_text(), "master b.xml")
        self.assertEqual((self.inputs / "other.txt").read_text(), "keep")

    def test_sync_stops_clearly_without_the_submodule(self):
        with self.assertRaises(car_repo.CardPipelineError) as ctx:
            car_repo.sync_seed_copies(self.inputs / "nope", self.masters)
        self.assertIn("submodule", str(ctx.exception))

    def test_sync_stops_on_missing_master_before_copying(self):
        self.masters[1].unlink()
        (self.inputs / "a.csv").write_text("old")
        with self.assertRaises(car_repo.CardPipelineError):
            car_repo.sync_seed_copies(self.inputs, self.masters)
        self.assertEqual((self.inputs / "a.csv").read_text(), "old")


class FieldDifferenceTests(unittest.TestCase):
    """compare: field differences for cars held by the repository and a tool."""

    def row(self, rid="NW2", **kw):
        base = {
            "roster_id": rid,
            "roster_road": "NW",
            "road_number": rid[2:],
            "car_type": "Flatcar",
            "roster_length_ft": "52",
            "color": "Black",
            "notes": "owner note",
        }
        base.update(kw)
        return base

    def ops(self, tmp, cars_xml):
        path = Path(tmp) / "ops.xml"
        path.write_text(f"<operations-config><cars>{cars_xml}</cars></operations-config>")
        return path

    def diffs(self, rows, path):
        return car_fields.field_diffs(
            car_fields.expected_cars(rows, car_fields.OPS_SKIP_TYPES),
            car_ops_roster.ops_car_attrs(path),
            car_fields.OPS_FIELDS,
        )

    def test_match_reports_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.ops(
                tmp, '<car id="NW2" roadName="NW" roadNumber="2" type="Flatcar" length="52" color="Black"/>'
            )
            self.assertEqual(self.diffs([self.row()], path), [])

    def test_single_field_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.ops(
                tmp, '<car id="NW2" roadName="NW" roadNumber="2" type="Flatcar" length="50" color="Black"/>'
            )
            self.assertEqual(self.diffs([self.row()], path), [("NW2", "length", "52", "50")])

    def test_field_the_tool_does_not_carry_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.ops(
                tmp, '<car id="NW2" roadName="NW" roadNumber="2" type="Flatcar" length="52" color="Black" weight="1"/>'
            )
            row = self.row(notes="changed", capy_lbs="99", ld_lmt_lbs="5")
            self.assertEqual(self.diffs([row], path), [])

    def test_type_is_not_compared_and_missing_cars_are_not_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.ops(
                tmp, '<car id="NW2" roadName="NW" roadNumber="2" type="Coke Hopper" length="52" color="Black"/>'
            )
            rows = [self.row("NW2", car_type="Hopper"), self.row("NW6")]  # NW6 is not in the tool
            self.assertEqual(self.diffs(rows, path), [])

    def test_blank_repository_column_is_skipped_before_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.ops(tmp, '<car id="NW2" roadName="NW" roadNumber="2" type="Flatcar" length="50" color="Red"/>')
            row = self.row(roster_length_ft="", color="")
            self.assertEqual(self.diffs([row], path), [])

    def test_missing_tool_file_is_not_reported_as_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            car_compare.print_if_present(Path("/nonexistent/ops.xml"), False, lambda: [])
        self.assertIn("Cannot check: /nonexistent/ops.xml is missing", out.getvalue())
        self.assertNotIn("Field differences", out.getvalue())

    def test_seed_metadata_copy(self):
        gen, reason = car_fields.seed_helpers()
        if gen is None:
            self.skipTest(reason)
        header = "roster_id,road_name,road_number,car_type,car_class,notes\n"
        repo = [
            {"roster_id": "NW1", "car_type": "Coal", "car_class": "HM", "notes": "CarImagesFinal/a"},
            {"roster_id": "NW2", "car_type": "Boxcar", "car_class": "XM", "notes": "CarImagesFinal/b"},
            {"roster_id": "NW3", "car_type": "Coach", "car_class": "", "notes": "CarImagesFinal/c"},
            {"roster_id": "NW4", "car_type": "Boxcar", "car_class": "XM", "notes": "no photo"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "m.csv"
            copy.write_text(
                header
                + "NW1,,,Hopper,HM,CarImagesFinal/a\n"  # Coal reads as Hopper: same
                + "NW2,,,Flatcar,XI,CarImagesFinal/x\n"  # type, class and notes differ
                + "NW3,,,Boxcar,,CarImagesFinal/c\n"  # passenger car: skipped
                + "NW4,,,Flatcar,XM,other\n"  # no photo: skipped
            )
            diffs = car_fields.seed_meta_diffs(repo, copy, gen)
        self.assertEqual(
            diffs,
            [
                ("NW2", "car_class", "XM", "XI"),
                ("NW2", "car_type", "Boxcar", "Flatcar"),
                ("NW2", "notes", "CarImagesFinal/b", "CarImagesFinal/x"),
            ],
        )

    def test_added_cars_marks_and_remarks(self):
        gen, reason = car_fields.seed_helpers()
        if gen is None:
            self.skipTest(reason)
        rows = [self.row("NW2", car_type="Hopper"), self.row("NW3", car_type="Caboose")]
        added = {
            "NW2": {"reporting_marks": "NW2", "remarks": "Hopper 50ft"},
            "NW3": {"reporting_marks": "XX", "remarks": "x"},  # caboose: not an STS freight car
        }
        self.assertEqual(
            car_fields.added_cars_diffs(rows, added, gen),
            [("NW2", "remarks", "Hopper 52ft", "Hopper 50ft")],
        )

    def test_limit_and_all(self):
        diffs = [(f"NW{i}", "length", "52", "50") for i in range(25)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            car_fields.print_diffs(diffs, False)
        text = out.getvalue()
        self.assertIn("Field differences: 25", text)
        self.assertEqual(text.count("repo="), 20)
        self.assertIn("+5 more (--all)", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            car_fields.print_diffs(diffs, True)
        self.assertEqual(out.getvalue().count("repo="), 25)
        self.assertNotIn("more (--all)", out.getvalue())

    def test_line_format(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            car_fields.print_diffs([("NW2", "length", "52", "50")], False)
        self.assertIn("NW2 length: repo='52' tool='50'", out.getvalue())


def queued(roster_id):
    return {
        "roster_id": roster_id,
        "reason": "new car",
        "queued": "d",
        "card_built": "",
        "card_printed": "",
        "sts": "",
        "ops": "",
    }


class PublishStsFailureTests(unittest.TestCase):
    """A failed STS step makes publish fail, naming the step; the STS tools are stubbed, never run."""

    def stubbed(self, codes: dict[str, int]) -> contextlib.ExitStack:
        """Stub the rebuild, the queue files, the Operations Pro merge and the STS tools; each STS tool exits with
        codes[tool name]. Records the tools run in self.ran and the last queue written in self.final."""
        queue = [queued("A1")]
        self.ran: list[str] = []
        self.final: list[dict[str, str]] = []

        def fake_run(cmd, **_kw):
            name = Path(cmd[1]).name
            self.ran.append(name)
            return SimpleNamespace(returncode=codes[name])

        def write_queue(q):
            self.final = [dict(x) for x in q]

        stack = contextlib.ExitStack()
        for patch in (
            unittest.mock.patch.object(cars, "publish_gate"),
            unittest.mock.patch("build_car_roster_sor.main"),
            unittest.mock.patch.object(cars, "read_queue", return_value=queue),
            unittest.mock.patch.object(cars, "write_queue", side_effect=write_queue),
            unittest.mock.patch.object(cars, "read_rows", return_value=([], [])),
            unittest.mock.patch.object(cars, "merge_ops", return_value=["A1"]),
            unittest.mock.patch.object(cars, "sync_seed_copies"),
            unittest.mock.patch.object(cars.subprocess, "run", side_effect=fake_run),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            stack.enter_context(patch)
        return stack

    def publish(self, codes: dict[str, int]) -> None:
        with self.stubbed(codes):
            cars.cmd_publish(argparse.Namespace(only=None, skip_check=[], ops_live="/nonexistent"))

    def test_both_steps_pass(self):
        self.publish({"add_hart_cars.py": 0, "sync_hart_status.py": 0})
        self.assertEqual(self.ran, ["add_hart_cars.py", "sync_hart_status.py"])
        self.assertTrue(self.final[0]["sts"] and self.final[0]["ops"])

    def test_add_failure_names_the_step_and_keeps_the_car_queued(self):
        with self.assertRaises(cars.CardPipelineError) as ctx:
            self.publish({"add_hart_cars.py": 3, "sync_hart_status.py": 0})
        self.assertEqual(
            str(ctx.exception),
            "Publish: STS step failed:\n  add_hart_cars.py exited 3; these cars stay queued for STS: A1",
        )
        self.assertEqual(self.ran, ["add_hart_cars.py", "sync_hart_status.py"])
        self.assertEqual(self.final[0]["sts"], "")
        self.assertTrue(self.final[0]["ops"], "the Operations Pro merge still runs")

    def test_status_sync_failure_names_the_step(self):
        with self.assertRaises(cars.CardPipelineError) as ctx:
            self.publish({"add_hart_cars.py": 0, "sync_hart_status.py": 2})
        self.assertEqual(
            str(ctx.exception),
            "Publish: STS step failed:\n  sync_hart_status.py (out-of-service sync) exited 2",
        )
        self.assertTrue(self.final[0]["sts"])

    def test_main_exits_non_zero_with_the_message(self):
        """main() turns the failure into a non-zero exit carrying the message."""
        with (
            unittest.mock.patch.object(sys, "argv", ["cars.py", "publish"]),
            self.stubbed({"add_hart_cars.py": 1, "sync_hart_status.py": 1}),
            self.assertRaises(SystemExit) as ctx,
        ):
            cars.main()
        self.assertIn("add_hart_cars.py exited 1", str(ctx.exception.code))
        self.assertIn("sync_hart_status.py (out-of-service sync) exited 1", str(ctx.exception.code))
        self.assertIsInstance(ctx.exception.__cause__, cars.CardPipelineError)


class MidIntakeRowTests(unittest.TestCase):
    """Rows the pipeline writes mid intake (cars.py add's questionnaire row, an intake crop to review, which
    read_cars' rules do not take yet) read back in every command: car_repo.read_rows and the card build take them."""

    def test_rows_mid_intake_read_back(self):
        from hartlib import operations

        cols = operations.CAR_COLUMNS
        added = dict.fromkeys(cols, "") | {
            "reporting_marks": "NW",
            "road_number": "99999",
            "car_type": "Boxcar",
            "roster_id": "NW99999",
            "roster_road": "NW",
            "match_confidence": "questionnaire",
        }
        cropped = dict.fromkeys(cols, "") | {
            "source_image": "IMG_1.png",
            "crop_status": "review",
            "reporting_marks": "PRR",
            "road_number": "1",
            "car_type": "Flatcar",
            "match_confidence": "intake",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image_metadata.csv"
            path.write_text(
                ",".join(cols) + "\n" + "".join(",".join(r[c] for c in cols) + "\n" for r in (added, cropped)),
                encoding="utf-8",
            )
            with self.assertRaises(operations.OpsDataError):
                operations.read_cars(path)
            with unittest.mock.patch.object(car_repo, "METADATA", path):
                rows, header = car_repo.read_rows()
            self.assertEqual([r["roster_id"] for r in rows], ["NW99999", ""])
            self.assertEqual(header, cols)
            self.assertEqual(len(operations.read_car_rows(path, check=False)), 2)

    def test_main_turns_a_hartlib_stop_into_one_line(self):
        """A master hartlib stops on ends cars.py with its message, not a traceback."""
        from hartlib import operations

        bad = operations.OpsDataError("loco_queue.csv:2: cs105 'x' is not a date (YYYY-MM-DD)")
        with (
            unittest.mock.patch.object(sys, "argv", ["cars.py", "status"]),
            unittest.mock.patch.object(cars, "cmd_status", side_effect=bad),
            self.assertRaises(SystemExit) as ctx,
        ):
            cars.main()
        self.assertEqual(ctx.exception.code, str(bad))


if __name__ == "__main__":
    unittest.main()
