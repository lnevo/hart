from __future__ import annotations

import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType
from typing import ClassVar

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import level_masts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.control import sml_qa  # noqa: E402

ROOT = paths.REPO_ROOT
SCRIPT = ROOT / "tools/mqtt-mimic/qa/run_native_sml_qa.py"
RUN = ["--run", "--broker", "qa-broker.invalid"]
TABLES = paths.TABLES_XML


def load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_native_sml_qa", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = sys.modules["run_native_sml_qa"] = importlib.util.module_from_spec(spec)  # its dataclasses look it up
    spec.loader.exec_module(mod)
    return mod


def table_masts() -> dict[str, tuple[str, ...]]:
    masts = {}
    for mast in ET.parse(TABLES).getroot().iter("signalmast"):
        name = mast.findtext("userName")
        if name:
            masts[name] = tuple(level_masts.mast_heads(mast.findtext("systemName") or ""))
    return masts


LIVE_IP = "192.0.2.1"


def fake_dns(live: str, aliases: tuple[str, ...] = ()):
    # why: the layout broker and its aliases share one address, every other name has its own

    def getaddrinfo(host, *_a, **_k):
        ip = LIVE_IP if host == live or host in aliases else "192.0.2." + str(2 + sum(map(ord, host)) % 200)
        return [(2, 1, 6, "", (ip, 0))]

    return getaddrinfo


