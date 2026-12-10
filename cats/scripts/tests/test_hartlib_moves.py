"""Scripts moved onto hartlib read tables.xml the same way they did with ElementTree."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
TABLES = ROOT / "jmri/layouts/hart/output/tables.xml"
root.use("cats/scripts")

import cats_turnout_io as tio  # noqa: E402
import digicon_lib as le  # noqa: E402
from hartlib.layout import occupancy_bindings, track_names  # noqa: E402


class LookupsMatchOldLoops(unittest.TestCase):
    """The old ElementTree loops, copied from before the move, against the hartlib versions."""

    def test_each_plant_binds_its_switch(self):
        """Layout Editor turnout -> (M2T address, public name) that build_cats_panel.py writes on the desk.

        Frozen from load_turnouts() on origin/main (a31cd561), before the bindings came from switches.csv.
        """
        with contextlib.redirect_stderr(io.StringIO()) as err:
            got = tio.load_turnouts()
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(
            got,
            {
                "TO1": ("411", "Switch 13"),
                "TO10": ("1310", "Switch 9"),
                "TO11": ("1309", "Switch 11"),
                "TO111": ("1212", "Switch 23"),
                "TO113": ("108", "Switch 35"),
                "TO117": ("1308", "Switch 7"),
                "TOL15": ("309", "Switch 17"),
                "TOL17": ("310", "Switch 19"),
                "TOL19": ("311", "Switch 21"),
                "TOL23": ("1213", "Switch 33"),
                "TOL29": ("110", "Switch 39"),
                "TOL3": ("408", "Switch 1"),
                "TOL38": ("409", "Switch 3"),
                "TOL42": ("410", "Switch 5"),
                "TOL6": ("1211", "Switch 31"),
                "TOR11": ("1208", "Switch 25"),
                "TOR14": ("308", "Switch 15"),
                "TOR36": ("109", "Switch 37"),
                "TOR7": ("1210", "Switch 29"),
                "TOR9": ("1209", "Switch 27"),
            },
        )

    def test_occupancy_matches_old_loop(self):
        root = ET.parse(TABLES).getroot()
        addr: dict[str, str] = {}
        for s in root.iter("sensor"):
            sn = s.get("systemName") or s.findtext("systemName") or ""
            un = (s.findtext("userName") or "").strip()
            if sn.startswith("M2S") and un:
                addr[un] = sn[3:]
        want: dict[str, tuple[str, str]] = {}
        for lb in root.iter("layoutblock"):
            un = (lb.findtext("userName") or "").strip()
            occ = (lb.get("occupancysensor") or "").strip()
            if un and occ and occ in addr:
                want[un] = (addr[occ], occ)
        rows = occupancy_bindings.rows()  # the blocks the desks bind, from the device master
        names = track_names.names_by_id([row["block_id"] for row in rows])  # each named by its block id
        for row in rows:
            name = names[row["block_id"]]
            sens = row["occupancy_sensor_user_name"]
            if name not in want and sens in addr:
                want[name] = (addr[sens], sens)
        self.assertTrue(want)
        self.assertEqual(le.load_occupancy(), want)


if __name__ == "__main__":
    unittest.main()
