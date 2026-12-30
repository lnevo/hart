"""speedmatch/speed_table.py (analyze.py speed-by-step) and analyze.py's named errors. No JMRI, no layout."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SM = ROOT / "jmri/layouts/hart/scripts/speedmatch"
hartlib.root.use("jmri/layouts/hart/scripts/speedmatch/dashboard", "jmri/layouts/hart/scripts/speedmatch")
import analyze  # noqa: E402
import speed_table as st  # noqa: E402


def tmpdir() -> Path:
    return Path(tempfile.mkdtemp())


class SpeedByStep(unittest.TestCase):
    def test_rows_average_the_laps_of_each_loco_and_step(self) -> None:
        rows = st.speed_by_step(
            [st.Lap("B", 8, 100.0), st.Lap("A", 8, 50.0), st.Lap("A", 8, 40.0), st.Lap("A", 4, 200.0)], 1000.0
        )
        self.assertEqual([(r.loco, r.step) for r in rows], [("A", 4), ("A", 8), ("B", 8)])
        a8 = rows[1]
        self.assertEqual((a8.laps, a8.mean_lap_s, a8.mean_mm_s, a8.stdev_mm_s), (2, 45.0, 22.5, 3.5))
        self.assertEqual(a8.mph_ho, round(22.5 * 87 / 1000 * 2.23694, 1))
        self.assertIsNone(rows[0].stdev_mm_s)
        out = tmpdir() / "t.csv"
        st.write_table(rows, out)
        self.assertEqual(out.read_text().splitlines()[1], "A,4,1,200.0,5.0,,1.0")

    def test_a_route_without_trusted_lengths_is_refused(self) -> None:
        order = analyze.route_order("loop1")
        lengths: dict[str, float | None] = dict.fromkeys(order, 100.0)
        self.assertAlmostEqual(st.route_mm("loop1", lengths), 100.0 * len(order))
        lengths[order[2]] = None
        with self.assertRaisesRegex(st.SpeedTableError, order[2]):
            st.route_mm("loop1", lengths)


def lap_log(step_events: list[tuple[float, str]]) -> list[str]:
    lines = ["1.0 RUN loco=L direction=forward", "1.5 CFG route=loop1", "2.0 STEP 32"]
    for t, s in step_events:  # each sensor clears again, so its next lighting is a new ACTIVE
        lines += ["%.1f SENS %s ACTIVE" % (t, s), "%.1f SENS %s INACTIVE" % (t + 0.1, s)]
    return lines


class RunLaps(unittest.TestCase):
    """A lap in a runner log: the first sensor lit again after the mid sensor, inside one step."""

    def test_laps_need_the_mid_sensor_between_two_passes(self) -> None:
        ref, mid = analyze.route_order("loop1")[0], analyze.route_mid("loop1")
        other = analyze.route_order("loop1")[3]
        log = lap_log(
            [
                (10.0, ref),
                (20.0, other),
                (20.5, ref),  # a retrigger before mid: no lap
                (40.0, mid),
                (110.0, ref),
                (150.0, mid),
                (205.0, ref),
            ]
        )
        laps = st.run_laps(analyze.parse_log(log))
        self.assertEqual(laps, [st.Lap("L", 32, 100.0), st.Lap("L", 32, 95.0)])

    def test_a_step_change_starts_the_timing_again(self) -> None:
        ref, mid = analyze.route_order("loop1")[0], analyze.route_mid("loop1")
        log = lap_log([(10.0, ref), (50.0, mid)]) + ["60.0 STEP 48", "70.0 SENS %s ACTIVE" % ref]
        self.assertEqual(st.run_laps(analyze.parse_log(log + ["80.0 SENS %s ACTIVE" % mid])), [])
        self.assertEqual(st.run_laps(analyze.parse_log(log)), [])


class OneRoute(unittest.TestCase):
    def test_a_run_on_another_route_is_refused(self) -> None:
        log = [ln.replace("route=loop1", "route=loop2") for ln in lap_log([])]
        with self.assertRaisesRegex(st.SpeedTableError, "is on route loop2, not loop1; give --route loop2"):
            st.run_laps(analyze.parse_log(log), "loop1")


class PiBundle(unittest.TestCase):
    def bundle_import(self, *names: str) -> subprocess.CompletedProcess[str]:
        d = tmpdir()
        for name in names:
            shutil.copy(SM / name, d / name)
        return subprocess.run(
            [sys.executable, "-c", "import analyze; print(sorted(analyze.ROUTES))"],
            cwd=d,
            capture_output=True,
            text=True,
            check=False,
        )

    BUNDLE = ("analyze.py", "analyze_log.py", "analyze_records.py", "analyze_report.py", "liverule.py")

    def test_the_bundle_files_import_alone(self) -> None:
        done = self.bundle_import(*self.BUNDLE, "routes.json")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "['loop1', 'loop2']"), done.stderr)

    def test_the_bundle_is_what_stage_sh_ships(self) -> None:
        stage = (ROOT / "tools/hosts/deploy/stage.sh").read_text(encoding="utf-8")
        shipped = set(re.findall(r'"\$sm/([\w.]+)"', stage))
        self.assertLessEqual({*self.BUNDLE, "routes.json"}, shipped)


if __name__ == "__main__":
    unittest.main()