class NativeSmlQaTest(unittest.TestCase):
    qa: ClassVar[ModuleType]

    def setUp(self) -> None:
        from unittest import mock

        patch = mock.patch.object(
            self.qa.socket, "getaddrinfo", fake_dns(self.qa.mqtt_broker(), ("layout-alias.invalid",))
        )
        patch.start()
        self.addCleanup(patch.stop)

    @classmethod
    def setUpClass(cls) -> None:
        cls.qa = load_module()
        cls.qa.MAST_HEADS.update(cls.qa.load_mast_heads())  # as main() does

    def test_masts_and_heads_match_tables(self) -> None:
        masts = table_masts()
        self.assertEqual(set(self.qa.MAST_HEADS), self.qa.LIVE_MASTS)
        for mast, heads in self.qa.MAST_HEADS.items():
            self.assertEqual(masts.get(mast), heads, mast)

    def test_heads_come_from_tables(self) -> None:
        self.assertEqual(self.qa.load_mast_heads(TABLES), self.qa.MAST_HEADS)
        self.assertEqual(self.qa.MAST_HEADS["Mast 6LB"], ("IH432",))
        self.assertEqual(self.qa.MAST_HEADS["Mast 40LA"], ("IH:HART:C1:40LA_Top", "IH:HART:C1:40LA_Bottom"))

    def test_live_masts_are_staging_visible_masts(self) -> None:
        self.assertIn("Mast 67", self.qa.LIVE_MASTS)
        self.assertNotIn("Bumper W-1", self.qa.LIVE_MASTS)  # hidden virtual mast
        self.assertNotIn("Mast 108LA", self.qa.LIVE_MASTS)  # main level

    def test_unreadable_head_mast_fails_loudly(self) -> None:
        import tempfile

        xml = (
            "<layout-config><signalmasts>"
            "<signalmast><systemName>IF$shsm:basic:one-low(IH1)</systemName><userName>Mast A</userName></signalmast>"
            "<signalmast><systemName>IF$shsm:basic:one-low(Head B)</systemName><userName>Mast B</userName></signalmast>"
            "</signalmasts></layout-config>"
        )
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tables.xml"
            path.write_text(xml, encoding="utf-8")
            with self.assertRaises(self.qa.QAError) as ctx:
                self.qa.load_mast_heads(path)
        self.assertIn("Mast B", str(ctx.exception))

    def test_expected_mast_names_exist(self) -> None:
        steps, _ = self.qa.load_steps()
        named = {mast for st in steps for mast, _ in st.expect}
        self.assertIn("Mast 40LA", named)
        self.assertLessEqual(named, set(table_masts()))

    def test_every_driven_device_has_an_lcos_address(self) -> None:
        steps, drives = self.qa.load_steps()
        driven = {c.device for st in steps for c in (*st.before, *st.after)}
        self.assertEqual(set(drives), driven)
        for d in drives.values():
            self.assertTrue(d.address.isdigit(), d)
        self.assertEqual(drives["switch:35"].feedback, ("167", "168"))  # FB Switch 35 N and R

    def test_writes_set_feedback_before_the_turnout(self) -> None:
        drives = {
            "switch:1": sml_qa.Drive("switch:1", "Switch 1", "turnout", "408", ("470", "471")),
            "switch:7": sml_qa.Drive("switch:7", "Switch 7", "turnout", "1308", None),
            "det:os:1": sml_qa.Drive("det:os:1", "BS Switch 1", "occupancy", "401", None),
        }
        change = sml_qa.Change
        self.assertEqual(
            self.qa.writes(change("switch:1", "THROWN", 2), drives),
            [("track/sensor/470", "INACTIVE"), ("track/sensor/471", "ACTIVE"), ("track/turnout/408", "THROWN")],
        )
        self.assertEqual(
            self.qa.writes(change("switch:1", "CLOSED", 2), drives),
            [("track/sensor/470", "ACTIVE"), ("track/sensor/471", "INACTIVE"), ("track/turnout/408", "CLOSED")],
        )
        self.assertEqual(self.qa.writes(change("switch:7", "CLOSED", 2), drives), [("track/turnout/1308", "CLOSED")])
        self.assertEqual(self.qa.writes(change("det:os:1", "ACTIVE", 2), drives), [("track/sensor/401", "ACTIVE")])
        self.assertEqual(
            self.qa.touched_topics(drives),
            ["track/turnout/408", "track/turnout/1308", "track/sensor/470", "track/sensor/471", "track/sensor/401"],
        )

    def test_list_prints_the_steps_and_publishes_nothing(self) -> None:
        import io
        from unittest import mock

        out = io.StringIO()
        with (
            mock.patch.object(self.qa, "pub", side_effect=AssertionError("published")),
            mock.patch.object(self.qa.subprocess, "run", side_effect=AssertionError("ran a client")),
            mock.patch.object(self.qa.subprocess, "check_call", side_effect=AssertionError("ran a client")),
            mock.patch("sys.stdout", out),
        ):
            self.assertEqual(self.qa.main(["--list"]), 0)
        steps, drives = self.qa.load_steps()
        lines = out.getvalue().splitlines()
        self.assertEqual(lines, self.qa.step_list(steps, drives))
        self.assertEqual([ln[3:] for ln in lines if ln.startswith("## ")], [st.tag for st in steps])
        self.assertEqual(lines[0], f"touched {len(self.qa.touched_topics(drives))}")
        self.assertIn("  before track/turnout/110 THROWN", lines)  # qa01: Switch 39 thrown
        self.assertNotIn("cmd", out.getvalue())

    def test_a_bad_steps_file_ends_main_with_one_line(self) -> None:
        import functools
        import io
        import tempfile
        from unittest import mock

        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "steps.csv"
            path.write_text("tag,n,part\n", encoding="utf-8")
            with (
                mock.patch.object(self.qa, "load_steps", functools.partial(self.qa.load_steps, path)),
                mock.patch("sys.stderr", err),
            ):
                self.assertEqual(self.qa.main(["--list"]), 2)
        self.assertRegex(err.getvalue(), r"^run_native_sml_qa: steps.csv: no column device")
        self.assertEqual(len(err.getvalue().splitlines()), 1)

    def test_every_turnout_takes_its_feedback_from_the_master(self) -> None:
        """Switch 7 included: the master gives it fb:7:N and fb:7:R (M2S1367, M2S1368), and tables.xml has it
        TWOSENSOR."""
        _, drives = self.qa.load_steps()
        self.assertEqual(drives["switch:7"].feedback, ("1367", "1368"))
        self.assertEqual([d for d, v in drives.items() if v.layer == "turnout" and v.feedback is None], [])

    def test_run_drives_and_checks_each_step_with_no_broker(self) -> None:
        from unittest import mock

        published, seen = [], []
        snap = {"Mast A": {"aspect": "Stop", "held": None}}
        drives = {
            "switch:35": sml_qa.Drive("switch:35", "Switch 35", "turnout", "108", None),
            "det:os:1": sml_qa.Drive("det:os:1", "BS Switch 1", "occupancy", "401", None),
        }
        steps = (
            sml_qa.Step(
                "t1",
                "d",
                (("Mast A", "stop"),),
                before=(sml_qa.Change("switch:35", "THROWN", 2),),
                after=(sml_qa.Change("det:os:1", "INACTIVE", 3),),
            ),
            sml_qa.Step("t2", "d", (("Mast A", "nonstop"),), (), ()),
        )
        run = self.qa.Run()

        def snapshot() -> dict:
            seen.append(1)
            return snap

        with (
            mock.patch.object(self.qa, "pub", lambda t, p: published.append((t, p))),
            mock.patch.object(self.qa, "jmri_snapshot", snapshot),
            mock.patch.object(self.qa, "mqtt_heads", dict),
            mock.patch.object(self.qa, "SETTLE", 0),
            mock.patch("sys.stdout"),
        ):
            self.qa.run_scenario(run, steps, drives)
        self.assertEqual(published, [("track/turnout/108", "THROWN"), ("track/sensor/401", "INACTIVE")])
        self.assertEqual(len(seen), 2)
        self.assertEqual(run.failures, ["[FAIL] t2: Mast A = 'Stop' (expected nonstop)"])
        self.assertEqual(len(run.notes), 2)

    def test_no_arguments_lists_and_publishes_nothing(self) -> None:
        import io
        from unittest import mock

        out = io.StringIO()
        with (
            mock.patch.object(self.qa, "pub", side_effect=AssertionError("published")),
            mock.patch.object(self.qa, "capture_baseline", side_effect=AssertionError("ran")),
            mock.patch("sys.stdout", out),
        ):
            self.assertEqual(self.qa.main([]), 0)
        self.assertIn("touched ", out.getvalue())

    def test_a_run_needs_a_broker_that_is_not_the_layout_broker(self) -> None:
        import io
        from unittest import mock

        for argv, said in (
            (["--run"], "needs --broker"),
            (["--run", "--broker", self.qa.mqtt_broker()], "is the layout broker"),
        ):
            err = io.StringIO()
            with (
                mock.patch.object(self.qa, "pub", side_effect=AssertionError("published")),
                mock.patch.object(self.qa, "capture_baseline", side_effect=AssertionError("ran")),
                mock.patch("sys.stderr", err),
            ):
                self.assertEqual(self.qa.main(argv), 2)
            self.assertIn(said, err.getvalue())

    def test_an_alias_of_the_layout_broker_is_refused_before_anything_runs(self) -> None:
        import io
        from unittest import mock

        for broker in ("layout-alias.invalid", self.qa.mqtt_broker().upper()):
            err = io.StringIO()
            with (
                mock.patch.object(self.qa, "capture_baseline", side_effect=AssertionError("ran")),
                mock.patch("sys.stderr", err),
            ):
                self.assertEqual(self.qa.main(["--run", "--broker", broker]), 2)
            self.assertIn("is the layout broker", err.getvalue())

    def test_a_broker_that_does_not_resolve_is_refused(self) -> None:
        import io
        from unittest import mock

        err = io.StringIO()
        with (
            mock.patch.object(self.qa.socket, "getaddrinfo", side_effect=OSError("no such host")),
            mock.patch("sys.stderr", err),
        ):
            self.assertEqual(self.qa.main(RUN), 2)
        self.assertIn("cannot tell whether", err.getvalue())

    def test_one_failed_restore_does_not_stop_the_others(self) -> None:
        import subprocess
        from unittest import mock

        tried = []

        def pub(topic, payload):
            tried.append(topic)
            if topic == "a":
                raise subprocess.CalledProcessError(1, "pub")

        run = self.qa.Run()
        with (
            mock.patch.object(self.qa, "pub", pub),
            mock.patch("sys.stderr", mock.MagicMock()),
        ):
            self.qa.restore_baseline(run, ["a", "b"], {})
        self.assertEqual(tried, ["a", "b"])
        self.assertTrue(any("restore failed" in n for n in run.notes))

    def test_the_baseline_reads_retained_messages_only(self) -> None:
        from unittest import mock

        with mock.patch.object(self.qa, "subscribe", return_value="t/1 ON\n") as sub:
            self.assertEqual(self.qa.capture_baseline(["t/1"]), {"t/1": "ON"})
        self.assertIn("-R", sub.call_args.args)

    def test_the_restore_clears_a_topic_that_had_no_retained_value(self) -> None:
        import io
        from unittest import mock

        import tempfile
        from pathlib import Path

        published: list[tuple[str, str | None]] = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        drives = {"switch:35": sml_qa.Drive("switch:35", "Switch 35", "turnout", "108", None)}
        with (
            mock.patch.object(self.qa, "OUT", Path(tmp.name)),
            mock.patch.object(self.qa, "client", lambda name: f"/bin/{name}"),
            mock.patch.object(self.qa, "load_mast_heads", dict),
            mock.patch.object(self.qa, "load_steps", lambda: ((), drives)),
            mock.patch.object(self.qa, "capture_baseline", return_value={}),
            mock.patch.object(self.qa, "pub", lambda t, p: published.append((t, p))),
            mock.patch.object(self.qa, "jmri_snapshot", dict),
            mock.patch.object(self.qa, "mqtt_heads", dict),
            mock.patch.object(self.qa, "SETTLE", 0),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            self.qa.main(RUN)
        self.assertEqual(published, [("track/turnout/108", None)])

    def test_missing_client_is_a_qa_error(self) -> None:
        from unittest import mock

        with mock.patch.object(self.qa, "CLIENT_DIRS", ("/nonexistent",)):
            with self.assertRaisesRegex(self.qa.QAError, "mosquitto_pub is not in PATH"):
                self.qa.client("mosquitto_pub")

    def test_bad_tables_end_main_with_one_line_and_nothing_driven(self) -> None:
        import io
        from unittest import mock

        err = io.StringIO()
        with (
            mock.patch.object(self.qa, "client", lambda name: f"/bin/{name}"),
            mock.patch.object(self.qa, "load_mast_heads", side_effect=self.qa.QAError("tables.xml head masts x")),
            mock.patch.object(self.qa, "capture_baseline", side_effect=AssertionError("ran")),
            mock.patch("sys.stderr", err),
        ):
            self.assertEqual(self.qa.main(RUN), 2)
        self.assertEqual(err.getvalue(), "run_native_sml_qa: tables.xml head masts x\n")

    def test_an_http_error_falls_back_to_the_heads(self) -> None:
        import http.client
        import io
        from unittest import mock

        with (
            mock.patch.object(self.qa.urllib.request, "urlopen", side_effect=http.client.BadStatusLine("x")),
            mock.patch.object(self.qa, "mqtt_heads", dict),
            mock.patch("sys.stderr", io.StringIO()),
        ):
            self.assertEqual(set(self.qa.jmri_snapshot()), set(self.qa.MAST_HEADS))

    def test_snapshot_names_each_server_that_did_not_answer(self) -> None:
        import io
        import urllib.error
        from unittest import mock

        err = io.StringIO()
        with (
            mock.patch.object(self.qa, "JMRI_JSON", ["http://test.invalid/json"]),
            mock.patch.object(self.qa.urllib.request, "urlopen", side_effect=urllib.error.URLError("refused")),
            mock.patch.object(self.qa, "mqtt_heads", dict),
            mock.patch("sys.stderr", err),
        ):
            snap = self.qa.jmri_snapshot()
        self.assertIn("refused", err.getvalue())
        self.assertIn("no JMRI JSON", err.getvalue())
        self.assertEqual(set(snap), set(self.qa.MAST_HEADS))

    def test_without_jmri_json_no_server_is_asked(self) -> None:
        import io
        from unittest import mock

        with (
            mock.patch.object(self.qa, "JMRI_JSON", []),
            mock.patch.object(self.qa.urllib.request, "urlopen", side_effect=AssertionError("asked")),
            mock.patch.object(self.qa, "mqtt_heads", dict),
            mock.patch("sys.stderr", io.StringIO()),
        ):
            self.assertEqual(set(self.qa.jmri_snapshot()), set(self.qa.MAST_HEADS))

    def test_output_stays_beside_the_script(self) -> None:
        self.assertEqual(self.qa.OUT, SCRIPT.parent)

    def test_aspects_from_heads_use_basic_names(self) -> None:
        cases = [
            (["Green", "Red"], "Clear"),
            (["Yellow", "Red"], "Approach"),
            (["Red", "Green"], "Diverging Clear"),
            (["Red", "Yellow"], "Diverging Approach"),
            (["Red", "Red"], "Stop"),
            (["Green"], "Clear"),
            (["Red"], "Stop"),
            ([None], "Stop"),
        ]
        for colors, aspect in cases:
            self.assertEqual(self.qa.aspect_from_heads(colors), aspect, colors)


class SubscribeExitTest(unittest.TestCase):
    """mosquitto_sub's exit code, with a fake client first and alone on CLIENT_DIRS: it prints nothing to stdout and
    exits with the code a test gives it. No broker is reached and nothing is published (pub is refused)."""

    qa: ClassVar[ModuleType]

    @classmethod
    def setUpClass(cls) -> None:
        cls.qa = load_module()
        cls.qa.MAST_HEADS.update(cls.qa.load_mast_heads())

    def setUp(self) -> None:
        import tempfile
        from unittest import mock

        dns = mock.patch.object(self.qa.socket, "getaddrinfo", fake_dns(self.qa.mqtt_broker()))
        dns.start()
        self.addCleanup(dns.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.fake("mosquitto_pub", 99, "the fake publisher ran")
        for patch in (
            mock.patch.object(self.qa, "CLIENT_DIRS", (str(self.bin),)),
            mock.patch.object(self.qa, "OUT", self.bin / "out"),
            mock.patch.object(self.qa, "SETTLE", 0),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def fake(self, name: str, code: int, stderr: str = "") -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\nprintf '%s' '{stderr}' >&2\nexit {code}\n")
        path.chmod(0o755)

    def test_the_timeout_exit_is_a_normal_end(self) -> None:
        self.fake("mosquitto_sub", 27)
        self.assertEqual(self.qa.capture_baseline(["a/b"]), {})
        self.assertEqual(self.qa.mqtt_heads(), {})

    def test_a_retained_value_is_read_on_exit_zero(self) -> None:
        import subprocess
        from unittest import mock

        self.fake("mosquitto_sub", 0)
        done = subprocess.CompletedProcess([], 0, stdout="a/b ACTIVE\n", stderr="")
        with mock.patch.object(self.qa.subprocess, "run", return_value=done) as run:
            self.assertEqual(self.qa.capture_baseline(["a/b"]), {"a/b": "ACTIVE"})
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index("-t") + 1], "a/b")
        self.assertEqual(argv[argv.index("-C") + 1], "1")

    def test_an_error_exit_is_a_subscribe_error_naming_the_code(self) -> None:
        self.fake("mosquitto_sub", 14, "Error: Connection refused")
        for read in (lambda: self.qa.capture_baseline(["a/b"]), self.qa.mqtt_heads):
            with self.subTest(read=read), self.assertRaises(self.qa.SubscribeError) as ctx:
                read()
            self.assertRegex(str(ctx.exception), r"^mosquitto_sub -h \S+ on \S+ exited 14: Error: Connection refused$")
            self.assertIsInstance(ctx.exception, self.qa.QAError)
        self.fake("mosquitto_sub", 5)
        with self.assertRaisesRegex(self.qa.SubscribeError, "exited 5: nothing on stderr$"):
            self.qa.mqtt_heads()

    def test_a_failed_baseline_ends_main_with_nothing_driven(self) -> None:
        import io
        from unittest import mock

        self.fake("mosquitto_sub", 14, "Error: Connection refused")
        err = io.StringIO()
        with (
            mock.patch.object(self.qa, "pub", side_effect=AssertionError("published")),
            mock.patch.object(self.qa, "run_scenario", side_effect=AssertionError("ran")),
            mock.patch("sys.stdout", io.StringIO()),
            mock.patch("sys.stderr", err),
        ):
            self.assertEqual(self.qa.main(RUN), 2)
        self.assertRegex(
            err.getvalue(),
            r"^run_native_sml_qa: baseline not captured, nothing driven: mosquitto_sub "
            r".* exited 14: Error: Connection refused\n$",
        )
        self.assertFalse((self.bin / "out/native_sml_qa_baseline.json").exists())

    def test_a_failed_read_mid_run_restores_the_baseline_keeps_the_notes_and_ends_main(self) -> None:
        import io
        from unittest import mock

        self.fake("mosquitto_sub", 14, "Error: Connection refused")
        published: list[tuple[str, str]] = []
        with (
            mock.patch.object(self.qa, "capture_baseline", return_value={"track/sensor/1207": "ACTIVE"}),
            mock.patch.object(self.qa, "pub", lambda t, p: published.append((t, p))),
            mock.patch.object(self.qa, "jmri_snapshot", dict),
            mock.patch("sys.stdout", io.StringIO()),
            mock.patch("sys.stderr", io.StringIO()) as err,
        ):
            self.assertEqual(self.qa.main(RUN), 2)
        self.assertIn(("track/sensor/1207", "ACTIVE"), published)
        self.assertIn("exited 14: Error: Connection refused", err.getvalue())
        notes = (self.bin / "out/native_sml_qa_notes.md").read_text()
        self.assertRegex(notes, r"## stopped\nA read failed, so the run stopped here: mosquitto_sub .* exited 14")


if __name__ == "__main__":
    unittest.main()
