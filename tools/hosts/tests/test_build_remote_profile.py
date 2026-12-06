"""Tests for tools/hosts/remote/build_remote_profile.py (wiki/projects/remote-dispatch.md, stage 4)."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/remote")
    import build_remote_profile as brp

PREFIX = brp.FOLDER + "/"


class Built(unittest.TestCase):
    zip_path: Path
    tmp: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.zip_path = Path(cls.tmp.name) / "remote.zip"
        assert brp.main(["--out", str(cls.zip_path)]) == 0

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def read(self, name: str) -> str:
        with zipfile.ZipFile(self.zip_path) as z:
            return z.read(PREFIX + name).decode("utf-8")

    def names(self) -> list[str]:
        with zipfile.ZipFile(self.zip_path) as z:
            return z.namelist()

    def connections(self) -> dict[str, ET.Element]:
        root = ET.fromstring(self.read("profile/profile.xml"))
        return {c.get("systemPrefix", ""): c for c in root.iter("connection")}

    def test_lcc_simulator_is_m_and_mqtt_is_m2_on_the_pis_vpn_address(self) -> None:
        conns = self.connections()
        self.assertEqual(set(conns), {"M", "M2"})
        self.assertIn("loopback", conns["M"].get("class", ""))
        self.assertEqual(conns["M"].get("manufacturer"), "LCC")
        self.assertEqual(conns["M2"].get("manufacturer"), "MQTT")
        self.assertEqual(conns["M2"].get("address"), "10.99.0.150")
        self.assertEqual(conns["M2"].get("port"), "1883")

    def test_a_dropped_remote_leaves_no_retained_offline(self) -> None:
        options = {o.findtext("name"): o.findtext("value") or "" for o in self.connections()["M2"].iter("option")}
        self.assertEqual(options.get("LastWillTopic"), "")
        self.assertEqual(options.get("LastWillMessage"), "")

    def test_start_up_loads_the_tables_then_status_and_coordinator_only(self) -> None:
        root = ET.fromstring(self.read("profile/profile.xml"))
        performed = [p.get("name") for p in root.iter("perform") if p.get("enabled") == "yes"]
        self.assertEqual(
            performed,
            [
                "apps.SystemConsoleAction",
                "preference:tables.xml",
                "preference:jython/panel_status.py",
                "preference:jython/signal_coordinator.py",
            ],
        )

    def test_user_files_are_the_profile_folder(self) -> None:
        props = self.read("profile/profile.properties").splitlines()
        self.assertIn("jmri-implementation.user-files=profile\\:", props)
        self.assertFalse([p for p in props if p.startswith("jmri-util-gui.lookAndFeel")])

    def test_every_file_the_profile_names_is_in_the_zip(self) -> None:
        names = set(self.names())
        tables = self.read("tables.xml")
        for rel in re.findall(r'["]preference:([^"]+)"', tables) + re.findall(r">preference:([^<]+)<", tables):
            self.assertIn(PREFIX + rel, names)
        for role_rel in brp.JYTHON_LIST.read_text().splitlines():
            parts = role_rel.split()
            if len(parts) == 2 and parts[0] in brp.LOADED_ROLES:
                self.assertIn(PREFIX + "jython/" + Path(parts[1]).name, names)
        self.assertEqual(self.read("tables.xml"), brp.TABLES.read_text(encoding="utf-8"))

    def test_the_mqtt_fix_jar_ships_with_its_source_for_jmri_5_16_0(self) -> None:
        with zipfile.ZipFile(self.zip_path) as z:
            jar = z.read("mqtt-fix/hart-mqtt-race-fix.jar")
            source = z.read("mqtt-fix/MqttAdapter.java")
            readme = z.read("mqtt-fix/README.txt").decode("utf-8")
        self.assertEqual(jar, (brp.OVERLAY / "hart-mqtt-race-fix.jar").read_bytes())
        self.assertEqual(source, (brp.OVERLAY / "MqttAdapter.java").read_bytes())
        with zipfile.ZipFile(brp.OVERLAY / "hart-mqtt-race-fix.jar") as j:
            manifest = j.read("META-INF/MANIFEST.MF").decode("utf-8")
        self.assertIn("HART-JMRI-Base: 5.16.0 909e15189e", manifest)
        self.assertIn("5.16.0 (build 909e15189e)", readme)
        self.assertIn("GNU General Public License", readme)

    def test_the_same_repo_builds_the_same_bytes(self) -> None:
        again = Path(self.tmp.name) / "again.zip"
        self.assertEqual(brp.main(["--out", str(again)]), 0)
        self.assertEqual(again.read_bytes(), self.zip_path.read_bytes())

    def test_address_override_changes_only_the_mqtt_address(self) -> None:
        local = Path(self.tmp.name) / "local.zip"
        self.assertEqual(brp.main(["--out", str(local), "--address", "192.0.2.7"]), 0)
        with zipfile.ZipFile(local) as z:
            xml = z.read(PREFIX + "profile/profile.xml").decode("utf-8")
            names = z.namelist()
        self.assertEqual(xml, self.read("profile/profile.xml").replace("10.99.0.150", "192.0.2.7"))
        self.assertEqual(names, self.names())


class Refusals(unittest.TestCase):
    def test_two_mqtt_connections_are_refused(self) -> None:
        one = '<connection address="a" class="x" manufacturer="MQTT">'
        with self.assertRaises(brp.ProfileError):
            brp.with_address(one + one, "b")

    def test_tables_paths_in_any_quoting_are_collected_and_unknown_ones_refused(self) -> None:
        xml = (
            "<a url='preference:resources/misc/one.png'/><b>preference:resources/misc/two.png</b>"
            '<c url="preference:resources/misc/one.png"/><script>preference:jython/x.py</script>'
        )
        self.assertEqual(brp.preference_paths(xml), (["x.py"], ["resources/misc/one.png", "resources/misc/two.png"]))
        with self.assertRaises(brp.ProfileError):
            brp.preference_paths('<a url="preference:operations/OperationsCarRoster.xml"/>')

    def test_a_start_up_script_missing_from_the_jython_list_is_refused(self) -> None:
        with self.assertRaises(brp.ProfileError):
            brp.jython_files(["no_such_script.py"])

    def test_a_refusal_exits_1_and_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "x.zip"
            original = brp.TABLES
            brp.TABLES = Path(d) / "missing.xml"
            try:
                self.assertEqual(brp.main(["--out", str(out)]), 1)
            finally:
                brp.TABLES = original
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
