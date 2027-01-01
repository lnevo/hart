"""infer_block_lengths: lap shares, the missing reference block, and the 2026-11-08 data."""

import csv
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import plan_file  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
import infer_block_lengths as m  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
from lengths_fixture import LOOP1  # noqa: E402  loop 1 on the plan 5.3c (test_plan_routes holds it to the plan)


def read_rows(path, **kw):
    """The CSV's rows, with the file closed after reading."""
    with open(path, **kw) as f:
        return list(csv.DictReader(f))


BLOCKS = ["R", "A", "B"]


def lap(lap_index, times, step=32):
    return [
        dict(loco="L", log="x.log", step=str(step), lap_index=str(lap_index), block=b, transit_s=str(t))
        for b, t in times.items()
    ]


class Shares(unittest.TestCase):
    def test_full_laps(self):
        rows = lap(0, {"R": 10, "A": 30, "B": 60}) + lap(1, {"R": 10, "A": 30, "B": 60})
        out = m.infer(rows, loop_mm=1000, ref="R", blocks=BLOCKS)
        self.assertAlmostEqual(out["A"][0], 300)
        self.assertAlmostEqual(out["B"][0], 600)
        self.assertAlmostEqual(out["R"][0], 100)

    def test_lap_without_reference_is_scaled(self):
        # second lap is slower and lacks R: its A/B shares must still sum to 1 - share(R)
        rows = lap(0, {"R": 10, "A": 30, "B": 60}) + lap(1, {"A": 60, "B": 120})
        shares = m.lap_shares(rows, ref="R", blocks=BLOCKS)
        self.assertEqual(len(shares["A"]), 2)
        for a, b in zip(shares["A"], shares["B"]):
            self.assertAlmostEqual(a + b, 0.9)

    def test_low_steps_and_partial_laps_ignored(self):
        rows = lap(0, {"R": 10, "A": 30, "B": 60}) + lap(1, {"R": 99, "A": 1, "B": 1}, step=8) + lap(2, {"A": 5})
        self.assertEqual(len(m.lap_shares(rows, ref="R", blocks=BLOCKS)["A"]), 1)

    def test_lap_with_a_block_twice_is_dropped(self):
        rows = lap(0, {"R": 10, "A": 30, "B": 60}) + lap(1, {"R": 10, "A": 30, "B": 60}) + lap(1, {"A": 2})
        self.assertEqual(len(m.lap_shares(rows, ref="R", blocks=BLOCKS)["A"]), 1)

    def test_no_full_lap_raises(self):
        with self.assertRaises(ValueError):
            m.lap_shares(lap(0, {"A": 1, "B": 1}), ref="R", blocks=BLOCKS)


class Apply(unittest.TestCase):
    def test_each_detector_is_its_blocks_measured_length(self):
        import shutil, tempfile
        from pathlib import Path

        d = Path(tempfile.mkdtemp())
        plan = d / "block_lengths.csv"
        shutil.copyfile(m.block_lengths.PLAN, plan)
        shutil.copyfile(m.block_lengths.MEASURED, d / "block_lengths_measured.csv")
        before = (d / "block_lengths_measured.csv").read_text()
        result = dict.fromkeys(m.SENSOR_ROWS, (1000.0, 10.0, 5))
        with mock.patch.object(m.plan_routes, "plan_version", return_value="5.6I"):
            rows, mm = m.measured_rows(result, plan=plan)
        self.assertAlmostEqual(mm["Track East Lead"], 1000.0, delta=3)
        self.assertAlmostEqual(mm["Track K-2"], 1000.0, delta=3)
        by_id = {r.id: r for r in rows}
        self.assertEqual((by_id["block:33A-35A"].run, by_id["block:33A-35A"].date), ("loop1 laps", "2026-11-08"))
        self.assertIn("block:5C-7B", by_id)  # a loop2 row is kept
        # nothing written yet; write_measured writes them
        self.assertEqual((d / "block_lengths_measured.csv").read_text(), before)
        m.block_lengths.write_measured(rows, plan)
        self.assertEqual(m.block_lengths.read_measured(plan=plan)["block:33A-35A"].measured_in, 39.4)

    def test_the_note_names_the_plan_the_lengths_were_read_from(self):
        result = dict.fromkeys(m.SENSOR_ROWS, (1000.0, 10.0, 5))
        facts = plan_file.read()
        for name, version in ((Path(facts.file).name, facts.version), ("Lee Nevo Design Version 5.3c.any", "5.3c")):
            with self.subTest(name), mock.patch.object(m.plan_routes, "plan_path", return_value=Path("/x") / name):
                note = next(r.note for r in m.measured_rows(result)[0] if r.id == "block:33A-35A")
                self.assertTrue(note.startswith(f"timed share of the AnyRail {version} loop1 loop, "), note)

    def test_a_plan_file_with_no_version_in_its_name_stops(self):
        result = dict.fromkeys(m.SENSOR_ROWS, (1000.0, 10.0, 5))
        with (
            mock.patch.object(m.plan_routes, "plan_path", return_value=Path("/x/plan.any")),
            self.assertRaisesRegex(m.plan_routes.PlanRouteError, "no 'Version"),
        ):
            m.measured_rows(result)


