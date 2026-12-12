import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import railroad_facts as rf  # noqa: E402
import hartlib.layout.switch_rows as switch_rows  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402
from hartlib.layout.levels import MAIN_UPPER  # noqa: E402

SWITCHES = paths.LAYOUT_DATA / "switches.csv"


class SwitchRows(unittest.TestCase):
    def test_railroad_facts_gives_the_same_names(self) -> None:
        names = (
            "HANDS",
            "LEG_IDS",
            "SWITCH_COLUMNS",
            "LocalSwitch",
            "SwitchRow",
            "local_switches",
            "read_local_switches",
            "read_switch_rows",
            "switch_groups",
            "switch_names",
        )
        for name in names:
            self.assertIs(getattr(rf, name), getattr(switch_rows, name), name)

    def test_read_switch_rows_is_read(self) -> None:
        self.assertEqual(switch_rows.read_switch_rows(SWITCHES), switch_rows.read(SWITCHES))

    def test_a_name_column_stops_the_read(self) -> None:
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "switches.csv"
        path.write_text(",".join(switch_rows.SWITCH_COLUMNS) + ",os_block\n")
        with self.assertRaisesRegex(FactsError, "switches.csv: os_block are no columns"):
            switch_rows.read_switch_rows(path)

    def test_the_local_switches_are_main_and_upper_first_rows_with_an_area(self) -> None:
        rows = switch_rows.read_switch_rows(SWITCHES)
        local = switch_rows.local_switches(rows)
        self.assertTrue(local)
        firsts = {str(n): rs[0] for n, rs in switch_rows.switch_groups(rows, MAIN_UPPER).items()}
        for sw in local:
            first = firsts[sw.switch]
            self.assertEqual((sw.line, sw.level, sw.area), (first.line, first.level, first.area))
            self.assertTrue(sw.area)
        self.assertEqual(len(local), sum(bool(r.area) for r in firsts.values()))
        self.assertEqual(switch_rows.read_local_switches(SWITCHES), local)


if __name__ == "__main__":
    unittest.main()
