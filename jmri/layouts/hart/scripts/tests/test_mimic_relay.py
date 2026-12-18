"""The Pi mimic relay publishes fake LCOS feedback only while the layout is off (R74 point 5)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import jmri_fake  # noqa: E402
from jmri_fake import FakeSensor, PowerManager, Sensor  # noqa: E402

RELAY = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/mimic_relay.py"


def relay(link=Sensor.INACTIVE, power=PowerManager.OFF):
    layout = jmri_fake.Layout()
    if link is not None:
        layout.sensors.add(FakeSensor("M2S1567", link))
    layout.power.setPower(power)
    env = jmri_fake.load_script(RELAY, layout)
    return layout, env


def request(*lines):
    return "7\n" + "\n".join(lines)


class Refusals(unittest.TestCase):
    def published(self, layout, env, value):
        try:
            env["handle"](value, layout.adapter)
        except env["Refused"]:
            pass
        return layout.adapter.published

    def test_publishes_when_the_link_is_down_and_power_is_not_on(self):
        layout, env = relay()
        self.assertEqual(
            self.published(layout, env, request("track/turnout/5 THROWN")), [("track/turnout/5", "THROWN", True)]
        )

    def test_refuses_every_state_but_inactive(self):
        for state in (Sensor.ACTIVE, Sensor.UNKNOWN, Sensor.INCONSISTENT, None):
            with self.subTest(state=state):
                layout, env = relay(link=state)
                self.assertEqual(self.published(layout, env, request("track/turnout/5 THROWN")), [])
                with self.assertRaises(env["Refused"]):
                    env["handle"](request("track/turnout/5 THROWN"), layout.adapter)

    def test_refuses_while_track_power_is_on(self):
        layout, env = relay(power=PowerManager.ON)
        self.assertEqual(self.published(layout, env, request("track/sensor/9 ACTIVE")), [])

    def test_power_unknown_with_the_link_down_still_publishes(self):
        layout, env = relay(power=PowerManager.UNKNOWN)
        self.assertEqual(len(self.published(layout, env, request("track/sensor/9 ACTIVE"))), 1)

    def test_a_read_error_refuses(self):
        layout, env = relay()
        layout.sensors = None  # the script's global manager is the old object; break its sensor instead
        env["sensors"] = None
        self.assertEqual(self.published(layout, env, request("track/sensor/9 ACTIVE")), [])

    def test_never_publishes_the_link_lamp_topic_itself(self):
        layout, env = relay()
        out = self.published(
            layout, env, request("track/sensor/1567 INACTIVE", "track/sensor/01567 INACTIVE", "track/sensor/9 ACTIVE")
        )
        self.assertEqual(out, [("track/sensor/9", "ACTIVE", True)])

    def test_command_topics_stay_dropped(self):
        layout, env = relay()
        self.assertEqual(self.published(layout, env, request("track/cmd/turnout/5 THROWN")), [])

    def test_a_ping_is_not_a_refusal(self):
        layout, env = relay(link=Sensor.ACTIVE)
        self.assertEqual(env["handle"]("8\nping", layout.adapter), 0)


if __name__ == "__main__":
    unittest.main()
