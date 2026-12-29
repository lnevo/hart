"""The PanelPro smoke test publishes nothing (R74): it runs on a throwaway copy of the profile whose MQTT connections
name a private, empty mosquitto the run starts, the profile copied from is never written, and it refuses to start PanelPro otherwise.

The sandbox comes from test_panelpro_wrappers.py.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# its folder is on sys.path under discover
from test_panelpro_wrappers import WrapperCase, _default_signals, root

root.use("tools/hosts")
import panelpro_sandbox as sandbox  # noqa: E402

MOSQUITTO = shutil.which("mosquitto", path=f"{os.environ.get('PATH', '')}{os.pathsep}/usr/sbin")
SMOKE = "run_panelpro_smoke_test.sh"
NODE = "jmri-AAAA-1234"


def connections(address: str, first: str = "") -> str:
    return (
        '<connections xmlns="http://jmri.org/xml/schema/auxiliary-configuration/connections-2-9-6.xsd">\n'
        f'<connection xmlns="" {first}address="{address}" class="jmri.jmrix.mqtt.configurexml.MqttConnectionConfigXml" '
        'disabled="no" mdnsConfigure="true" port="1883" userName="MQTT"/>\n</connections>\n'
    )


class SmokeReachesNoBroker(WrapperCase):
    def setUp(self) -> None:
        super().setUp()
        folder = self.box.profile.parent
        self.node = folder / NODE / "profile.xml"
        self.node.parent.mkdir()
        self.write_brokers()
        (self.box.home / "JMRI_UserFiles").mkdir()
        (self.box.home / "JMRI_UserFiles/roster.xml").write_text("<roster/>\n", encoding="utf-8")
        self.tmpdir = self.box.tmp / "tmp"
        self.tmpdir.mkdir()

    def write_brokers(self, first: str = "") -> None:
        text = self.box.original.decode().replace(
            "</auxiliary-configuration>", connections("broker.invalid", first) + "</auxiliary-configuration>"
        )
        self.box.profile.write_text(text, encoding="utf-8")
        self.node.write_text(
            f"<auxiliary-configuration>\n{connections('node.invalid')}</auxiliary-configuration>\n", encoding="utf-8"
        )

    def smoke(self, **extra: str) -> subprocess.CompletedProcess[str]:
        """Run the smoke test and hold the real profile and user files untouched, and the copy removed."""
        real = [self.box.profile, self.node, self.box.profile.with_name("profile.properties")]
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in real]
        done = self.box.run(SMOKE, self.box.env(TMPDIR=str(self.tmpdir), **extra))
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in real])
        self.assertEqual([], list(self.box.profile.parent.glob("*.hart-run.*")))
        self.assertEqual(["roster.xml"], [p.name for p in (self.box.home / "JMRI_UserFiles").iterdir()])
        self.assertEqual([], list(self.tmpdir.iterdir()), "the copy is removed")
        return done

    def broker_gone(self) -> bool:
        pid = int((self.box.state / "broker.pid").read_text())
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False

    def refused(self, done: subprocess.CompletedProcess[str], message: str) -> None:
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(message, done.stderr)
        self.assertFalse((self.box.state / "launch_arg").exists(), "PanelPro must not start")

    def test_panelpro_runs_on_a_copy_that_names_the_private_broker_only(self) -> None:
        done = self.smoke()
        self.assertIn("did not produce a marker", done.stderr)
        self.assertTrue(self.broker_gone())
        self.assertIn(str(self.tmpdir), (self.box.state / "launch_arg").read_text())
        launched = self.box.state / "launched_profile/profile"
        ports = set()
        for name in ("profile.xml", f"{NODE}/profile.xml"):
            text = (launched / name).read_text(encoding="utf-8")
            self.assertIn('address="127.0.0.1"', text, name)
            self.assertIn('mdnsConfigure="false"', text, name)
            self.assertNotIn(".invalid", text, name)
            ports.update(re.findall(r' port="(\d+)"', text))
        self.assertEqual(1, len(ports), ports)
        self.assertNotIn("1883", ports)
        properties = (launched / "profile.properties").read_text(encoding="utf-8")
        self.assertIn(str(self.tmpdir), properties)
        self.assertNotIn("JMRI_UserFiles", properties)

    def test_an_allowed_publish_passes_and_the_broker_is_stopped(self) -> None:
        for topic in ("track/sensor/405", "track/state"):
            with self.subTest(topic=topic):
                done = self.smoke(FAKE_MODE="marker", FAKE_MARKER_FROM="HART_PANELPRO_SMOKE_MARKER", FAKE_PUBLISH=topic)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertIn(f"all allowed: {topic}", done.stdout)
                self.assertTrue(self.broker_gone())

    def test_any_other_publish_fails_the_test(self) -> None:
        for topic in (
            "track/cmd/turnout/408",
            "track/power",
            "cab/3/throttle",
            "track/signalhead/432",
            "track/signalmast/431",
            "track/turnout/408",
        ):
            with self.subTest(topic=topic):
                done = self.smoke(FAKE_MODE="marker", FAKE_MARKER_FROM="HART_PANELPRO_SMOKE_MARKER", FAKE_PUBLISH=topic)
                self.assertEqual(1, done.returncode, done.stderr)
                self.assertIn(f"published topics a test may not: {topic}", done.stderr)
                self.assertNotIn("PanelPro smoke: ok", done.stdout)
                self.assertTrue(self.broker_gone())

    def test_each_run_has_its_own_marker_and_log(self) -> None:
        env = self.box.env(TMPDIR=str(self.tmpdir))
        del env["HART_PANELPRO_SMOKE_MARKER"], env["HART_PANELPRO_SMOKE_LOG"]
        names = []
        for _ in range(2):
            done = self.box.run(SMOKE, env)
            log = re.search(r"log: (/tmp/hart_panelpro_smoke\.\d+\.log)$", done.stderr, re.MULTILINE)
            self.assertIsNotNone(log, done.stderr)
            self.addCleanup(Path(log.group(1)).unlink, missing_ok=True)
            launched = (self.box.state / "env").read_text()
            names.append((log.group(1), re.search(r"^HART_PANELPRO_SMOKE_MARKER=(.*)$", launched, re.MULTILINE)[1]))
        self.assertNotEqual(names[0][0], names[1][0])
        self.assertNotEqual(names[0][1], names[1][1])

    def test_a_signal_stops_the_broker(self) -> None:
        proc = subprocess.Popen(
            self.box.cmd(SMOKE),
            env=self.box.env(TMPDIR=str(self.tmpdir), FAKE_MODE="hang", HART_PANELPRO_TIMEOUT="60"),
            cwd=self.box.tmp,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=_default_signals,
        )
        self.box.java_pid()
        proc.terminate()
        self.assertEqual(143, proc.wait(timeout=30))
        self.assertTrue(self.broker_gone())

    def test_a_copy_that_still_names_the_broker_stops_before_panelpro(self) -> None:
        self.write_brokers(first='comment="a>b" ')  # the rewrite does not read this tag; the check does
        self.refused(self.smoke(), "still names the MQTT broker broker.invalid:1883")
        self.assertTrue(self.broker_gone())

    def test_something_answering_on_the_port_stops_before_panelpro(self) -> None:
        with socket.create_server(("127.0.0.1", 0)) as server:
            done = self.smoke(HART_PANELPRO_BROKER_PORT=str(server.getsockname()[1]))
        self.refused(done, "something already answers")
        self.assertFalse((self.box.state / "broker.pid").exists(), "no broker is started beside it")

    def test_a_missing_or_dead_mosquitto_stops_before_panelpro(self) -> None:
        self.refused(self.smoke(HART_PANELPRO_MOSQUITTO=str(self.box.tmp / "nowhere")), "mosquitto not found")
        dead = self.box.tmp / "dead"
        dead.write_text("#!/bin/bash\nexit 1\n", encoding="utf-8")
        dead.chmod(0o755)
        self.refused(self.smoke(HART_PANELPRO_MOSQUITTO=str(dead)), "did not answer and record")

    def test_the_check_reads_every_node_profile(self) -> None:
        self.box.profile.write_bytes(self.box.original)  # the shared file names no broker; the node's does
        check = Path(self.box.root) / "tools/hosts/panelpro_sandbox.py"
        done = subprocess.run(
            [sys.executable, str(check), "offline-check", "--profile", str(self.box.profile), "--port", "1"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(1, done.returncode)
        self.assertIn("node.invalid:1883", done.stderr)


class AllowedTopics(unittest.TestCase):
    """What a load and quit may publish, as JMRI builds each topic: MqttAdapter puts the channel before every one,
    the last will's included, and MqttSensorManager adds {0} to a send setting that has none."""

    def judge(self, topic: str, **options: str) -> bool:
        """Whether a run on a connection with these options may publish `topic`."""
        names = {"channel": "0 MQTTchannel", "send": "11.3", "will": "LastWillTopic"}
        rows = "".join(f"<option><name>{names[k]}</name><value>{v}</value></option>" for k, v in options.items())
        text = connections("127.0.0.1").replace("/>", f"><options>{rows}</options></connection>")
        with tempfile.TemporaryDirectory() as td:
            profile, log = Path(td) / "profile.xml", Path(td) / "mosquitto.log"
            profile.write_text(text, encoding="utf-8")
            log.write_text(
                "".join(
                    f"1: Received PUBLISH from x (d0, q2, r1, m1, '{t}', ... (0 bytes))\n"
                    for t in (sandbox.PROBE_TOPIC, topic)
                ),
                encoding="utf-8",
            )
            try:
                self.assertEqual([topic], sandbox.published(profile, log))
            except sandbox.pp.ProfileError as exc:
                self.assertIn(f"published topics a test may not: {topic}", str(exc))
                return False
            return True

    def test_an_empty_channel_allows_the_plain_topics(self) -> None:
        live = {"channel": "", "send": "track/sensor/{0}", "will": "track/state"}
        for options in (live, {**live, "channel": " "}, {}):
            with self.subTest(options=options):
                self.assertTrue(self.judge("track/state", **options))
                self.assertTrue(self.judge("track/sensor/405", **options))
                self.assertFalse(self.judge("track/sensor/", **options))
                self.assertFalse(self.judge("yard.1/track/state", **options))

    def test_a_channel_is_before_every_topic(self) -> None:
        for will in ({}, {"will": "track/state"}, {"will": "host/state"}):
            with self.subTest(will=will):
                options = {"channel": "yard.1/", "send": "track/sensor/{0}", **will}
                topic = will.get("will", "track/state")
                self.assertTrue(self.judge(f"yard.1/{topic}", **options))
                self.assertTrue(self.judge("yard.1/track/sensor/405", **options))
                self.assertFalse(self.judge(topic, **options))
                self.assertFalse(self.judge("track/sensor/405", **options))
                self.assertFalse(self.judge(f"yardx1/{topic}", **options))

    def test_only_the_last_will_the_connection_names_is_allowed(self) -> None:
        self.assertFalse(self.judge("track/state", will="host/state"))
        self.assertFalse(self.judge("track/state", will=""))

    def test_a_send_setting_without_a_place_for_the_sensor_gets_one_at_its_end(self) -> None:
        for channel in ("", "yard.1/"):
            with self.subTest(channel=channel):
                options = {"channel": channel, "send": "track/sensor/"}
                self.assertTrue(self.judge(f"{channel}track/sensor/405", **options))
                self.assertFalse(self.judge(f"{channel}track/sensor/", **options))
                self.assertFalse(self.judge(f"{channel}track/sensor/405/x", **options))


@unittest.skipUnless(MOSQUITTO, "no mosquitto on this computer")
class RealMosquittoLog(unittest.TestCase):
    """The config the run writes and the publish lines it reads, against a real mosquitto."""

    def test_the_broker_records_what_is_published(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            conf, log = Path(td) / "mosquitto.conf", Path(td) / "mosquitto.log"
            port = sandbox.free_port()
            sandbox.broker_config(port, conf)
            with open(log, "w", encoding="utf-8") as out:
                proc = subprocess.Popen([MOSQUITTO, "-c", str(conf)], stdout=out, stderr=out)
            try:
                sandbox.broker_ready(port, log)
                self.assertEqual([sandbox.PROBE_TOPIC], sandbox._topics(log))
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
