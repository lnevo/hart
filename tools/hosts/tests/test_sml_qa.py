"""hartlib.control.sml_qa: the native SML QA's steps file, read in run order, and the lower level devices it drives,
by device ID from the device master; each bad shape stops with a QAError naming the file and line or the device."""

from __future__ import annotations

import sys
from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.control import sml_qa  # noqa: E402
from hartlib.layout.device_rows import MasterRow  # noqa: E402
from hartlib.control.sml_qa import QAError  # noqa: E402

HEADER = ",".join(sml_qa.COLUMNS) + "\n"
GOOD = HEADER + (
    "qa01_second,1,about,,,,,Second.\n"
    "qa01_second,2,after,det:os:1,INACTIVE,,,\n"
    "qa01_second,3,expect,,,mast:1:A:west,stop,\n"
    "qa00_first,2,before,det:os:1,ACTIVE,,,\n"
    "qa00_first,1,about,,,,,First.\n"
    "qa00_first,3,before,switch:1,THROWN,,,\n"
    "qa00_first,4,expect,,,mast:1:A:west,Diverging Clear,a note\n"
    "qa00_first,5,expect,,,mast:1:A:east,nonstop,\n"
)


def rows(fb: tuple[str, ...] = ("N", "R")) -> list[MasterRow]:
    out = [
        MasterRow(1, "turnout", "Switch 1", "turnout", system_name="M2T408", id="switch:1"),
        MasterRow(1, "turnout", "Switch 7", "turnout", system_name="M2T1308", id="switch:7"),
        MasterRow(1, "turnout", "DCC Switch 1", "lcc_alias", id="dcc:1"),
        MasterRow(1, "occupancy", "BS Switch 1", "os", system_name="M2S401", id="det:os:1"),
        MasterRow(1, "occupancy", "BS Spare", "spare", system_name="MTS1", id="det:spare"),
        MasterRow(2, "turnout", "Switch 101", "turnout", system_name="IT:HART:101", id="switch:101"),
        MasterRow(1, "mast", "Mast 2L", "home", id="mast:1:A:west"),
        MasterRow(1, "mast", "Mast 2R", "home", id="mast:1:A:east"),
        MasterRow(1, "head", "Head 2L", "head", id="mast:1:A:west:single"),
        MasterRow(2, "mast", "Mast 102L", "home", id="mast:101:A:west"),
    ]
    out += [
        MasterRow(1, "fb", f"FB Switch 1 {end}", "fb", system_name=f"M2S47{i}", id=f"fb:1:{end}")
        for i, end in enumerate(("N", "R"))
        if end in fb
    ]
    return out


