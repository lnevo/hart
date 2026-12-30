"""The SML probe's parts that run without JMRI: which checks count as not satisfied, and the hook after a clear case."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
import probe  # noqa: E402
import run_twin  # noqa: E402
import scenarios  # noqa: E402
from run_twin import CLOSED, INACTIVE  # noqa: E402
from test_scenarios import DUMP, SENSORS, TURNOUTS, FakeJmri  # noqa: E402

# The checks of a reply as jython/sml_probe.py writes it: one block is read occupied, one getter failed.
REPLY: dict[str, Any] = {
    "checks": [
        {"kind": "block", "name": "OS Switch 225", "auto": True, "want": 4, "have": 2, "sensor": "ILB1"},
        {"kind": "block", "name": "Track 9", "auto": True, "want": 3, "have": 2},
        {"kind": "turnout", "name": "Switch 225", "auto": True, "want": 4, "have": 4},
        {"kind": "mast", "name": "Mast 224LA", "auto": True, "want": "Approach", "have": "Approach"},
        {"kind": "sensor", "error": "getSensors: boom"},
    ],
}


class TextTest(unittest.TestCase):
    def test_unsatisfied_follows_the_sml_check(self) -> None:
        bad = probe.unsatisfied(REPLY)
        self.assertEqual([(c["kind"], c.get("name")) for c in bad], [("block", "OS Switch 225"), ("sensor", None)])


class WiringTest(unittest.TestCase):
    def test_hook_runs_after_each_clear_case_with_its_devices_set(self) -> None:
        pairs = scenarios.parse_dump(DUMP)
        fake = FakeJmri(pairs)
        setter = run_twin.DeviceSetter(fake, {"IT1": None, "IT2": None})  # type: ignore[arg-type]
        setter.set_all_known(SENSORS)
        cases = scenarios.plan_cases(pairs, SENSORS, TURNOUTS)
        prober = mock.Mock()
        prober.ask.side_effect = lambda s, d: {
            "turnout IT1": fake.state[("turnout", "IT1")],
            "sensor IS2": fake.state[("sensor", "IS2")],
        }
        out: list[dict[str, Any]] = []
        hook = scenarios.probe_hook(prober, out)
        results = scenarios.run_cases(fake, setter, cases, 0.6, run_twin.NO_SETTLE, hook)  # type: ignore[arg-type]
        self.assertEqual(
            [c.args for c in prober.ask.call_args_list],
            [("SYS Mast A", "Mast B"), ("SYS Mast A", "Mast C"), ("SYS Mast D", "Mast E")],
        )
        self.assertEqual(
            [(e["pair"], e["status"], e["aspect"]) for e in out],
            [
                ("Mast A -> Mast B", "pass", "Clear"),
                ("Mast A -> Mast C", "pass", "Clear"),
                ("Mast D -> Mast E", "pass", "Clear"),
            ],
        )
        self.assertEqual(out[0]["probe"], {"turnout IT1": CLOSED, "sensor IS2": INACTIVE})
        fresh = FakeJmri(pairs)
        fresh_setter = run_twin.DeviceSetter(fresh, {"IT1": None, "IT2": None})  # type: ignore[arg-type]
        fresh_setter.set_all_known(SENSORS)
        plain = scenarios.run_cases(fresh, fresh_setter, cases, 0.6, run_twin.NO_SETTLE)  # type: ignore[arg-type]
        self.assertEqual([(r.case.kind, r.status) for r in plain], [(r.case.kind, r.status) for r in results])


if __name__ == "__main__":
    unittest.main()
