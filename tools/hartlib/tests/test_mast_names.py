"""hartlib.level_masts' mast-name rules (name_breaks, name_report): each lever-plan rule catches its break, a good
name passes, the real masts all pass, the report writer and its --check work; hartlib.devices check fails on a
break. No test reads the committed report."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from hartlib import devices, level_masts as M  # noqa: E402


def mast(name: str, role: str = "home", switch: str = "", dir: str = "west", ident: str = "") -> dict[str, str]:
    return {"user_name": name, "role": role, "switch": switch, "dir": dir, "id": ident}


def rules(rows: list[dict[str, str]], retired: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    return [(b.mast, b.rule) for b in M.name_breaks(rows, retired)]


class Rules(unittest.TestCase):
    def test_good_names_pass(self) -> None:
        rows = [mast("Mast 2L", switch="1"), mast("Mast 2R", switch="1", dir="east"),
                mast("Mast 8LA", switch="7"), mast("Mast 8LB", switch="7"),
                dict(mast("Bumper EH-2", role="hidden", ident="mast:block:9B-end:west"), facing="Track EH-2"),
                dict(mast("Bumper EH-3", role="hidden", ident="mast:block:9C-end:west"), facing="Track EH-3"),
                mast("Mast 67", role="intermediate"), mast("Mast A83", role="intermediate"),
                mast("Mast 2035", role="intermediate")]
        self.assertEqual(rules(rows), [])

    def test_each_break(self) -> None:
        self.assertEqual(rules([mast("Mast 2X", switch="1")]), [("Mast 2X", "name")])
        self.assertEqual(rules([mast("Mast 3L", switch="2")]), [("Mast 3L", "even")])
        self.assertEqual(rules([mast("Mast 4L", switch="1")]), [("Mast 4L", "switch")])
        self.assertEqual(rules([mast("Mast 2R", switch="1", dir="west")]), [("Mast 2R", "direction")])
        self.assertEqual(rules([mast("Mast 4L", role="hidden", ident="mast:block:5B-end:west")]),
                         [("Mast 4L", "name")])      # a hidden mast is Bumper <track> (ruling 47)
        self.assertEqual(rules([mast("Mast 3-1", role="intermediate")]), [("Mast 3-1", "name")])

    def test_missing_switch_or_direction_is_a_break(self) -> None:
        self.assertEqual(rules([mast("Mast 2L", switch="", ident="mast:9B-end:west")]), [("Mast 2L", "switch")])
        self.assertEqual(rules([mast("Mast 2L", switch="1", dir="")]), [("Mast 2L", "direction")])

    def test_route_letters(self) -> None:
        self.assertEqual(rules([mast("Mast 2LA", switch="1")]), [("Mast 2LA", "route letter")])
        self.assertEqual(rules([mast("Mast 2L", switch="1"), mast("Mast 2LB", switch="1")]),
                         [("Mast 2L", "route letter"), ("Mast 2LB", "route letter")])
        self.assertEqual(rules([mast("Mast 2LA", switch="1"), mast("Mast 2LC", switch="1")]),
                         [("Mast 2LA", "route letter"), ("Mast 2LC", "route letter")])
        three = [mast(f"Mast 120R{x}", switch="119", dir="east") for x in "ABC"]
        self.assertEqual(rules(three), [])
        # L and R are separate levers
        self.assertEqual(rules([mast("Mast 2L", switch="1"), mast("Mast 2R", switch="1", dir="east")]), [])

    def test_retired_shape_and_even_only(self) -> None:
        self.assertEqual(rules([], ("Mast 38RA", "Mast 14R")), [])
        self.assertEqual(rules([], ("Mast 13R", "Mast X")), [("Mast 13R", "even"), ("Mast X", "name")])

    def test_report_table(self) -> None:
        text = M.report_text(3, 1, [M.NameBreak("Mast 3L", "even", "an even signal lever number")])
        self.assertIn("3 masts and 1 retired masts checked: 1 breaks (even 1).", text)
        self.assertIn("| Mast 3L | even | an even signal lever number |", text)
        self.assertIn("No mast breaks a rule: 3 masts and 1 retired masts checked.", M.report_text(3, 1, []))

    def test_report_names_crowded_levers_from_the_data(self) -> None:
        rows = [mast("Mast 120RA", dir="east"), mast("Mast 120RB", dir="east"), mast("Mast 120RC", dir="east"),
                mast("Mast 8LA"), mast("Mast 8LB"), mast("Mast 67", role="intermediate")]
        crowded = M.crowded_levers(rows)
        self.assertEqual(crowded, ["120R (Mast 120RA, Mast 120RB, Mast 120RC)"])
        self.assertIn("Levers that list three or more masts: 120R (Mast 120RA, Mast 120RB, Mast 120RC).",
                      M.report_text(6, 0, [], crowded))
        self.assertIn("No lever lists more than two masts.", M.report_text(2, 0, [], M.crowded_levers(rows[3:])))

    def test_crowded_lever_names_a_hidden_bumper_mast_apart(self) -> None:
        rows = [mast("Mast 120RA", dir="east"), mast("Mast 120RB", dir="east"),
                mast("Mast 120RC", dir="east", role="hidden")]
        crowded = M.crowded_levers(rows)
        self.assertEqual(crowded, ["120R (real: Mast 120RA, Mast 120RB; hidden bumper: Mast 120RC)"])
        self.assertIn("Levers that list three or more masts: 120R (real: Mast 120RA, Mast 120RB; hidden bumper: "
                      "Mast 120RC).", M.report_text(3, 0, [], crowded))
        self.assertIn("A hidden mast is a virtual bumper mast at a buffer stop", M.report_text(3, 0, [], crowded))

    def test_crowded_lever_of_hidden_masts_leaves_out_the_empty_real_part(self) -> None:
        rows = [mast(f"Mast 120R{c}", dir="east", role="hidden") for c in "ABC"]
        self.assertEqual(M.crowded_levers(rows), ["120R (hidden bumper: Mast 120RA, Mast 120RB, Mast 120RC)"])
        rows = [mast("Mast 120RA", dir="east")] + rows[1:]
        self.assertEqual(M.crowded_levers(rows), ["120R (real: Mast 120RA; hidden bumper: Mast 120RB, Mast 120RC)"])

    def test_a_retired_name_a_live_mast_uses_is_a_break(self) -> None:
        self.assertEqual(rules([mast("Mast 2L", switch="1")], ("Mast 2L",)), [("Mast 2L", "retired")])


class Errors(unittest.TestCase):
    def test_a_bad_data_file_is_a_message_not_a_traceback(self) -> None:
        from hartlib.hand_lists import HandListError
        with mock.patch.object(M, "name_report", side_effect=HandListError("retired_virtual_masts.csv line 2: bad")), \
                mock.patch("sys.stderr") as err:
            self.assertEqual(M.main(["--check"]), 2)
            self.assertEqual(devices.main(["check"]), 2)
        self.assertIn("line 2: bad", "".join(c.args[0] for c in err.write.call_args_list))


class RealData(unittest.TestCase):
    def test_every_mast_passes(self) -> None:
        _, found, (live, retired) = M.name_report()
        self.assertEqual(found, [])
        self.assertGreater(live, 0)
        self.assertGreater(retired, 0)

    def test_devices_check_fails_on_a_break(self) -> None:
        bad = M.NameBreak("Mast 3L", "even", "an even signal lever number")
        with mock.patch.object(M, "name_report", return_value=("", [bad], (1, 0))), mock.patch("sys.stderr"), \
                mock.patch("sys.stdout") as out:
            self.assertEqual(devices.mast_name_problems()[0],
                             ["Mast 3L: breaks the even rule, expects an even signal lever number"])
            self.assertEqual(devices.main(["check"]), 1)
            out.write.assert_not_called()

    def test_devices_check_reports_stale_first_without_the_mast_names(self) -> None:
        with mock.patch.object(devices, "stale", return_value=["master is stale"]), \
                mock.patch.object(devices, "mast_name_problems") as names, mock.patch("sys.stderr"), \
                mock.patch("sys.stdout"):
            self.assertEqual(devices.main(["check"]), 1)
        names.assert_not_called()


class Report(unittest.TestCase):
    """The writer and its --check on a report in a temporary folder (the committed one is not read by the tests)."""
    def test_write_then_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "MAST_NAMES.md"
            with mock.patch.object(M, "REPORT", report), \
                    mock.patch.object(M.paths, "REPO_ROOT", Path(tmp)), \
                    mock.patch.object(M, "name_report", return_value=("text\n", [], (1, 0))), \
                    mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                self.assertEqual(M.main(["--check"]), 1)
                self.assertEqual(M.main([]), 0)
                self.assertEqual(report.read_text(encoding="utf-8"), "text\n")
                self.assertEqual(M.main(["--check"]), 0)


if __name__ == "__main__":
    unittest.main()
