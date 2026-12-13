"""check_train_symbols: crew jobs, Operations Pro trains and the CATS train list name trains of the master. Fixtures
only: unit-guards may not read ops/ or www/ (factory/ci/unit_decls.py BY_KIND); the train-symbols step checks the repo."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("ops/hart-ops/bin")

import check_train_symbols as C  # noqa: E402

TRAINS = [
    {
        "train_symbol": "D749",
        "train_name": "D749",
        "engine": "1993",
        "font": "East",
        "on_desks": "yes",
        "opspro_name": "",
    },
    {
        "train_symbol": "D749R",
        "train_name": "D749 Return",
        "engine": "1993",
        "font": "West",
        "on_desks": "yes",
        "opspro_name": "D749 Return",
    },
]
STAGING = {"train_symbol": "STG-X", "train_name": "", "engine": "", "font": "", "on_desks": "no", "opspro_name": ""}
# A made-up open question, so the NOT_TRAINS rules are tested while the real list is empty.
OPEN = {"STG-OPEN": "a fixture open question"}


def header(*records: str) -> ET.Element:
    return ET.fromstring("<DOC><TRAINSTORE><TRAINDATA>" + "".join(records) + "</TRAINDATA></TRAINSTORE></DOC>")


def rec(symbol: str, name: str, engine: str, font: str) -> str:
    return f'<DATARECORD TRAIN_NAME="{name}" TRAIN_SYMBOL="{symbol}" ENGINE="{engine}" FONT="{font}" CARS="0" />'


@mock.patch.dict(C.NOT_TRAINS, OPEN)
class CheckTrainSymbols(unittest.TestCase):
    def test_a_crew_job_code_must_be_a_symbol_and_other_jobs_are_left_out(self) -> None:
        crew = {
            "jobs": [
                {"id": "d749", "code": "D749", "kind": "crew"},
                {"id": "x", "code": "X9", "kind": "crew"},
                {"id": "yardmaster", "code": "YM-01", "kind": "yardmaster"},
            ]
        }
        problems = C.crew_problems(TRAINS, crew)
        self.assertEqual(len(problems), 1)
        self.assertIn("'X9'", problems[0])

    def test_roster_names_are_symbols_mapped_names_or_open_questions(self) -> None:
        self.assertEqual(C.roster_problems(TRAINS, ["D749", "D749 Return", *C.NOT_TRAINS]), [])
        problems = C.roster_problems(TRAINS, ["D749", "D749 Return", "D749R2", *C.NOT_TRAINS])
        self.assertEqual(len(problems), 1)
        self.assertIn("'D749R2'", problems[0])

    def test_a_stale_mapping_or_open_question_fails(self) -> None:
        problems = C.roster_problems(TRAINS, ["D749"])
        self.assertTrue(any("opspro_name 'D749 Return' is no train" in p for p in problems))
        self.assertEqual(sum("NOT_TRAINS" in p for p in problems), len(C.NOT_TRAINS))

    def test_an_open_question_the_master_now_holds_fails(self) -> None:
        name = next(iter(C.NOT_TRAINS))
        trains = [*TRAINS, {"train_symbol": name, "train_name": name, "engine": "1", "font": "East", "opspro_name": ""}]
        problems = C.roster_problems(trains, ["D749", "D749 Return", *C.NOT_TRAINS])
        self.assertEqual(
            problems,
            [
                f"check_train_symbols.NOT_TRAINS: {name!r} is in "
                f"{C.MASTER.relative_to(ROOT)} now; drop it from NOT_TRAINS"
            ],
        )

    def test_a_train_off_the_desks_is_still_an_operations_pro_train(self) -> None:
        self.assertEqual(C.roster_problems([*TRAINS, STAGING], ["D749", "D749 Return", "STG-X", *C.NOT_TRAINS]), [])

    def test_two_trains_may_not_share_an_opspro_name(self) -> None:
        trains = [*TRAINS, {**TRAINS[1], "train_symbol": "D749X"}]
        problems = C.roster_problems(trains, ["D749", "D749 Return", *C.NOT_TRAINS])
        self.assertEqual(
            problems, [f"{C.MASTER.relative_to(ROOT)}: D749R and D749X share the opspro_name 'D749 Return'"]
        )

    def test_the_desk_train_list_matches_the_master_in_order(self) -> None:
        same = header(rec("D749", "D749", "1993", "East"), rec("D749R", "D749 Return", "1993", "West"))
        self.assertEqual(C.header_problems(TRAINS, same), [])
        swapped = header(rec("D749R", "D749 Return", "1993", "West"), rec("D749", "D749", "1993", "East"))
        self.assertTrue(C.header_problems(TRAINS, swapped))
        engine = header(rec("D749", "D749", "2121", "East"), rec("D749R", "D749 Return", "1993", "West"))
        self.assertIn("2121", C.header_problems(TRAINS, engine)[-1])
        self.assertEqual(C.header_problems([*TRAINS, STAGING], same), [])
        self.assertTrue(
            C.header_problems(
                [*TRAINS, STAGING],
                header(
                    rec("D749", "D749", "1993", "East"),
                    rec("D749R", "D749 Return", "1993", "West"),
                    rec("STG-X", "", "", ""),
                ),
            )
        )
        self.assertEqual(
            C.header_problems(TRAINS, ET.fromstring("<DOC/>")),
            [f"{C.HEADER.relative_to(ROOT)}: no TRAINSTORE/TRAINDATA"],
        )


class Main(unittest.TestCase):
    def test_a_master_row_out_of_shape_is_one_line_and_exit_1(self) -> None:
        """read_trains stops on a repeated symbol: main prints it as one FAIL line, no traceback (R7b review)."""
        bad = C.operations.OpsDataError("trains.csv:3: train D749 is listed twice")
        out = io.StringIO()
        with mock.patch.object(C.operations, "read_trains", side_effect=bad), contextlib.redirect_stdout(out):
            self.assertEqual(C.main(), 1)
        self.assertEqual(out.getvalue(), f"FAIL     check_train_symbols: {bad}\n")

    def test_a_master_without_the_opspro_name_column_stops(self) -> None:
        """read_master needs engine, font and opspro_name: a renamed column stops, not every name read as ""."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trains.csv"
            path.write_text(
                "train_symbol,train_name,road_name,card_number,engine,font,on_desks\nD749,D749,CSX,1,1993,East,yes\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(C.operations.OpsDataError, "opspro_name"):
                C.read_master(path)


if __name__ == "__main__":
    unittest.main()
