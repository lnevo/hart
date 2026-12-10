"""The SML probe's parts that run without JMRI: the request and reply files, the report text and the --probe wiring."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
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
import twin_profile  # noqa: E402
from run_twin import CLOSED, INACTIVE  # noqa: E402
from test_scenarios import DUMP, SENSORS, TURNOUTS, FakeJmri  # noqa: E402

# A reply as jython/sml_probe.py writes it: the pair is not active, one block is read occupied.
REPLY: dict[str, Any] = {
    "source": {"name": "Mast 228RA", "aspect": "Stop", "held": False, "lit": True},
    "dest": {"name": "Mast 224LA", "aspect": "Approach", "held": False, "lit": True},
    "enabled": True,
    "active": False,
    "valid": True,
    "active_destination": None,
    "destinations": [
        {"name": "Mast 224LA", "enabled": True, "active": False},
        {"name": "Mast 224LB", "enabled": True, "active": False},
    ],
    "max_speed": 0.0,
    "facing_block": {
        "name": "Track 227-231",
        "occupancy": 4,
        "sensor": "ILB1107",
        "sensor_state": 4,
        "block_state": 4,
        "sensor_shared_with": ["BS Switch 231"],
    },
    "protecting_block": {"error": "getProtectingBlock: no such getter"},
    "checks": [
        {"kind": "block", "name": "OS Switch 225", "auto": True, "want": 4, "have": 2, "sensor": "ILB1"},
        {"kind": "block", "name": "Track 9", "auto": True, "want": 3, "have": 2},
        {"kind": "turnout", "name": "Switch 225", "auto": True, "want": 4, "have": 4},
        {"kind": "mast", "name": "Mast 224LA", "auto": True, "want": "Approach", "have": "Approach"},
        {"kind": "sensor", "error": "getSensors: boom"},
    ],
}


def answer(folder: Path, reply: dict[str, Any] | str, seen: list[dict[str, Any]]) -> threading.Thread:
    """A stand-in for the Jython script: answers the first request in ``folder`` with ``reply``."""

    def serve() -> None:
        for _ in range(200):
            requests = sorted(folder.glob("request-*.json")) if folder.exists() else []
            if requests:
                seen.append(json.loads(requests[0].read_text("utf-8")))
                text = reply if isinstance(reply, str) else json.dumps(reply)
                # as sml_probe.py does: write a temporary file and rename it, so the prober never reads half a reply
                tmp = folder / (requests[0].name.replace("request-", "reply-") + ".tmp")
                tmp.write_text(text, "utf-8")
                os.replace(tmp, folder / requests[0].name.replace("request-", "reply-"))
                return
            time.sleep(0.01)

    thread = threading.Thread(target=serve)
    thread.start()
    return thread


class ProberTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp()) / "probe"

    def test_request_and_reply(self) -> None:
        seen: list[dict[str, Any]] = []
        thread = answer(self.folder, REPLY, seen)
        got = probe.Prober(self.folder, 5.0, 0.01).ask("IF$vsm:228RA", "Mast 224LA")
        thread.join()
        self.assertEqual(seen, [{"source": "IF$vsm:228RA", "dest": "Mast 224LA"}])
        self.assertEqual(got, REPLY)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["reply-0001.json", "request-0001.json"])

    def test_no_reply_or_a_bad_one_is_an_error_entry_not_a_failure(self) -> None:
        self.assertIn("no probe reply", probe.Prober(self.folder, 0.05, 0.01).ask("A", "B")["error"])
        other = self.folder.parent / "other"
        thread = answer(other, "[1]", [])
        self.assertIn("not an object", probe.Prober(other, 5.0, 0.01).ask("A", "B")["error"])
        thread.join()
        stopped = self.folder.parent / "stopped"
        stopped.mkdir()
        (stopped / probe.SERVE_ERROR).write_text("listdir failed\n", "utf-8")
        self.assertEqual(
            probe.Prober(stopped, 5.0, 0.01).ask("A", "B"), {"error": "the probe script stopped: listdir failed"}
        )

    def test_a_reply_without_the_probe_shape_is_a_named_error(self) -> None:
        """check_reply: a reply probe_text cannot read is a ProbeError naming the file, never passed on."""
        broken = [
            ({"enabled": True}, "reply-1.json is not a probe reply: it has no source, dest, active"),
            ({"error": 3}, "reply-1.json: its error is not text"),
            (dict(REPLY, dest="Mast 224LA"), "reply-1.json: dest is not a mast object"),
            (dict(REPLY, checks={"kind": "block"}), "reply-1.json: checks is not a list of objects"),
            (dict(REPLY, destinations=["Mast 224LB"]), "reply-1.json: destinations is not a list of objects"),
            (dict(REPLY, checks=[{"name": "OS Switch 225", "want": 4}]), "reply-1.json: check 1 has no kind"),
            (dict(REPLY, checks=[{"kind": "block", "have": 2}]), "check 1 has no kind, or neither a want"),
        ]
        for data, needle in broken:
            with self.subTest(needle=needle), self.assertRaisesRegex(probe.ProbeError, needle):
                probe.check_reply("reply-1.json", data)
        self.assertTrue(issubclass(probe.ProbeError, run_twin.TwinError))
        self.assertIs(probe.check_reply("r", REPLY), REPLY)
        self.assertEqual(
            probe.check_reply("r", {"error": "no signal mast named X"}), {"error": "no signal mast named X"}
        )

    def test_a_malformed_reply_becomes_the_pairs_error_entry(self) -> None:
        thread = answer(self.folder, json.dumps({"checks": []}), [])
        prober = probe.Prober(self.folder, 5.0, 0.01)
        got = prober.ask("A", "B")
        thread.join()
        self.assertEqual(
            got,
            {
                "error": "reply-0001.json is not a probe reply: it has no source, dest, enabled, "
                "active, valid, destinations"
            },
        )
        self.assertIsNone(prober.down)  # the script answered: later pairs are still asked
        self.assertIn(
            "probe error: reply-0001.json is not a probe reply",
            probe.probe_text([probe.entry("A -> B", "fail", "Stop", got)]),
        )

    def test_after_one_timeout_later_requests_do_not_wait(self) -> None:
        prober = probe.Prober(self.folder, 0.05, 0.01)
        self.assertIn("no probe reply", prober.ask("A", "B")["error"])
        t0 = time.monotonic()
        self.assertEqual(prober.ask("C", "D"), {"error": "probe skipped: no probe reply in 0 s (reply-0001.json)"})
        self.assertLess(time.monotonic() - t0, 0.04)
        self.assertFalse((self.folder / "request-0002.json").exists())

    def test_an_unusable_folder_is_an_error_entry_not_a_failure(self) -> None:
        self.folder.parent.mkdir(parents=True, exist_ok=True)
        self.folder.write_text("a file where the folder should be", "utf-8")
        prober = probe.Prober(self.folder, 5.0, 0.01)
        self.assertIn("cannot use the probe folder", prober.ask("A", "B")["error"])
        self.assertIn("probe skipped: cannot use", prober.ask("A", "B")["error"])

    def test_probe_wait_must_be_positive(self) -> None:
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            scenarios.main(["--scratch", str(self.folder.parent / "x"), "--probe", "--probe-wait", "0"])


class TextTest(unittest.TestCase):
    def test_unsatisfied_follows_the_sml_check(self) -> None:
        bad = probe.unsatisfied(REPLY)
        self.assertEqual([(c["kind"], c.get("name")) for c in bad], [("block", "OS Switch 225"), ("sensor", None)])

    def test_probe_text(self) -> None:
        text = probe.probe_text(
            [
                probe.entry("Mast 228RA -> Mast 224LA", "fail", "Stop", REPLY),
                probe.entry("Mast 228RB -> Mast 224LA", "pass", "Clear", {"error": "no reply"}),
            ]
        )
        self.assertEqual(text.splitlines()[0], "SML probe: 2 clear cases")
        for line in (
            "Mast 228RA -> Mast 224LA: clear fail, saw Stop",
            "  SML: enabled yes, active no, valid yes; active destination none; max speed 0.0",
            "  destinations: Mast 224LA (enabled yes, active no), Mast 224LB (enabled yes, active no)",
            "  source Mast 228RA: Stop (held no, lit yes); destination Mast 224LA: Approach (held no, lit yes)",
            "  facing block Track 227-231: occupancy inactive, sensor ILB1107 inactive, block unoccupied; "
            "sensor shared with BS Switch 231",
            "  protecting block: getProtectingBlock: no such getter",
            "  not satisfied (2 of 5):",
            "    block OS Switch 225 (auto) wants unoccupied, has occupied [sensor ILB1]",
            "    sensor ?: getSensors: boom",
            "  probe error: no reply",
        ):
            self.assertIn(line + "\n", text)
        satisfied = dict(REPLY, checks=REPLY["checks"][1:4])
        self.assertIn(
            "every required state is satisfied (3)", probe.probe_text([probe.entry("p", "pass", "Clear", satisfied)])
        )


class WiringTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def test_scripts_and_profile(self) -> None:
        self.assertEqual(scenarios.scripts(False), (twin_profile.SML_DUMP_SCRIPT,))
        self.assertEqual(scenarios.scripts(True), (twin_profile.SML_DUMP_SCRIPT, twin_profile.SML_PROBE_SCRIPT))
        self.assertTrue(twin_profile.SML_PROBE_SCRIPT.is_file())
        tables = self.tmp / "tables.xml"
        tables.write_text("<layout-config/>", encoding="utf-8")
        twin = twin_profile.write_profile(self.tmp / "jmri", tables, 22057, scenarios.scripts(True))
        twin_profile.check_profile(twin)
        xml = (twin.profile / "profile/profile.xml").read_text("utf-8")
        self.assertLess(xml.index("sml_dump.py"), xml.index("sml_probe.py"))
        self.assertLess(xml.index("sml_probe.py"), xml.index("JsonServerAction"))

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

    def test_reports_with_and_without_the_probe(self) -> None:
        report = {
            "pairs": scenarios.pair_counts(set(), set(), set()),
            "start_to_ready_s": 1,
            "dump_s": 2,
            "cases_s": 3,
            "stop": "stopped",
            "smoke": False,
            "logic_delay_ms": 100,
            "counts": {},
            "results": [],
        }
        plain = self.tmp / "plain"
        plain.mkdir()
        scenarios.write_report(plain, dict(report), [])
        self.assertEqual(sorted(p.name for p in plain.iterdir()), ["scenarios.json", "scenarios.txt"])
        probed = self.tmp / "probed"
        probed.mkdir()
        entries = [probe.entry("Mast A -> Mast B", "pass", "Clear", REPLY)]
        scenarios.write_report(probed, dict(report, probe=entries), [])
        self.assertEqual(
            sorted(p.name for p in probed.iterdir()), ["probe.json", "probe.txt", "scenarios.json", "scenarios.txt"]
        )
        self.assertEqual((probed / "scenarios.json").read_text("utf-8"), (plain / "scenarios.json").read_text("utf-8"))
        self.assertEqual(json.loads((probed / "probe.json").read_text("utf-8")), entries)

    def test_main_passes_the_option(self) -> None:
        seen: list[Any] = []
        report = {
            "pairs": scenarios.pair_counts(set(), set(), set()),
            "start_to_ready_s": 1,
            "dump_s": 2,
            "cases_s": 3,
            "stop": "stopped",
            "smoke": False,
            "logic_delay_ms": 100,
            "counts": {},
            "results": [],
        }

        def fake_run(args: Any) -> tuple[dict[str, Any], list[Any]]:
            seen.append((args.probe, args.probe_wait, args.only))
            return dict(report, **({"probe": []} if args.probe else {})), []

        with mock.patch.object(scenarios, "run", fake_run), mock.patch("builtins.print"):
            self.assertEqual(scenarios.main(["--scratch", str(self.tmp / "a"), "--only", "Mast 228RA"]), 0)
            self.assertEqual(
                scenarios.main(
                    ["--scratch", str(self.tmp / "b"), "--only", "Mast 228RA", "--probe", "--probe-wait", "5"]
                ),
                0,
            )
        self.assertEqual(seen, [(False, 15.0, ["Mast 228RA"]), (True, 5.0, ["Mast 228RA"])])
        self.assertFalse((self.tmp / "a/probe.txt").exists())
        self.assertTrue((self.tmp / "b/probe.txt").exists())


if __name__ == "__main__":
    unittest.main()
