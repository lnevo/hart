"""turnout_feedback helpers: FB N/R state and M2T and Switch name parsing. Nothing reaches a broker or JMRI."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/mqtt")
import turnout_feedback as tf  # noqa: E402


def _row(name: str, user: str, *active: str) -> dict[str, object]:
    sensors = [{"data": {"userName": f"{user} {s}", "state": 4}} for s in active]
    return {"data": {"name": name, "userName": user, "sensor": sensors}}


class FeedbackHelpers(unittest.TestCase):
    def test_fb_state(self) -> None:
        self.assertEqual(tf.fb_state(_row("M2T1", "Switch 1", "FB N")["data"]), "CLOSED")
        self.assertEqual(tf.fb_state(_row("M2T1", "Switch 1", "FB R")["data"]), "THROWN")
        self.assertIsNone(tf.fb_state(_row("M2T1", "Switch 1", "FB N", "FB R")["data"]))
        self.assertIsNone(tf.fb_state({"sensor": [None, {"data": None, "state": 2}]}))

    def test_names(self) -> None:
        self.assertEqual(tf.m2t_address("M2T117"), 117)
        self.assertIsNone(tf.m2t_address("M2Tx"))
        self.assertIsNone(tf.m2t_address("IT5"))
        self.assertEqual(tf.switch_number("Switch 37"), 37)
        self.assertIsNone(tf.switch_number("Engine house"))


if __name__ == "__main__":
    unittest.main()
