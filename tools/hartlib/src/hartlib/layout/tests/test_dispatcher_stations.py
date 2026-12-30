from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core.errors import FactsError  # noqa: E402
from hartlib.layout import dispatcher_stations  # noqa: E402


def block(name: str, stop: str) -> types.SimpleNamespace:
    return types.SimpleNamespace(user_name=name, level=1, layer="block", stop=stop)


class Names(unittest.TestCase):
    def test_parked_gives_the_twelve_stations_of_the_snapshot(self) -> None:
        tracks = "K-1,K-2,East Lead,EH-1,EH-2,EH-3,Scale,Barn,W-1,W-2,Helix Outer,Helix Inner".split(",")
        got = dispatcher_stations.names({"dispatcher"})
        self.assertEqual(sorted(got), sorted(f"Track {t}" for t in tracks))

    def test_live_gives_the_block_rows_marked_stop(self) -> None:
        rows = [block("Track A", "yes"), block("Track B", "")]
        with mock.patch.object(dispatcher_stations.devices, "load", return_value=rows):
            self.assertEqual(dispatcher_stations.names(set()), ("Track A",))

    def test_no_station_is_an_error(self) -> None:
        with (
            mock.patch.object(dispatcher_stations.devices, "load", return_value=[]),
            self.assertRaisesRegex(FactsError, "no Dispatcher station"),
        ):
            dispatcher_stations.names(set())


if __name__ == "__main__":
    unittest.main()
