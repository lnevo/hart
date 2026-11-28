from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_twin  # noqa: E402
import twin_profile  # noqa: E402
import twin_tables  # noqa: E402
from twin_tables import TwinError, paths  # noqa: E402

MQTT_S = "jmri.jmrix.mqtt.configurexml.MqttSensorManagerXml"
OLCB_T = "jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml"
INT_S = "jmri.jmrix.internal.configurexml.InternalSensorManagerXml"

TABLES = f"""<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <sensors class="{MQTT_S}">
    <sensor><systemName>M2S100</systemName><userName>BS K-1</userName><comment>planned M2S900</comment></sensor>
    <sensor><systemName>M2S10</systemName><userName>BS K-2</userName></sensor>
  </sensors>
  <sensors class="{INT_S}">
    <sensor><systemName>IS:HART:1</systemName><userName>Lamp</userName></sensor>
  </sensors>
  <turnouts class="{OLCB_T}">
    <defaultclosedspeed>Normal</defaultclosedspeed>
    <turnout feedback="TWOSENSOR" sensor1="M2S100" sensor2="BS K-2"><systemName>MTT100</systemName></turnout>
  </turnouts>
  <layoutblocks><layoutblock occupancysensor="M2S10"><systemName>ILB1</systemName><userName>Track K</userName>
  </layoutblock></layoutblocks>
  <LayoutEditor><layoutturnout turnoutname="MTT100" blockname="M2S1000x"/></LayoutEditor>
</layout-config>
"""


def one(parent: ET.Element, path: str) -> ET.Element:
    found = parent.find(path)
    assert found is not None, path
    return found


class TwinTablesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "tables.xml"
        self.src.write_text(TABLES, encoding="utf-8")

    def test_moves_renames_and_rewrites_references(self) -> None:
        renames = twin_tables.build_twin(self.src, self.tmp / "out/tables.xml")
        self.assertEqual({r.old: r.new for r in renames},
                         {"M2S100": "IS:TWIN:M2S100", "M2S10": "IS:TWIN:M2S10", "MTT100": "IT:TWIN:MTT100"})
        root = ET.parse(self.tmp / "out/tables.xml").getroot()
        self.assertEqual([e.get("class") for e in root.findall("sensors")], [INT_S])
        self.assertEqual(len(one(root, "sensors")), 3)                       # moved beside the internal one
        turnouts = one(root, "turnouts")
        self.assertEqual(turnouts.get("class"), twin_tables.INTERNAL_MANAGERS["turnouts"][2])   # created
        self.assertEqual(list(root).index(turnouts), 1)                    # where the OpenLCB one was, after sensors
        self.assertEqual(one(turnouts, "defaultclosedspeed").text, "Normal")
        self.assertEqual(one(turnouts, "turnout").get("sensor1"), "IS:TWIN:M2S100")
        self.assertEqual(one(root, ".//layoutblock").get("occupancysensor"), "IS:TWIN:M2S10")   # not M2S100's prefix
        self.assertEqual(one(root, ".//layoutturnout").get("turnoutname"), "IT:TWIN:MTT100")
        self.assertEqual(one(root, ".//layoutturnout").get("blockname"), "M2S1000x")             # not a whole word
        self.assertEqual(twin_tables.summary(renames), "renamed 3 hardware devices to internal: 2 sensors from "
                         "MqttSensorManagerXml, 1 turnouts from OlcbTurnoutManagerXml")

    def test_refuses_a_dangling_hardware_reference(self) -> None:
        self.src.write_text(TABLES.replace('blockname="M2S1000x"', 'blockname="M2S555"'), encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "M2S555"):
            twin_tables.build_twin(self.src, self.tmp / "out/tables.xml")

    def test_refuses_a_hardware_manager_it_cannot_map(self) -> None:
        self.src.write_text(TABLES.replace("<layoutblocks>", '<signalheads class="jmri.jmrix.mqtt.X"/><layoutblocks>'),
                            encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "no internal counterpart"):
            twin_tables.build_twin(self.src, self.tmp / "out/tables.xml")

    def test_refuses_to_overwrite_its_source(self) -> None:
        with self.assertRaisesRegex(TwinError, "overwrite"):
            twin_tables.build_twin(self.src, self.src)

    def test_check_refuses_the_untwinned_tables(self) -> None:
        with self.assertRaisesRegex(TwinError, "hardware manager"):
            twin_tables.check_twin_tables(self.src)
        with self.assertRaisesRegex(TwinError, "cannot read"):
            twin_tables.check_twin_tables(self.tmp / "missing.xml")

    def test_check_finds_a_non_internal_system_name(self) -> None:
        bad = TABLES.replace(f'<sensors class="{MQTT_S}">', '<sensors class="x">').replace("MTT100", "IT1")
        self.src.write_text(bad.replace(f'class="{OLCB_T}"', 'class="y"'), encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "'M2S100' is not internal"):
            twin_tables.check_twin_tables(self.src)

    def test_master_tables_make_a_safe_twin(self) -> None:
        renames = twin_tables.build_twin(paths.TABLES_XML, self.tmp / "twin.xml")
        self.assertTrue(renames)
        self.assertTrue(all(r.new.startswith(("IS:TWIN:", "IT:TWIN:")) for r in renames))
        twin_tables.check_twin_tables(self.tmp / "twin.xml")


class TwinProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.tables = self.tmp / "twin/tables.xml"

    def test_written_profile_passes_and_loads_only_the_twin(self) -> None:
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        twin_profile.check_profile(twin)
        xml = (twin.profile / "profile/profile.xml").read_text("utf-8")
        self.assertIn(str(self.tables.resolve()), xml)
        self.assertIn(twin_profile.JSON_ACTION, xml)

    def test_a_scratch_path_holding_a_hardware_word_still_passes(self) -> None:
        root = self.tmp / "mqtt-twin"
        twin = twin_profile.write_profile(root / "jmri", root / "twin/tables.xml", 22056)
        twin_profile.check_profile(twin)

    def test_refuses_a_connection_or_an_mqtt_word(self) -> None:
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        xml = twin.profile / "profile/profile.xml"
        xml.write_text(xml.read_text("utf-8").replace(
            '/>\n  <startup', '><connection class="jmri.jmrix.mqtt.Cfg"/></connections>\n  <startup'), "utf-8")
        with self.assertRaisesRegex(TwinError, "(?s)names 'mqtt'.*has a connection"):
            twin_profile.check_profile(twin)

    def test_refuses_other_tables_scripts_and_user_files(self) -> None:
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        xml = twin.profile / "profile/profile.xml"
        text = xml.read_text("utf-8").replace(str(self.tables.resolve()), "preference:tables.xml")
        xml.write_text(text.replace(twin_profile.JSON_ACTION, "jmri.web.server.WebServerAction"), "utf-8")
        (twin.userfiles / "jython").mkdir()
        with self.assertRaisesRegex(TwinError, "(?s)loads preference:tables.xml.*starts jmri.web.*not empty"):
            twin_profile.check_profile(twin)

    def test_refuses_a_used_folder_and_a_bad_port(self) -> None:
        (self.tmp / "jmri").mkdir()
        (self.tmp / "jmri/x").write_text("x")
        with self.assertRaisesRegex(TwinError, "not empty"):
            twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        with self.assertRaisesRegex(TwinError, "user port"):
            twin_profile.write_profile(self.tmp / "fresh", self.tables, 80)


class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "tables.xml"
        self.src.write_text(TABLES, encoding="utf-8")

    def test_refuses_to_start_while_operating(self) -> None:
        with mock.patch.object(run_twin, "operating_status", return_value="operating since 18:00"), \
                mock.patch.object(run_twin, "start_jmri") as start:
            with self.assertRaisesRegex(TwinError, "operating since 18:00"):
                run_twin.prepare(self.tmp / "run", self.src, 22056)
            start.assert_not_called()

    def test_prepare_checks_and_resolves_names(self) -> None:
        with mock.patch.object(run_twin, "operating_status", return_value="not operating"):
            twin, renamed = run_twin.prepare(self.tmp / "run", self.src, 22056)
        self.assertIn("renamed 3", renamed)
        root = ET.parse(twin.tables).getroot()
        sensor = run_twin.block_sensor(root, "Track K")
        self.assertEqual(run_twin.system_name(root, "sensor", sensor), "IS:TWIN:M2S10")
        with self.assertRaisesRegex(TwinError, "no layout block"):
            run_twin.block_sensor(root, "Nowhere")
        with self.assertRaisesRegex(TwinError, "no signalmast"):
            run_twin.system_name(root, "signalmast", "Mast 1")



class FakeSocket:
    """recv returns the queued chunks; None stands for a quiet spell (the socket's own timeout)."""

    def __init__(self, chunks: list[bytes | None]) -> None:
        self.chunks = chunks

    def recv(self, _n: int) -> bytes:
        chunk = self.chunks.pop(0)
        if chunk is None:
            raise TimeoutError
        return chunk


class JsonClientTest(unittest.TestCase):
    def client(self, chunks: list[bytes | None]) -> run_twin.JsonClient:
        client = run_twin.JsonClient.__new__(run_twin.JsonClient)
        client.sock, client.buf = FakeSocket(chunks), ""
        client.decoder = run_twin.json.JSONDecoder()
        client.utf8 = run_twin.codecs.getincrementaldecoder("utf-8")()
        return client

    def test_a_quiet_spell_and_a_split_character_do_not_end_the_wait(self) -> None:
        reply = '{"type":"signalMast","data":{"name":"Mäst","aspect":"Stop"}}'.encode("utf-8")
        cut = reply.index("ä".encode("utf-8")) + 1  # inside the two-byte character
        client = self.client([None, reply[:cut], None, reply[cut:]])
        self.assertEqual(client._next(run_twin.time.monotonic() + 5)["data"]["aspect"], "Stop")


class WatchAspectTest(unittest.TestCase):
    def test_with_no_before_it_returns_the_aspect_the_mast_settled_on(self) -> None:
        client = mock.Mock()
        client.request.side_effect = [{"aspect": "Approach"}, {"aspect": "Approach"}, {"aspect": "Clear"}, {"aspect": "Clear"}]
        clock = iter([0.0, 0.1, 0.2, 0.3, 0.4, 9.0])  # the deadline, four polls, then past it
        with mock.patch.object(run_twin.time, "sleep"), mock.patch.object(run_twin.time, "monotonic", lambda: next(clock)):
            self.assertEqual(run_twin.watch_aspect(client, "Mast 1", None, 1.0), "Clear")
        self.assertEqual(client.request.call_count, 4)

    def test_with_a_before_it_stops_at_the_first_change(self) -> None:
        client = mock.Mock()
        client.request.side_effect = [{"aspect": "Clear"}, {"aspect": "Stop"}, {"aspect": "Clear"}]
        with mock.patch.object(run_twin.time, "sleep"):
            self.assertEqual(run_twin.watch_aspect(client, "Mast 1", "Clear", 5), "Stop")


if __name__ == "__main__":
    unittest.main()
