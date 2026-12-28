import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import railroad_facts as rf  # noqa: E402
import hartlib.layout.station_facts as station_facts  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

HEAD = "level,station,switches,tracks,desk_code,notes\n"


class Stations(unittest.TestCase):
    def file(self, body: str) -> Path:
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "stations.csv"
        path.write_text(HEAD + body)
        return path

    def stops(self, body: str, message: str) -> None:
        with self.assertRaises(FactsError) as ctx:
            station_facts.read_desk_areas(self.file(body))
        self.assertIn(message, str(ctx.exception))

    def test_railroad_facts_gives_the_same_names(self) -> None:
        names = (
            "STATION_COLUMNS",
            "DeskArea",
            "Station",
            "desk_areas",
            "half_text",
            "nested_own_areas",
            "os_label",
            "read_desk_areas",
            "read_stations",
            "station_group_rows",
            "station_tracks",
        )
        for name in names:
            self.assertIs(getattr(rf, name), getattr(station_facts, name), name)

    def test_a_row_stops_at_its_first_fault_in_column_order(self) -> None:
        self.stops("1,A,x;x,none;,a b\n", "stations.csv line 2 (A): switches is a list of switch numbers, not 'x;x'")
        self.stops("1,A,1;1,none;,a b\n", "stations.csv line 2 (A): lists switch 1 twice")
        self.stops("1,A,1,none;,a b\n", "stations.csv line 2 (A): two desk codes in 'a b'")
        self.stops("1,A,1,none;,aa\n", "stations.csv line 2 (A): desk code 'aa' is not capital letters")
        self.stops("1,A,1,x,AA\n", "stations.csv line 2 (A): tracks is blank, none, or the block IDs")
        self.stops("1,A,1,block:1;,AA\n", "stations.csv line 2 (A): tracks 'block:1;' has an empty entry")
        self.stops("1,A,1,block:1;block:1,AA\n", "stations.csv line 2 (A): tracks lists a block twice")

    def test_a_desk_area_is_on_one_level(self) -> None:
        self.stops(
            "1,A,1,,AA,\n2,B,101,,AA,\n",
            "stations.csv line 3 (B): desk code AA is level 1's (A, line 2); a desk area is on one level",
        )

    def test_the_first_station_of_an_area_is_not_inside_another_of_it(self) -> None:
        self.stops(
            "1,A,1,,AA,\n1,B,1;3,,AA,\n",
            "stations.csv line 2 (A): the first station of desk area AA lies inside B (line 3) of the same area",
        )
        areas = station_facts.read_desk_areas(self.file("1,B,1;3,,AA,\n1,A,1,,AA,\n"))
        self.assertEqual([(a.name, a.switches, a.stations) for a in areas], [("B", ("3", "1"), ("B", "A"))])

    def test_staging_switches_are_each_in_one_desk_area(self) -> None:
        path = self.file("1,A,1,,AA,\n2,B,101,,BB,\n")
        self.assertEqual(len(station_facts.read_desk_areas(path, ["1"])), 2)
        with self.assertRaisesRegex(FactsError, r"line 2 \(A\): switch 1 is no staging switch"):
            station_facts.read_desk_areas(path, ["3"])
        with self.assertRaisesRegex(FactsError, r"stations.csv: staging switch\(es\) 3, 11 are in no desk area"):
            station_facts.read_desk_areas(path, ["11", "1", "3"])
        self.assertEqual(len(station_facts.read_desk_areas(path, ["101"], 2)), 2)
        with self.assertRaisesRegex(FactsError, r"line 3 \(B\): switch 101 is no main switch \(level 2 of"):
            station_facts.read_desk_areas(path, ["103"], 2)


if __name__ == "__main__":
    unittest.main()