class Read(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "native_sml_qa.csv"

    def tearDown(self) -> None:
        self.dir.cleanup()

    def read(self, text: str, masters: list[MasterRow] | None = None) -> tuple[sml_qa.Step, ...]:
        self.path.write_text(text, encoding="utf-8")
        return sml_qa.read(self.path, rows() if masters is None else masters)

    def fails(self, text: str, pattern: str) -> None:
        self.path.write_text(text, encoding="utf-8")
        with self.assertRaisesRegex(QAError, pattern):
            sml_qa.read(self.path, rows())

    def test_steps_in_tag_order_and_rows_in_n_order(self) -> None:
        first, second = self.read(GOOD)
        self.assertEqual(
            first,
            sml_qa.Step(
                "qa00_first",
                "First.",
                (("Mast 2L", "Diverging Clear"), ("Mast 2R", "nonstop")),
                (sml_qa.Change("det:os:1", "ACTIVE", 5), sml_qa.Change("switch:1", "THROWN", 7)),
                (),
            ),
        )
        self.assertEqual(second.tag, "qa01_second")
        self.assertEqual(second.after, (sml_qa.Change("det:os:1", "INACTIVE", 3),))

    def test_a_mast_takes_the_name_the_master_holds(self) -> None:
        renamed = [replace(r, user_name="Mast West") if r.id == "mast:1:A:west" else r for r in rows()]
        first, _ = self.read(GOOD, renamed)
        self.assertEqual(first.expect, (("Mast West", "Diverging Clear"), ("Mast 2R", "nonstop")))

    def test_the_module_docstring_keeps_its_width(self) -> None:
        long = [line for line in (sml_qa.__doc__ or "").splitlines() if len(line) > 120]
        self.assertEqual(long, [])

    def test_a_mast_id_with_no_staging_mast_row(self) -> None:
        about = "qa00_x,1,about,,,,,d\n"
        for ident in ("mast:9:A:west", "mast:101:A:west", "mast:1:A:west:single", "Mast 2L"):
            with self.subTest(ident=ident):
                self.fails(
                    HEADER + about + f"qa00_x,2,expect,,,{ident},stop,\n",
                    f":3: {ident} is no lower level mast ID of the device master",
                )

    def test_no_expect_row_reads_no_master(self) -> None:
        self.assertEqual(self.read(HEADER + "qa00_x,1,about,,,,,d\n", []), (sml_qa.Step("qa00_x", "d", (), (), ()),))

    def test_the_repo_file_reads(self) -> None:
        steps = sml_qa.read()
        self.assertEqual(steps[0].tag, "qa00_rest")
        self.assertEqual([s.tag for s in steps], sorted(s.tag for s in steps))
        self.assertIn(("Mast 6LB", "stop"), [e for s in steps for e in s.expect])

    def test_missing_file(self) -> None:
        with self.assertRaisesRegex(QAError, "cannot read it"):
            sml_qa.read(self.path)

    def test_missing_column(self) -> None:
        self.fails("tag,n,part,device,mast,want,text\n", "no column state")

    def test_bad_cells(self) -> None:
        cases = [
            ("qa0_x,1,about,,,,,d\n", "tag 'qa0_x' is not qaNN_words"),
            ("qa00_x,0,about,,,,,d\n", "n '0' is not a whole number from 1"),
            ("qa00_x,1,story,,,,,d\n", "part 'story' is not one of"),
            ("qa00_x,1,before,switch:1,,,,\n", "a before row needs state"),
            ("qa00_x,1,expect,,,mast:1:A:west,,\n", "an? expect row needs want"),
            ("qa00_x,1,about,switch:1,,,,d\n", "an? about row has no device"),
            ("qa00_x,1,before,switch:1,OPEN,,,\n", "state 'OPEN' is not one of"),
        ]
        for body, pattern in cases:
            with self.subTest(body=body):
                self.fails(HEADER + body, pattern)

    def test_shape_of_the_steps(self) -> None:
        about = "qa00_x,1,about,,,,,d\n"
        self.fails(HEADER + about + "qa00_x,1,expect,,,mast:1:A:west,stop,\n", r"qa00_x n 1 is given twice")
        self.fails(HEADER + about + "qa00_y,1,about,,,,,d\n", "qa00_y has the number of qa00_x")
        self.fails(HEADER + "qa00_x,1,expect,,,mast:1:A:west,stop,\n", "qa00_x has 0 about rows, not one")
        self.fails(HEADER + about + "qa00_x,2,about,,,,,e\n", "qa00_x has 2 about rows, not one")
        self.fails(
            HEADER + about + "qa00_x,2,expect,,,mast:1:A:west,stop,\nqa00_x,3,expect,,,mast:1:A:west,nonstop,\n",
            r":4: qa00_x expects Mast 2L \(mast:1:A:west\) twice",
        )


class Drives(unittest.TestCase):
    def steps(self, *changes: tuple[str, str]) -> tuple[sml_qa.Step, ...]:
        return (
            sml_qa.Step("qa00_x", "d", (), tuple(sml_qa.Change(d, s, n) for n, (d, s) in enumerate(changes, 2)), ()),
        )

    def test_turnouts_take_their_feedback_and_occupancy_its_address(self) -> None:
        got = sml_qa.drives(
            self.steps(("switch:1", "THROWN"), ("det:os:1", "ACTIVE"), ("switch:7", "CLOSED"), ("switch:1", "CLOSED")),
            rows(),
        )
        self.assertEqual(list(got), ["switch:1", "det:os:1", "switch:7"])
        self.assertEqual(got["switch:1"], sml_qa.Drive("switch:1", "Switch 1", "turnout", "408", ("470", "471")))
        self.assertEqual(got["switch:7"].feedback, None)  # no fb rows: driven without feedback
        self.assertEqual(got["det:os:1"], sml_qa.Drive("det:os:1", "BS Switch 1", "occupancy", "401", None))

    def test_unknown_or_other_level_id(self) -> None:
        for ident in ("switch:99", "switch:101"):
            with self.subTest(ident=ident), self.assertRaisesRegex(QAError, f"{ident} is no lower level device ID"):
                sml_qa.drives(self.steps((ident, "CLOSED")), rows())

    def test_a_state_its_row_does_not_take(self) -> None:
        with self.assertRaisesRegex(QAError, r"ACTIVE drives a occupancy row; Switch 1 \(switch:1\) is a turnout"):
            sml_qa.drives(self.steps(("switch:1", "ACTIVE")), rows())
        with self.assertRaisesRegex(QAError, "role lcc_alias"):
            sml_qa.drives(self.steps(("dcc:1", "CLOSED")), rows())

    def test_a_system_name_that_is_not_lcos_mqtt(self) -> None:
        with self.assertRaisesRegex(QAError, r"BS Spare \(det:spare\): system name 'MTS1' is not M2S<number>"):
            sml_qa.drives(self.steps(("det:spare", "ACTIVE")), rows())

    def test_one_feedback_row_of_two(self) -> None:
        with self.assertRaisesRegex(QAError, "has fb:1:N but not the other feedback sensor"):
            sml_qa.drives(self.steps(("switch:1", "CLOSED")), rows(fb=("N",)))


if __name__ == "__main__":
    unittest.main()
