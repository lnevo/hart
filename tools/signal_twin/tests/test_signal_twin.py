from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
import run_twin  # noqa: E402
import scenarios  # noqa: E402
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
        self.assertEqual(
            {r.old: r.new for r in renames},
            {"M2S100": "IS:TWIN:M2S100", "M2S10": "IS:TWIN:M2S10", "MTT100": "IT:TWIN:MTT100"},
        )
        root = ET.parse(self.tmp / "out/tables.xml").getroot()
        self.assertEqual([e.get("class") for e in root.findall("sensors")], [INT_S])
        self.assertEqual(len(one(root, "sensors")), 3)  # moved beside the internal one
        turnouts = one(root, "turnouts")
        self.assertEqual(turnouts.get("class"), twin_tables.INTERNAL_MANAGERS["turnouts"][2])  # created
        self.assertEqual(list(root).index(turnouts), 1)  # where the OpenLCB one was, after sensors
        self.assertEqual(one(turnouts, "defaultclosedspeed").text, "Normal")
        self.assertEqual(one(turnouts, "turnout").get("sensor1"), "IS:TWIN:M2S100")
        self.assertEqual(one(root, ".//layoutblock").get("occupancysensor"), "IS:TWIN:M2S10")  # not M2S100's prefix
        self.assertEqual(one(root, ".//layoutturnout").get("turnoutname"), "IT:TWIN:MTT100")
        self.assertEqual(one(root, ".//layoutturnout").get("blockname"), "M2S1000x")  # not a whole word
        self.assertEqual(
            twin_tables.summary(renames),
            "renamed 3 hardware devices to internal: 2 sensors from "
            "MqttSensorManagerXml, 1 turnouts from OlcbTurnoutManagerXml",
        )

    def test_refuses_a_dangling_hardware_reference(self) -> None:
        self.src.write_text(TABLES.replace('blockname="M2S1000x"', 'blockname="M2S555"'), encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "M2S555"):
            twin_tables.build_twin(self.src, self.tmp / "out/tables.xml")

    def test_refuses_a_hardware_manager_it_cannot_map(self) -> None:
        self.src.write_text(
            TABLES.replace("<layoutblocks>", '<signalheads class="jmri.jmrix.mqtt.X"/><layoutblocks>'), encoding="utf-8"
        )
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

    def test_the_logic_delay_changes_in_the_twin_copy_only(self) -> None:
        sml = "<signalmastlogics><logicDelay>500</logicDelay><signalmastlogic/></signalmastlogics>"
        self.src.write_text(TABLES.replace("<layoutblocks>", sml + "<layoutblocks>"), encoding="utf-8")
        before = self.src.read_bytes()
        self.assertEqual(twin_tables.logic_delay(ET.parse(self.src).getroot()), 500)
        twin_tables.build_twin(self.src, self.tmp / "out/tables.xml", 100)
        self.assertEqual(twin_tables.logic_delay(ET.parse(self.tmp / "out/tables.xml").getroot()), 100)
        self.assertEqual(self.src.read_bytes(), before)
        twin_tables.build_twin(self.src, self.tmp / "keep/tables.xml")
        self.assertEqual(twin_tables.logic_delay(ET.parse(self.tmp / "keep/tables.xml").getroot()), 500)

    def test_a_missing_logic_delay_is_jmris_default_and_can_be_set(self) -> None:
        root = ET.fromstring("<layout-config><signalmastlogics><signalmastlogic/></signalmastlogics></layout-config>")
        self.assertEqual(twin_tables.logic_delay(root), 500)
        twin_tables.set_logic_delay(root, 100)
        self.assertEqual(twin_tables.logic_delay(root), 100)
        self.assertEqual(one(root, "signalmastlogics")[0].tag, "logicDelay")
        bare = ET.fromstring("<layout-config/>")
        twin_tables.set_logic_delay(bare, 100)
        self.assertIsNone(bare.find("signalmastlogics"))
        with self.assertRaisesRegex(TwinError, "not a whole number"):
            twin_tables.logic_delay(
                ET.fromstring("<l><signalmastlogics><logicDelay>x</logicDelay></signalmastlogics></l>")
            )
        with self.assertRaisesRegex(TwinError, "negative"):
            twin_tables.set_logic_delay(root, -1)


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
        xml.write_text(
            xml.read_text("utf-8").replace(
                "/>\n  <startup", '><connection class="jmri.jmrix.mqtt.Cfg"/></connections>\n  <startup'
            ),
            "utf-8",
        )
        with self.assertRaisesRegex(TwinError, "(?s)names 'mqtt'.*has a connection"):
            twin_profile.check_profile(twin)

    def test_refuses_other_tables_scripts_and_user_files(self) -> None:
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        xml = twin.profile / "profile/profile.xml"
        text = xml.read_text("utf-8").replace(str(self.tables.resolve()), "preference:tables.xml")
        xml.write_text(text.replace(twin_profile.JSON_ACTION, "jmri.web.server.WebServerAction"), "utf-8")
        (twin.userfiles / "jython").mkdir()
        with self.assertRaisesRegex(TwinError, "(?s)loads preference:tables.xml.*starts jmri.web.*holds jython"):
            twin_profile.check_profile(twin)

    def test_refuses_a_profile_that_could_store_on_quit(self) -> None:
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        props = twin.profile / "profile/profile.properties"
        props.write_text(
            props.read_text("utf-8").replace(
                twin_profile.STORE_CHECK_OFF, "jmri-configurexml.displayDialog=SkipDialog"
            ),
            "utf-8",
        )
        with self.assertRaisesRegex(TwinError, "a quit could Store"):
            twin_profile.check_profile(twin)

    def test_installs_the_named_images_and_nothing_else(self) -> None:
        src = self.tmp / "src"
        (src / "resources/misc").mkdir(parents=True)
        (src / "resources/misc/bg.jpg").write_bytes(b"jpg")
        (src / "jython").mkdir()
        (src / "jython/hide.py").write_text("x")
        self.tables.parent.mkdir(parents=True)
        self.tables.write_text('<a url="preference:resources/misc/bg.jpg" s="preference:jython/hide.py"/>', "utf-8")
        twin = twin_profile.write_profile(self.tmp / "jmri", self.tables, 22056)
        self.assertEqual(twin_profile.install_images(twin, src), ["resources/misc/bg.jpg"])
        self.assertFalse((twin.userfiles / "jython").exists())
        twin_profile.check_profile(twin)
        (twin.userfiles / "resources/misc/run.py").write_text("x")
        with self.assertRaisesRegex(TwinError, "holds resources/misc/run.py, not an image"):
            twin_profile.check_profile(twin)
        self.tables.write_text('<a url="preference:resources/misc/gone.png"/>', "utf-8")
        with self.assertRaisesRegex(TwinError, "does not hold"):
            twin_profile.install_images(twin, src)
        self.tables.write_text('<a url="preference:../escape.png"/>', "utf-8")
        with self.assertRaisesRegex(TwinError, "outside the user files"):
            twin_profile.install_images(twin, src)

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
        with (
            mock.patch.object(run_twin, "operating_status", return_value="operating since 18:00"),
            mock.patch.object(run_twin, "start_jmri") as start,
        ):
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

    def test_the_default_block_is_the_one_the_mast_protects(self) -> None:
        for given, want in (
            ([], ("Mast 4LA", "OS Switch 3")),
            (["--mast", "Mast 24L"], ("Mast 24L", "OS Switch 23a")),
            (["--block", "Track K"], ("Mast 4LA", "Track K")),
            (["--mast", "Mast 24L", "--block", "Track K"], ("Mast 24L", "Track K")),
        ):
            with (
                self.subTest(given),
                mock.patch.object(run_twin, "run", return_value={}) as run,
                mock.patch("sys.stdout", io.StringIO()),
            ):
                scratch = tempfile.mkdtemp(dir=self.tmp)
                self.assertEqual(run_twin.main(["--scratch", scratch, *given]), 0)
                args = run.call_args.args[0]
                self.assertEqual((args.mast, args.block), want)

    def test_a_mast_with_no_protected_block_needs_a_block(self) -> None:
        for mast, want in (("Bumper W-1", "no protected block; give --block"), ("Mast 999", "no mast of the device")):
            with self.subTest(mast), self.assertRaisesRegex(TwinError, want):
                run_twin.protected_block(mast)


