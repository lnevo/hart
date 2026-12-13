from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "www/scripts")
import capacity  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import ux_measure  # noqa: E402
import ux_remote  # noqa: E402

ARGS = ["--commit", "HEAD", "--pages", "/", "/about/"]
NAME = "ux2-0123456789ab-0123456789.json"


def mac(load1: float) -> capacity.Snapshot:
    return capacity.Snapshot(cores=8, load1=load1, load5=load1, claude=0, max_agents=8, heavy_slots=1, heavy_busy=0)


def box(state: str = "up", busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 8, "box")  # type: ignore[arg-type]


def printer(lines: Sequence[str], code: int) -> list[str]:
    # why: a stand-in for win_run.sh: prints these lines, exits with code
    script = "import sys\nfor line in sys.argv[2:]:\n    print(line)\nsys.exit(int(sys.argv[1]))\n"
    return [sys.executable, "-c", script, str(code), *lines]


class Route(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cache = self.tmp / "cache"
        self.remote: list[list[str]] = []
        self.local: list[list[str]] = []
        self.said: list[str] = []
        self.box_asked = 0
        self.box_lines: list[str] = ["measuring 2 pages", f"wrote /home/u/.cache/hart/ux-measure/{NAME}"]
        self.box_code = 0

    def result(self, data: dict[str, object]) -> str:
        src = self.tmp / NAME
        src.write_text(json.dumps(data), encoding="utf-8")
        return ux_remote.result_line(src)

    def route(
        self, load1: float, args: Sequence[str] = ARGS, local: bool = False, remote: capacity.Remote | None = None
    ) -> int:
        def probe_box() -> capacity.Remote:
            self.box_asked += 1
            return remote or box()

        def run(argv: list[str]) -> int:
            self.remote.append(argv)
            return ux_remote.fetch_run(self.said.append, self.cache)(printer(self.box_lines, self.box_code))

        def on_mac(a: Sequence[str]) -> int:
            self.local.append(list(a))
            return 0

        probes = capacity.HeavyProbes(lambda: mac(load1), probe_box, lambda: "")
        return ux_remote.route(args, local, self.said.append, probes, run=run, on_mac=on_mac, cache=self.cache)

    def test_mac_room_runs_it_on_the_mac(self) -> None:
        self.assertEqual(self.route(0.5), 0)
        self.assertEqual((self.local, self.remote), ([ARGS], []))

    def test_no_mac_room_and_a_free_windows_slot_runs_it_on_the_box_and_copies_the_result_back(self) -> None:
        self.box_lines.append(self.result({"commit": "abc", "areas": []}))
        self.assertEqual(self.route(7.5), 0)
        self.assertEqual(self.remote, [capacity.make_remote_argv(ux_remote.slot_command(ARGS))])
        self.assertEqual(self.remote[0][-1], "python3 factory/agent/ux_remote.py --here -- " + " ".join(ARGS))
        self.assertEqual(self.local, [])
        self.assertEqual(json.loads((self.cache / NAME).read_text(encoding="utf-8")), {"commit": "abc", "areas": []})
        self.assertEqual([p.name for p in self.cache.iterdir()], [NAME])

    def test_base_set_runs_on_the_mac_and_never_asks_the_box(self) -> None:
        for args in ([*ARGS, "--base", "http://127.0.0.1:8000"], [*ARGS, "--base=http://127.0.0.1:8000"]):
            self.local.clear()
            self.assertEqual(self.route(7.5, args), 0)
            self.assertEqual(self.local, [args])
        self.assertEqual((self.remote, self.box_asked), ([], 0))

    def test_local_runs_on_the_mac_and_never_asks_the_box(self) -> None:
        self.assertEqual(self.route(7.5, local=True), 0)
        self.assertEqual((self.local, self.remote, self.box_asked), ([ARGS], [], 0))

    def test_no_windows_slot_runs_it_on_the_mac(self) -> None:
        self.assertEqual(self.route(7.5, remote=box(busy=2)), 0)
        self.assertEqual((self.local, self.remote), ([ARGS], []))

    def test_a_remote_failure_reports_the_failure_and_copies_nothing(self) -> None:
        self.box_code = 1
        self.assertEqual(self.route(7.5), 1)
        self.assertFalse(self.cache.exists())
        self.assertIn("the Windows run failed (exit 1)", self.said[-1])

    def test_a_remote_exit_0_without_a_result_is_a_failure(self) -> None:
        self.assertEqual(self.route(7.5), 1)
        self.assertFalse(self.cache.exists())
        self.assertIn("sent no result", self.said[-1])

    def test_a_remote_not_cached_run_exits_with_its_own_code_and_copies_nothing(self) -> None:
        self.box_lines = ["measuring 2 pages", "not cached: a page was not measured", ux_remote.NOT_CACHED]
        self.assertEqual(self.route(7.5), 0)
        self.assertFalse(self.cache.exists())
        self.assertIn("cached no result", self.said[-1])

    def test_a_cut_or_corrupt_result_line_is_reported_with_exit_1(self) -> None:
        line = self.result({"commit": "abc", "areas": [1] * 200})
        name, _, packed = line[len(ux_remote.MARK) :].partition(" ")
        cut = f"{ux_remote.MARK}{name} {packed[: (len(packed) // 2) // 4 * 4]}"
        raw = bytearray(base64.b64decode(packed))
        raw[12:20] = b"\xff" * 8
        corrupt = f"{ux_remote.MARK}{name} {base64.b64encode(bytes(raw)).decode('ascii')}"
        for bad in (cut, corrupt):
            self.said.clear()
            self.box_lines = ["measuring 2 pages", bad]
            self.assertEqual(self.route(7.5), 1)
            self.assertIn("could not be written", self.said[-1])
        self.assertFalse((self.cache / NAME).exists())

    def test_a_copy_back_that_cannot_write_the_cache_is_an_error_with_exit_1(self) -> None:
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text("a file where the cache folder goes", encoding="utf-8")
        self.box_lines.append(self.result({"commit": "abc", "areas": []}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.route(7.5), 1)
        self.assertIn("the Windows result could not be written", self.said[-1])
        self.assertNotIn(f"wrote {self.cache}", out.getvalue())

    def test_a_box_result_is_what_the_rescore_reads_over_an_older_mac_run(self) -> None:
        # why: lane F2: the 2026-12-11 rescore scored the 9 December run because the new result never reached the Mac
        older: dict[str, object] = {
            "rubric": "ux-2",
            "areas": [{"key": "links", "score": 7.0}],
            "pages": {},
            "slices": {"1": []},
        }
        self.cache.mkdir(parents=True)
        mac_run = self.cache / "ux2-aaaaaaaaaaaa-aaaaaaaaaa.json"
        mac_run.write_text(json.dumps(older), encoding="utf-8")
        os.utime(mac_run, (1, 1))
        new = {**older, "areas": [{"key": "links", "score": 9.5}], "pages": {"/": {}}}
        self.box_lines.append(self.result(new))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.route(7.5), 0)
        wrote = [ln for ln in out.getvalue().splitlines() if ln.startswith("wrote ")]
        self.assertEqual(wrote, [f"wrote {self.cache / NAME}"], "only the Mac copy's path is a wrote line")
        self.assertIn("ux_remote: on the box, wrote /home/u/", out.getvalue())
        self.assertEqual(m2.ux(self.cache, "ux2", "ux-2"), {"ux_links": 9.5, "ux_pages": 1})
        path = ux_remote.wrote_path(out.getvalue().splitlines())
        assert path is not None
        self.assertEqual(v2.ux_file(path, "ux-2"), {"ux_links": 9.5, "ux_pages": 1})

    def test_a_box_that_cannot_take_it_falls_back_to_the_mac(self) -> None:
        self.box_code = capacity.EXIT_BOX_DOWN
        self.assertEqual(self.route(7.5), 0)
        self.assertEqual((len(self.remote), self.local), (1, [ARGS]))


class Result(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_the_last_line_names_the_written_file(self) -> None:
        self.assertEqual(ux_remote.wrote_path(["x", f"wrote /c/{NAME}", ""]), Path(f"/c/{NAME}"))
        self.assertIsNone(ux_remote.wrote_path([f"wrote /c/{NAME}", "not cached: a page was not measured"]))

    def test_each_rubric_prefix_is_a_cache_name(self) -> None:
        for prefix in ux_measure.PREFIX.values():
            self.assertRegex(f"{prefix}-0123456789ab-0123456789.json", ux_remote.NAME)

    def test_a_dark_result_name_is_copied_back_from_the_box_and_is_no_card_file(self) -> None:
        for name in (
            "uxdark-0123456789ab-0123456789.json",
            "ux3-0123456789ab-0123456789.json",
            "ux4-0123456789ab-0123456789.json",
            "ux5-0123456789ab-0123456789.json",
            "ux-0123456789ab-0123456789.json",
        ):
            self.assertTrue(ux_remote.NAME.fullmatch(name), name)
        (self.tmp / "uxdark-0123456789ab-0123456789.json").write_text("{}", encoding="utf-8")
        self.assertEqual({}, m2.ux(self.tmp, "ux4", "ux-4"))

    def test_a_result_line_round_trips_byte_for_byte(self) -> None:
        src = self.tmp / NAME
        src.write_text('{"a": 1}\n', encoding="utf-8")
        out = ux_remote.save_result(ux_remote.result_line(src), self.tmp / "cache")
        self.assertEqual((out.name, out.read_bytes()), (NAME, src.read_bytes()))

    def test_a_name_that_is_not_a_cache_name_or_a_body_that_is_not_json_is_refused(self) -> None:
        src = self.tmp / NAME
        src.write_text("{}", encoding="utf-8")
        good = ux_remote.result_line(src)
        for bad in (good.replace(NAME, "../x.json"), good.replace(NAME, "ux2-x.json")):
            with self.assertRaises(ValueError):
                ux_remote.save_result(bad, self.tmp / "cache")
        src.write_text("not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            ux_remote.save_result(ux_remote.result_line(src), self.tmp / "cache")
        self.assertFalse((self.tmp / "cache").exists())


class Here(unittest.TestCase):
    def run_here(self, last: str) -> list[str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake = Path(tmp.name) / "fake.py"
        fake.write_text(f"print('measuring 2 pages')\nprint({last!r})\n", encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(ux_remote, "MEASURE", str(fake)), contextlib.redirect_stdout(out):
            self.assertEqual(ux_remote.run_here([]), 0)
        return out.getvalue().splitlines()

    def test_a_not_cached_run_on_the_box_prints_the_not_cached_marker(self) -> None:
        self.assertEqual(self.run_here("not cached: a link not reached")[-1], ux_remote.NOT_CACHED)

    def test_any_other_last_line_prints_no_marker(self) -> None:
        self.assertEqual(self.run_here("done")[-1], "done")


if __name__ == "__main__":
    unittest.main()
