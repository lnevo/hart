"""report_cards_v2.py record --ux-file and --card: wiki/projects/process-followups.md."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402


class UxFile(unittest.TestCase):
    def test_a_named_ux_file_is_read_even_when_a_newer_run_is_in_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            named = {"rubric": "ux-2", "areas": [{"key": "links", "score": 8.0}], "pages": {}, "slices": {"1": []}}
            (cache / "ux2-named.json").write_text(json.dumps(named))
            os.utime(cache / "ux2-named.json", (1, 1))
            (cache / "ux2-newer.json").write_text(json.dumps({**named, "areas": [{"key": "links", "score": 10.0}]}))
            args = argparse.Namespace(ux_file=str(cache / "ux2-named.json"))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual({"ux_links": 8.0, "ux_pages": 0}, v2.ux_measures(args, "ux-2"))

    def test_a_ux_file_with_no_full_run_of_the_rubric_behind_it_stops_the_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            full = {"rubric": "ux-2", "areas": [{"key": "links", "score": 9.0}], "pages": {}, "slices": {"1": []}}
            bad = {
                "missing": None,
                "not json": "{",
                "no areas": json.dumps({"rubric": "ux-2", "pages": {}}),
                "area without score": json.dumps({**full, "areas": [{"key": "links"}]}),
                "named pages": json.dumps({**full, "slices": {"0": ["/a/"]}}),
                "null slices": json.dumps({**full, "slices": None}),
                "no slices": json.dumps({k: v for k, v in full.items() if k != "slices"}),
                "other rubric": json.dumps({**full, "rubric": "ux-1"}),
            }
            for why, text in bad.items():
                with self.subTest(why):
                    path = cache / f"ux2-{why.replace(' ', '-')}.json"
                    if text is not None:
                        path.write_text(text)
                    with self.assertRaises(v2.UxFileError) as stop:
                        v2.ux_measures(argparse.Namespace(ux_file=str(path)), "ux-2")
                    self.assertIn(str(path), str(stop.exception))

    def test_record_with_a_ux_file_not_on_this_machine_exits_2_and_says_so(self) -> None:
        err = io.StringIO()
        with (
            mock.patch.object(v2, "tree_measures", return_value={}),
            mock.patch.object(m2, "machine", return_value={}),
            contextlib.redirect_stderr(err),
        ):
            code = v2.main(["record", "--label", "x", "--skip-window", "--ux-file", "/nowhere/ux2-a.json"])
        self.assertEqual(2, code)
        self.assertIn(
            "report_cards_v2: --ux-file /nowhere/ux2-a.json: no ux-measure result on this machine", err.getvalue()
        )

    def test_record_with_card_adds_points_to_that_card_only(self) -> None:
        rec = {
            "commit": "c",
            "window": None,
            "measures": {},
            "provenance": {},
            "cards": {"ux": {"value": 9.5}, "ax": {"value": 9.9}, "code": {"value": 9.9}},
        }
        seen: list[list[str]] = []

        def fake(got: object, cards: dict[str, object], prov: object, label: str) -> v2.Recorded:
            seen.append(sorted(cards))
            return v2.Recorded([], [])

        # why: R62's hold (cadence.held) reads this machine's daily.json and scores.json; test_report_cards_cadence tests it
        with (
            mock.patch.object(v2, "record_points", fake),
            mock.patch.object(v2.cadence, "held", return_value={}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            v2.record(rec, "x", None, ["ux"])
            v2.record(rec, "x", None)
        self.assertEqual([["ux"], ["ax", "code", "ux"]], seen)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            v2.main(["record", "--label", "x", "--card", "nope"])

    def test_ux_file_with_skip_machine_is_refused(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            v2.main(["record", "--label", "x", "--ux-file", "/nowhere/ux2-a.json", "--skip-machine"])
        self.assertEqual(2, stop.exception.code)


if __name__ == "__main__":
    unittest.main()
