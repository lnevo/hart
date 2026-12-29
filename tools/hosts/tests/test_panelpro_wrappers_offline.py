"""The PanelPro smoke test publishes nothing (R74): it runs on a throwaway copy of the profile whose MQTT connections
name a closed local port, the profile copied from is never written, and it refuses to start PanelPro otherwise.

The sandbox comes from test_panelpro_wrappers.py.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import unittest
from pathlib import Path

# its folder is on sys.path under discover
from test_panelpro_wrappers import WrapperCase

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

    def test_panelpro_runs_on_a_copy_that_names_a_closed_local_port_only(self) -> None:
        done = self.smoke()
        self.assertIn("did not produce a marker", done.stderr)
        self.assertIn(str(self.tmpdir), (self.box.state / "launch_arg").read_text())
        launched = self.box.state / "launched_profile/profile"
        for name in ("profile.xml", f"{NODE}/profile.xml"):
            text = (launched / name).read_text(encoding="utf-8")
            self.assertIn('address="127.0.0.1"', text, name)
            self.assertIn('port="1"', text, name)
            self.assertIn('mdnsConfigure="false"', text, name)
            self.assertNotIn(".invalid", text, name)
        properties = (launched / "profile.properties").read_text(encoding="utf-8")
        self.assertIn(str(self.tmpdir), properties)
        self.assertNotIn("JMRI_UserFiles", properties)

    def test_a_copy_that_still_names_the_broker_stops_before_panelpro(self) -> None:
        self.write_brokers(first='comment="a>b" ')  # the rewrite does not read this tag; the check does
        done = self.smoke()
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("still names the MQTT broker broker.invalid:1883", done.stderr)
        self.assertFalse((self.box.state / "launch_arg").exists())

    def test_something_answering_on_the_closed_port_stops_before_panelpro(self) -> None:
        with socket.create_server(("127.0.0.1", 0)) as server:
            done = self.smoke(HART_PANELPRO_BROKER_PORT=str(server.getsockname()[1]))
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("which must be closed", done.stderr)
        self.assertFalse((self.box.state / "launch_arg").exists())

    def test_the_check_reads_every_node_profile(self) -> None:
        self.box.profile.write_bytes(self.box.original)  # the shared file names no broker; the node's does
        check = Path(self.box.root) / "tools/hosts/panelpro_sandbox.py"
        done = subprocess.run(
            [sys.executable, str(check), "offline-check", "--profile", str(self.box.profile)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(1, done.returncode)
        self.assertIn("node.invalid:1883", done.stderr)


if __name__ == "__main__":
    unittest.main()