class LaunchTest(unittest.TestCase):
    """The GUI launch: twin folders only, the caller's launcher variables dropped, no start beside another JMRI."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "jmri_home"
        for launcher in run_twin.LAUNCHERS.values():
            (self.home / launcher).parent.mkdir(parents=True, exist_ok=True)
            (self.home / launcher).write_text("#!/bin/sh\n")
        tables = self.tmp / "t.xml"
        tables.write_text("<layout-config/>", encoding="utf-8")
        self.twin = twin_profile.write_profile(self.tmp / "jmri", tables, 22057)

    def test_gui_args_and_env_name_only_the_twin(self) -> None:
        with mock.patch.dict(
            os.environ, {"JMRI_OPTIONS": "-Dorg.jmri.profile=My_JMRI_Railroad.3ef75bfd", "DEBUG": "yes"}
        ):
            args, env = run_twin.launch_command(self.home, self.twin, "gui")
        self.assertTrue(args[0].endswith("PanelPro.app/Contents/MacOS/StartJMRI"))
        self.assertIn(f"--settingsdir={self.twin.settings}", args)
        self.assertIn(f"--profile={self.twin.profile}", args)
        self.assertNotIn("JMRI_OPTIONS", env)
        self.assertNotIn("DEBUG", env)
        self.assertEqual(env["HOME"], str(self.twin.userfiles.parent / "home"))
        self.assertIn(f"-Duser.home={env['HOME']}", args)
        with self.assertRaisesRegex(TwinError, "not one of"):
            run_twin.launch_command(self.home, self.twin, "headless")

    def test_refuses_the_owners_settings_folder(self) -> None:
        owner = self.twin._replace(settings=run_twin.OWNER_SETTINGS)
        with self.assertRaisesRegex(TwinError, "owner's JMRI folder"):
            run_twin.launch_command(self.home, owner, "gui")

    def test_refuses_to_start_beside_another_jmri(self) -> None:
        with (
            mock.patch.object(run_twin, "other_jmri", return_value=["123 java apps.PanelPro.PanelPro"]),
            mock.patch.object(run_twin.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(TwinError, "another JMRI or CATS runs"):
                run_twin.start_jmri(self.home, self.twin, self.tmp / "log", "gui")
            popen.assert_not_called()

    def test_pgrep_failure_is_a_refusal(self) -> None:
        done = subprocess.CompletedProcess([], 3, "", "bad pattern")
        with mock.patch.object(run_twin.subprocess, "run", return_value=done):
            with self.assertRaisesRegex(TwinError, "cannot tell whether another JMRI runs"):
                run_twin.other_jmri()

    def test_java_command_skips_the_launcher_and_the_version_check(self) -> None:
        lines = {
            "11": "/bin/bash StartJMRI --settingsdir=/s",
            "12": "java -Djmri.prefsdir=/s -cp lib/JavaVersionCheckWindow.jar apps.JavaVersionCheckWindow",
            "13": "java -Djmri.prefsdir=/s -cp .:lib/JavaVersionCheckWindow.jar:lib/x.jar apps.PanelPro.PanelPro",
        }

        def run(args: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            out = "11\n12\n13\n" if args[0] == "pgrep" else lines[args[-1]]
            return subprocess.CompletedProcess(args, 0, out, "")

        with mock.patch.object(run_twin.subprocess, "run", side_effect=run):
            self.assertEqual(run_twin.java_command(mock.Mock(pid=11)), lines["13"])

    def test_check_launch(self) -> None:
        home = self.twin.userfiles.parent / "home"
        good = (
            f"java -Djmri.prefsdir={self.twin.settings} -Dorg.jmri.profile={self.twin.profile} "
            f"-Duser.home={home} -cp x apps.PanelPro.PanelPro"
        )
        run_twin.check_launch(good, self.twin)
        with self.assertRaisesRegex(TwinError, "missing"):
            run_twin.check_launch(
                good.replace(f"-Dorg.jmri.profile={self.twin.profile}", "-Dorg.jmri.profile=My_JMRI_Railroad.3ef75bfd"),
                self.twin,
            )


class FakeSocket:
    """recv returns the queued chunks; None stands for a quiet spell (the socket's own timeout)."""

    def __init__(self, chunks: list[bytes | None]) -> None:
        self.chunks = chunks

    def recv(self, _n: int) -> bytes:
        chunk = self.chunks.pop(0)
        if chunk is None:
            raise TimeoutError
        return chunk


class FakeJsonServer:
    """JMRI 5.16's JSON socket server as the client sees it, one per connection. It opens with ``hello``; each read
    takes every byte sent, answers the first message (echoing a positive ``id``) and drops the rest. A get or post
    subscribes the connection to that bean. A sensor post turns every mast Clear, and a subscribed mast's push is
    written from the signal logic's thread while the post's reply is being written, so its bytes land inside it."""

    def __init__(self, shared: dict[str, str]) -> None:
        self.shared = shared  # the layout state, which outlives a connection
        self.inbox, self.outbox = b"", b'{"type":"hello","data":{}}'
        self.subscribed: set[tuple[str, str]] = set()
        self.dropped: list[str] = []
        self.closed = False

    def sendall(self, data: bytes) -> None:
        self.inbox += data

    def close(self) -> None:
        self.closed = True

    def recv(self, _n: int) -> bytes:
        if not self.outbox and self.inbox:
            first, *rest = [line for line in self.inbox.decode("utf-8").splitlines() if line.strip()]
            self.inbox = b""
            self.dropped += rest
            self.answer(run_twin.json.loads(first))
        out, self.outbox = self.outbox, b""
        if not out:
            raise TimeoutError
        return out

    def answer(self, msg: dict) -> None:
        kind, data = msg["type"], msg["data"]
        rid = msg.get("id", 0)
        reply = run_twin.json.dumps(
            {"type": kind, "data": {**data, "aspect": self.shared["aspect"]}, **({"id": rid} if rid > 0 else {})}
        ).encode("utf-8")
        pushes = b""
        if kind == "sensor" and self.shared["aspect"] != "Clear":
            self.shared["aspect"] = "Clear"
            pushes = b"".join(
                run_twin.json.dumps({"type": k, "data": {"name": n, "aspect": "Clear"}}).encode("utf-8")
                for k, n in sorted(self.subscribed)
                if k == "signalMast"
            )
        half = len(reply) // 2
        self.outbox += reply[:half] + pushes + reply[half:]
        self.subscribed.add((kind, data["name"]))


class JsonClientTest(unittest.TestCase):
    def client(self, chunks: list[bytes | None]) -> run_twin.JsonClient:
        return self.on(lambda: FakeSocket(chunks))

    def on(self, connect: Any) -> run_twin.JsonClient:
        client = run_twin.JsonClient.__new__(run_twin.JsonClient)
        client._connect = connect  # type: ignore[method-assign]
        client.sock, client.buf, client.skipped, client.last_id = connect(), "", [], 0
        client.decoder = run_twin.json.JSONDecoder()
        client.utf8 = run_twin.codecs.getincrementaldecoder("utf-8")()
        return client

    def test_a_quiet_spell_and_a_split_character_do_not_end_the_wait(self) -> None:
        reply = '{"type":"signalMast","data":{"name":"Mäst","aspect":"Stop"}}'.encode()
        cut = reply.index("ä".encode()) + 1  # inside the two-byte character
        client = self.client([None, reply[:cut], None, reply[cut:]])
        self.assertEqual(client._next(run_twin.time.monotonic() + 5)["data"]["aspect"], "Stop")

    def test_a_push_written_inside_a_reply_does_not_stall_the_client(self) -> None:
        # The scenario run's stop: the mast's push, written by another JMRI thread, landed inside the sensor post's
        # reply; on one long connection that text never parses, so every later reply waits behind it.
        shared = {"aspect": "Stop"}
        servers: list[FakeJsonServer] = []

        def connect() -> FakeJsonServer:
            servers.append(FakeJsonServer(shared))
            return servers[-1]

        client = self.on(connect)
        servers.clear()
        client.request("signalMast", "IF$4RA", wait=0.2)
        self.assertEqual(client.request("sensor", "IS:TWIN:M2S401", "post", wait=0.2, state=2)["state"], 2)
        self.assertEqual(client.request("signalMast", "IF$4RA", wait=0.2)["aspect"], "Clear")
        self.assertEqual(len(servers), 3)
        self.assertTrue(all(s.closed and not s.dropped for s in servers))
        self.assertEqual(client.skipped, ["hello None"] * 3)

    def test_on_one_connection_the_split_reply_never_arrives(self) -> None:
        server = FakeJsonServer({"aspect": "Stop"})
        client = self.on(lambda: server)
        client.request("signalMast", "IF$4RA", wait=0.2)
        with self.assertRaisesRegex(TwinError, "post sensor 'IS:TWIN:M2S401'.*unparsed"):
            client.request("sensor", "IS:TWIN:M2S401", "post", wait=0.2, state=2)


class WatchAspectTest(unittest.TestCase):
    def test_with_no_before_it_returns_the_aspect_the_mast_settled_on(self) -> None:
        client = mock.Mock()
        client.request.side_effect = [
            {"aspect": "Approach"},
            {"aspect": "Approach"},
            {"aspect": "Clear"},
            {"aspect": "Clear"},
        ]
        clock = iter([0.0, 0.1, 0.2, 0.3, 0.4, 9.0])  # the deadline, four polls, then past it
        with (
            mock.patch.object(run_twin.time, "sleep"),
            mock.patch.object(run_twin.time, "monotonic", lambda: next(clock)),
        ):
            self.assertEqual(run_twin.watch_aspect(client, "Mast 1", None, 1.0), "Clear")
        self.assertEqual(client.request.call_count, 4)

    def test_with_a_before_it_stops_at_the_first_change(self) -> None:
        client = mock.Mock()
        client.request.side_effect = [{"aspect": "Clear"}, {"aspect": "Stop"}, {"aspect": "Clear"}]
        with mock.patch.object(run_twin.time, "sleep"):
            self.assertEqual(run_twin.watch_aspect(client, "Mast 1", "Clear", 5), "Stop")


class InterruptTest(unittest.TestCase):
    """An interrupt during a session stops the twin's process group; a real child process stands in for JMRI."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "t.xml").write_text("<layout-config/>", encoding="utf-8")
        self.procs: list[subprocess.Popen[bytes]] = []

    def tearDown(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                os.killpg(proc.pid, 9)
                proc.wait(10)

    def fake_jmri(self, *_args: object) -> subprocess.Popen[bytes]:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True)
        self.procs.append(proc)
        return proc

    def session(self) -> run_twin.TwinSession:
        return run_twin.TwinSession(self.tmp, self.tmp / "t.xml", 22057, self.tmp, "Mast 1")

    def patched(self, wait_ready: Any = None) -> Any:
        twin = mock.Mock(tables=self.tmp / "t.xml")
        return mock.patch.multiple(
            run_twin,
            prepare=mock.Mock(return_value=(twin, "renamed 0")),
            Names=mock.Mock(),
            start_jmri=mock.Mock(side_effect=self.fake_jmri),
            wait_ready=wait_ready or mock.Mock(return_value=mock.Mock()),
        )

    def test_sigint_and_sigterm_inside_the_session_stop_the_twin(self) -> None:
        import signal

        before = signal.getsignal(signal.SIGTERM)
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.patched(), self.assertRaises(KeyboardInterrupt), self.session() as s:
                os.kill(os.getpid(), signum)
                time.sleep(5)
            self.assertIsNotNone(self.procs[-1].poll(), signum)
            self.assertTrue(s.stop.startswith("stopped"), s.stop)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_an_interrupt_while_jmri_starts_stops_it(self) -> None:
        with self.patched(wait_ready=mock.Mock(side_effect=KeyboardInterrupt)), self.assertRaises(KeyboardInterrupt):
            with self.session():
                self.fail("the session must not start")
        self.assertIsNotNone(self.procs[-1].poll())

    def test_a_signal_while_start_jmri_spawns_is_held_until_the_group_can_be_stopped(self) -> None:
        import signal

        before = signal.getsignal(signal.SIGINT)
        for signum in (signal.SIGINT, signal.SIGTERM):

            def spawn_then_signal(*args: object, signum: int = signum) -> subprocess.Popen[bytes]:
                proc = self.fake_jmri(*args)
                os.kill(os.getpid(), signum)  # lands before start_jmri returns, so before self.proc is set
                return proc

            with (
                self.patched(),
                mock.patch.object(run_twin, "start_jmri", side_effect=spawn_then_signal),
                self.assertRaises(KeyboardInterrupt),
                self.session(),
            ):
                self.fail("the session must not start")
            self.assertIsNotNone(self.procs[-1].poll(), signum)
        self.assertIs(signal.getsignal(signal.SIGINT), before)

    def test_an_interrupted_run_writes_no_report_and_does_not_name_one(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(scenarios, "run", side_effect=KeyboardInterrupt),
            mock.patch.object(sys, "stdout", out),
            mock.patch.object(sys, "stderr", err),
        ):
            code = scenarios.main(["--scratch", str(self.tmp / "run")])
        self.assertEqual(code, 130)
        self.assertNotIn("report", out.getvalue())
        self.assertIn("no report written", err.getvalue())
        self.assertFalse((self.tmp / "run" / "scenarios.txt").exists())

    def test_a_finished_run_names_its_report(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(scenarios, "run", return_value=({}, [])),
            mock.patch.object(scenarios, "summary_text", return_value="summary\n"),
            mock.patch.object(sys, "stdout", out),
        ):
            code = scenarios.main(["--scratch", str(self.tmp / "run")])
        self.assertEqual(code, 0)
        self.assertIn(f"scenarios: report {(self.tmp / 'run').resolve() / 'scenarios.txt'}", out.getvalue())

    def test_a_second_interrupt_during_the_stop_still_ends_the_group(self) -> None:
        proc = mock.Mock(pid=4321, returncode=None)
        proc.poll.return_value = None
        proc.wait.side_effect = [KeyboardInterrupt, 0]
        with mock.patch.object(run_twin.os, "killpg") as killpg, self.assertRaises(KeyboardInterrupt):
            run_twin.stop_jmri(proc)
        self.assertEqual(
            [c.args for c in killpg.call_args_list], [(4321, run_twin.signal.SIGTERM), (4321, run_twin.signal.SIGKILL)]
        )


if __name__ == "__main__":
    unittest.main()
