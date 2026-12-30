from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")

from plugin_needed import skip_or_fail  # noqa: E402


class SmlCurrentTest(unittest.TestCase):
    def setUp(self) -> None:
        import check_sml_current as cs

        self.cs = cs
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.stamp = self.tmp / "discovered_sml.stamp"

    def test_match(self) -> None:
        self.stamp.write_text("abc123\n")
        self.assertIsNone(self.cs.verdict(self.stamp, "abc123"))

    def test_mismatch_says_what_to_run(self) -> None:
        self.stamp.write_text("abc123\n")
        msg = self.cs.verdict(self.stamp, "def456")
        self.assertEqual(
            msg,
            "SML discovery is stale: make panels on the Mac discovers itself; elsewhere run "
            "jmri/layouts/hart/scripts/run_sml_discover.sh on the Mac (PanelPro), then make panels",
        )

    def test_missing_stamp_is_stale(self) -> None:
        self.assertIn("SML discovery is stale", self.cs.verdict(self.stamp, "abc"))

    def base(self) -> bytes:
        import build_layout_le as ble

        try:
            ble.plugin()
        except Exception as exc:  # noqa: BLE001
            skip_or_fail(exc)
        import build_tables as bt
        import publish_draft as pd

        with pd.cache_on():
            return bt.generate(with_logic=False)[0]

    def test_a_comment_or_a_sensor_name_change_keeps_the_digest(self) -> None:
        import build_tables as bt

        data = self.base()
        text = data.decode("utf-8")
        self.assertIn("<comment>Node: 1 Block: 1</comment>", text)
        same = text.replace("<comment>Node: 1 Block: 1</comment>", "<comment>edited note</comment>")
        self.assertEqual(bt.discovery_digest(data), bt.discovery_digest(same.encode("utf-8")))
        renamed = text.replace("<userName>BS K-1</userName>", "<userName>BS K-1x</userName>", 1)
        self.assertNotEqual(renamed, text)
        self.assertEqual(bt.discovery_digest(data), bt.discovery_digest(renamed.encode("utf-8")))

    def test_a_mast_or_a_track_change_trips_the_digest(self) -> None:
        import build_tables as bt

        text = self.base().decode("utf-8")
        mast = text.replace("<userName>Mast 4LA</userName>", "<userName>Mast 4RAx</userName>", 1)
        self.assertNotEqual(mast, text)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(mast.encode()))
        track = re.sub(r"(<tracksegment [^>]*?)ident=\"([^\"]+)\"", r'\1ident="\2x"', text, count=1)
        self.assertNotEqual(track, text)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(track.encode()))
        turnout = text.replace("<turnout ", '<turnout feedbackkind="1" ', 1)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(turnout.encode()))


if __name__ == "__main__":
    unittest.main()
