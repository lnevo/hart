"""build_wiring_json.py: network details are scrubbed from the public JSON and --check fails on bad data."""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "docs/wiring/scripts"))
import build_wiring_json as BW


def data(**changes) -> dict:
    node = {"id": "C1", "outputs": [], "inputs": []}
    base = {"source": {"file": "x_v1.xlsx"}, **{k: [node] for k in BW.REQUIRED}}
    return {**base, **changes}


class Scrub(unittest.TestCase):
    def test_a_network_detail_is_dropped(self):
        self.assertEqual(BW.clean("node at 10.1.2.3"), "")
        self.assertEqual(BW.clean("Switch 7 N"), "Switch 7 N")


class Check(unittest.TestCase):
    def check(self, inv: dict) -> int:
        with (
            mock.patch.object(BW, "build", return_value=BW.Built(inv)),
            mock.patch.object(sys, "argv", ["build_wiring_json.py", "--check"]),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return BW.main()

    def test_check_fails_on_a_duplicate_node_id_and_a_private_ip_in_a_key(self):
        self.assertEqual(self.check(data()), 0)
        twice = data(nodes=[{"id": "C1"}, {"id": "C1"}])
        self.assertEqual(self.check(twice), 1)
        leak = data(nodes=[{"id": "C1", "10.1.2.3": "x"}])
        self.assertEqual(self.check(leak), 1)


if __name__ == "__main__":
    unittest.main()
