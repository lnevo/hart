"""device_map_slots.py: remote slot fit of main and upper, ruling 17 of wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import unittest
import unittest.mock
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import device_map_slots as dms  # noqa: E402

STD = dms.lcos_standard
LRS = dms.lrs


def head(hid: str, node: str, blocks: list[tuple[str, str]], level: int = 2) -> object:
    return STD.HeadStandard(
        f"Mast {hid}",
        "S",
        f"Mast {hid} S",
        level,
        node,
        None,
        (),
        (),
        (),
        tuple(STD.HeadBlock(n, "Stop" if c == "S" else "Approach", c == "O", i, c) for i, (n, c) in enumerate(blocks)),
    )


def row(layer: str, name: str, role: str = "", **cells: str) -> SimpleNamespace:
    return SimpleNamespace(layer=layer, role=role, user_name=name, cells=lambda: cells)


class Lines(unittest.TestCase):
    def test_over_eight_is_reported_with_its_moves(self):
        h = head("1", "C21", [(f"BS R{i}", "S") for i in range(9)])
        ns = LRS.node_slots([h], {f"BS R{i}": (22, i) for i in range(9)}, {})
        move = LRS.Move(("Mast 1",), "C21", "C22", (LRS.NodeCount("C21", 0, 0), LRS.NodeCount("C22", 0, 0)))
        ns = {"C21": replace(ns["C21"], moves=(move,))}
        got = dms.lines(ns, {})
        self.assertEqual(len(got), 1)
        self.assertIn("C21: 9 required remote blocks, over 8: BS R8 (S, for Mast 1 S)", got[0])
        self.assertIn("Mast 1 from C21 to C22", got[0])

    def test_a_next_drops_are_not_reported_without_a_move(self):
        h = head("1", "C21", [(f"BS R{i}", "S") for i in range(8)] + [("BS N", "A-next")])
        ns = LRS.node_slots([h], dict.fromkeys([*(f"BS R{i}" for i in range(8)), "BS N"], (22, 0)), {})
        self.assertEqual([w.name for w in ns["C21"].blocks.dropped], ["BS N"])
        self.assertEqual(dms.lines(ns, {}), [])

    def test_blocks_with_no_node_are_not_counted_and_say_why(self):
        h = head("1", "C21", [("BS Lost", "S"), ("BS Next", "A-next"), ("BS Far", "O"), ("BS Here", "S")])
        ns = LRS.node_slots([h], {"BS Here": (21, 0)}, {})
        got = dms.lines(ns, {"BS Lost": "detector none"})
        self.assertEqual(got[0].split(":")[0], "remote slots, main and upper (ruling 17)")
        self.assertIn("2 required blocks or turnouts have no node", got[0])
        self.assertEqual(
            got[1],
            "C21: not counted, no node in the devices master: BS Lost (S, detector none), BS Next (A-next, no row)",
        )

    def test_a_node_that_fits_says_nothing(self):
        h = head("1", "C21", [("BS A", "S"), ("BS B", "A-own")])
        self.assertEqual(dms.lines(LRS.node_slots([h], {"BS A": (22, 0), "BS B": (23, 0)}, {}), {}), [])


class WhyNoNode(unittest.TestCase):
    def test_detector_state_and_hand_thrown_turnouts(self):
        rows = [
            row("occupancy", "BS A", "occupancy", detector="not_wired"),
            row("occupancy", "BS B", "occupancy"),
            row("turnout", "Switch 207", "turnout", notes="hand-thrown: no leg on the main route"),
            row("turnout", "Switch 209", "turnout", notes="the main route"),
            row("turnout", "DCC Switch 209", "lcc_alias"),
            row("head", "Mast 1 S", "head"),
        ]
        self.assertEqual(
            dms.why_no_node(rows),
            {
                "BS A": "detector not_wired",
                "BS B": "detector unknown",
                "Switch 207": "hand-thrown",
                "Switch 209": "not wired",
            },
        )


class Report(unittest.TestCase):
    def test_repo_report_names_main_and_upper_nodes_only(self):
        lines = dms.report()
        nodes = {int(m.group(1)) for line in lines if (m := re.match(r"C(\d+): ", line))}
        self.assertTrue(nodes)
        self.assertTrue(all(n >= 14 for n in nodes), nodes)

    def test_check_device_master_warns_and_keeps_its_status(self):
        import check_device_master as cdm

        out = io.StringIO()
        with (
            unittest.mock.patch.object(cdm.device_map_slots, "report", return_value=["C52: over"]),
            unittest.mock.patch.object(cdm.lc, "plugin", side_effect=cdm.lc.BuildError("no plugin")),
            unittest.mock.patch.object(cdm, "check", return_value=[]),
            unittest.mock.patch.object(cdm.layer_files, "unnamed_preferences", return_value=[]),
            unittest.mock.patch.dict(os.environ, {"SCHEMATIC_REQUIRED": "0"}),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(cdm.main(["--check"]), 0)
        self.assertIn("WARNING: C52: over", out.getvalue())


if __name__ == "__main__":
    unittest.main()