class RecordedRuns(unittest.TestCase):
    def test_2026_11_08_lengths_sum_to_plan_loop(self):
        rows = read_rows(m.EVENTS, newline="")
        out = m.infer(rows, LOOP1.loop_mm)
        self.assertEqual(set(out), set(m.SENSOR_ROWS))
        total = sum(v[0] for v in out.values())
        self.assertAlmostEqual(total / LOOP1.loop_mm, 1.0, delta=0.002)
        # every block is pinned to within 5 cm across laps
        self.assertTrue(all(v[1] < 50 for v in out.values()), out)

    def test_pinned_puts_turnouts_on_the_plan_and_keeps_the_loop(self):
        rows = read_rows(m.EVENTS, newline="")
        out = m.pinned(m.infer(rows, LOOP1.loop_mm), *LOOP1)
        self.assertAlmostEqual(sum(v[0] for v in out.values()), LOOP1.loop_mm, delta=1)
        # the route starts where Switch 5's section starts, which is before Switch 5's points
        start = LOOP1.turnouts["Switch 5"] - out["Switch 5"][0] / 2
        pos = start
        for s in m.ROUTE_FROM_START:
            if s in LOOP1.turnouts:
                self.assertAlmostEqual(pos + out[s][0] / 2, LOOP1.turnouts[s], delta=10, msg=s)
            pos += out[s][0]
        # pinning only nudges blocks: a wrong plan turnout position would move them by metres
        raw = m.infer(rows, LOOP1.loop_mm)
        for b in raw:
            self.assertLess(abs(out[b][0] - raw[b][0]), 150, b)
        # the barn crossover: Switch 7b's section centre about 4.15 m from Switch 5's points
        c7 = start + sum(out[s][0] for s in m.ROUTE_FROM_START[:2]) + out["Switch 7b"][0] / 2
        self.assertAlmostEqual(c7, 4146, delta=30)


class PassOptions(unittest.TestCase):
    PINS = {"Switch 5": 0.0, "Switch 15": 1000.0}

    def test_an_unknown_keyword_is_refused(self):
        with self.assertRaises(TypeError):
            m.pass_centres([], "loop2", self.PINS, form="Switch 5")

    def test_the_ends_take_the_bs_prefix_and_must_be_pins(self):
        with self.assertRaisesRegex(ValueError, "the pass never lit BS Switch 5"):
            m.pass_centres([], "loop2", self.PINS, frm="BS Switch 5", to="BS Switch 15")
        with self.assertRaisesRegex(ValueError, "Scale is not a pin on the loop2 plan"):
            m.pass_centres([], "loop2", self.PINS, frm="BS Scale")

    def test_logs_with_no_usable_pass_report_none(self):
        with mock.patch.object(m.analyze, "parse_pass_log", return_value=[]), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(m.report_passes([Path(__file__)], "loop2", self.PINS), 0)
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
