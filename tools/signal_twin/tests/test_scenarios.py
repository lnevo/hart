from __future__ import annotations

import json
import subprocess
import sys
import tempfile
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
from run_twin import ACTIVE, CLOSED, INACTIVE, THROWN  # noqa: E402
from twin_tables import TwinError  # noqa: E402


def block(name: str, sensor: str | None, state: int = INACTIVE) -> dict[str, Any]:
    return {"name": name, "system": "IB" + name, "auto": True, "state": state, "sensor": sensor}


def point(name: str, state: int) -> dict[str, Any]:
    return {"name": name, "system": name, "auto": True, "state": state}


def raw_pair(src: str, dest: str, blocks: list[dict[str, Any]], turnouts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "source": src,
        "source_system": "SYS " + src,
        "dest": dest,
        "enabled": True,
        "use_layout_editor": True,
        "blocks": blocks,
        "turnouts": turnouts,
        "sensors": [],
        "masts": [{"name": "Mast X", "state": "Stop"}],
    }


# Mast A has two routes through turnout IT1 (closed to B, thrown to C); mast D has one route with no turnout.
DUMP = [
    raw_pair("Mast A", "Mast B", [block("K1", "IS1"), block("K2", "IS2")], [point("IT1", CLOSED)]),
    raw_pair("Mast A", "Mast C", [block("K1", "IS1"), block("K3", "IS3")], [point("IT1", THROWN)]),
    raw_pair("Mast D", "Mast E", [block("K4", "IS4")], []),
]
SENSORS = ["IS1", "IS2", "IS3", "IS4"]
TURNOUTS = ["IT1", "IT2"]


class FakeJmri:
    """A JSON client whose masts follow the pairs: a proceed aspect when a route of the source is lined and clear.
    ``ignored`` blocks are left out of the logic, as a broken table would be."""

    def __init__(self, pairs: list[scenarios.Pair], ignored: frozenset[str] = frozenset()) -> None:
        self.pairs, self.ignored = pairs, ignored
        self.state: dict[tuple[str, str], int] = {}
        self.posts: list[tuple[str, str, int]] = []

    def aspect(self, mast: str) -> str:
        for p in self.pairs:
            if p.source_system != mast:
                continue
            lined = all(self.state.get(("turnout", t.system)) == t.state for t in p.turnouts)
            clear = all(
                self.state.get(("sensor", b.sensor or "")) == b.state for b in p.blocks if b.sensor not in self.ignored
            )
            if lined and clear:
                return "Clear"
        return "Stop"

    def request(self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any) -> dict[str, Any]:
        if method == "post":
            self.state[(kind, name)] = data["state"]
            self.posts.append((kind, name, data["state"]))
            return {"name": name, "state": data["state"]}
        if kind == "signalMast":
            return {"name": name, "aspect": self.aspect(name)}
        return {"name": name, "state": self.state.get((kind, name))}


def run_fake(ignored: frozenset[str] = frozenset()) -> list[scenarios.CaseResult]:
    pairs = scenarios.parse_dump(DUMP)
    fake = FakeJmri(pairs, ignored)
    setter = run_twin.DeviceSetter(fake, {"IT1": run_twin.Feedback("IS9R", "IS9N"), "IT2": None})  # type: ignore[arg-type]
    setter.set_all_known(SENSORS)
    cases = scenarios.plan_cases(pairs, SENSORS, TURNOUTS)
    return scenarios.run_cases(fake, setter, cases, wait=0.05, settle=run_twin.NO_SETTLE)  # type: ignore[arg-type]


class PlanTest(unittest.TestCase):
    def test_parse_keeps_problems_and_states(self) -> None:
        bad = raw_pair("Mast F", "Mast G", [block("K5", None), {"name": "K6", "error": "boom"}], [])
        pairs = scenarios.parse_dump(DUMP + [bad])
        self.assertEqual(pairs[0].turnouts[0].state, CLOSED)
        self.assertEqual(pairs[0].masts, (("Mast X", "Stop"),))
        self.assertEqual(
            pairs[3].problems,
            ("block K5 has no occupancy sensor", "block K6: boom", "JMRI resolved no protected block"),
        )

    def test_an_unreadable_mast_or_an_unsettable_state_fails_only_its_pair(self) -> None:
        bad = raw_pair("Mast F", "Mast G", [block("K5", "IS5")], [point("IT9", 0)])
        bad["masts"] = [{"error": "getAutoMasts: boom"}]
        pairs = scenarios.parse_dump(DUMP + [bad])
        self.assertEqual(len(pairs), 4)
        self.assertEqual(pairs[3].masts, ())
        self.assertIn("mast: getAutoMasts: boom", pairs[3].problems)
        self.assertTrue(any("IT9" in p and "required state 0" in p for p in pairs[3].problems))
        self.assertEqual(pairs[0].problems, ())

    def test_an_unreadable_tables_file_is_a_twin_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            args = scenarios.argparse.Namespace(jmri_home=None, tables=Path(tmp) / "missing.xml")
            with mock.patch.object(scenarios, "check_basic_aspects"):
                with self.assertRaisesRegex(TwinError, "cannot read"):
                    scenarios.run(args)

    def test_malformed_dump_is_a_twin_error(self) -> None:
        with self.assertRaises(TwinError):
            scenarios.parse_dump([{"source": "Mast A"}])
        with self.assertRaises(TwinError):
            scenarios.parse_dump({"pairs": []})  # type: ignore[arg-type]

    def test_cases_per_pair(self) -> None:
        cases = scenarios.plan_cases(scenarios.parse_dump(DUMP), SENSORS, TURNOUTS)
        got = [(c.pair.dest, c.kind, c.expect, c.blocks, c.turnout) for c in cases]
        self.assertEqual(
            got,
            [
                ("Mast B", "clear", "proceed", (), None),
                ("Mast B", "occupied", "stop", ("K1",), None),
                ("Mast B", "occupied", "stop", ("K2",), None),
                ("Mast B", "conflict", "skip", (), None),
                ("Mast C", "clear", "proceed", (), None),
                ("Mast C", "occupied", "stop", ("K1",), None),
                ("Mast C", "occupied", "stop", ("K3",), None),
                ("Mast C", "conflict", "skip", (), None),
                ("Mast E", "clear", "proceed", (), None),
                ("Mast E", "occupied", "stop", ("K4",), None),
                ("Mast E", "conflict", "skip", (), None),
            ],
        )
        self.assertEqual([c.sensor for c in cases if c.kind == "occupied"], ["IS1", "IS2", "IS1", "IS3", "IS4"])
        self.assertIn("lines another route", cases[3].note)
        self.assertEqual(cases[0].turnouts, {"IT1": CLOSED, "IT2": CLOSED})
        self.assertEqual(cases[4].turnouts, {"IT1": THROWN, "IT2": CLOSED})

    def test_blocks_on_one_sensor_are_one_occupied_case(self) -> None:
        one = [
            raw_pair(
                "Mast A",
                "Mast B",
                [block("K1", "IS1"), block("K2", "IS2"), block("K5", "IS1"), block("K6", "IS2", ACTIVE)],
                [],
            )
        ]
        occupied = [c for c in scenarios.plan_cases(scenarios.parse_dump(one), SENSORS, []) if c.kind == "occupied"]
        self.assertEqual([(c.sensor, c.blocks) for c in occupied], [("IS1", ("K1", "K5")), ("IS2", ("K2",))])
        self.assertEqual(occupied[0].sensors["IS1"], ACTIVE)
        row = scenarios.result_json(scenarios.CaseResult(occupied[0], "fail", "Clear", 1.0, "Clear"))
        self.assertEqual((row["occupied_blocks"], row["sensor"]), (["K1", "K5"], "IS1"))

    def test_smoke_keeps_one_occupied_case_per_sensor(self) -> None:
        cases = scenarios.plan_cases(scenarios.parse_dump(DUMP), SENSORS, TURNOUTS)
        smoke = scenarios.smoke_cases(cases)
        self.assertEqual([c for c in smoke if c.kind != "occupied"], [c for c in cases if c.kind != "occupied"])
        self.assertEqual(
            [(c.pair.dest, c.sensor) for c in smoke if c.kind == "occupied"],
            [("Mast B", "IS1"), ("Mast B", "IS2"), ("Mast C", "IS3"), ("Mast E", "IS4")],
        )

    def test_conflict_flips_a_turnout_no_other_route_needs(self) -> None:
        one = [raw_pair("Mast A", "Mast B", [block("K1", "IS1")], [point("IT1", CLOSED), point("IT2", THROWN)])]
        cases = scenarios.plan_cases(scenarios.parse_dump(one), SENSORS, TURNOUTS)
        conflict = cases[-1]
        self.assertEqual((conflict.kind, conflict.expect, conflict.turnout), ("conflict", "stop", "IT1"))
        self.assertEqual(conflict.turnouts, {"IT1": THROWN, "IT2": THROWN})


class RunTest(unittest.TestCase):
    def test_all_pass_on_a_faithful_logic(self) -> None:
        results = run_fake()
        self.assertEqual({r.status for r in results if r.case.expect != "skip"}, {"pass"})
        self.assertEqual(
            scenarios.counts(results), {"clear": {"pass": 3}, "conflict": {"skip": 3}, "occupied": {"pass": 5}}
        )

    def test_a_block_the_logic_ignores_fails_its_case(self) -> None:
        results = run_fake(frozenset({"IS2"}))
        failed = [(r.case.pair.label, r.case.blocks, r.aspect) for r in results if r.status == "fail"]
        self.assertEqual(failed, [("Mast A -> Mast B", ("K2",), "Clear")])
        report = {
            "pairs": scenarios.pair_counts({("Mast A", "Mast B")}, set(), {("Mast A", "Mast B")}),
            "start_to_ready_s": 1,
            "dump_s": 2,
            "cases_s": 3,
            "stop": "stopped",
            "smoke": True,
            "logic_delay_ms": 100,
            "counts": {},
        }
        text = scenarios.summary_text(report, results)
        self.assertIn("FAIL Mast A -> Mast B occupied block K2: expected stop, saw Clear", text)
        self.assertIn("stored not discovered: Mast A -> Mast B", text)
        self.assertIn("smoke run, SML logic delay 100 ms in the twin copy", text)

    def test_unresolved_pair_fails(self) -> None:
        bad = scenarios.parse_dump([raw_pair("Mast F", "Mast G", [], [])])
        cases = scenarios.plan_cases(bad, [], [])
        results = scenarios.run_cases(FakeJmri(bad), None, cases, 0.1, run_twin.NO_SETTLE)  # type: ignore[arg-type]
        self.assertEqual([(r.case.kind, r.status) for r in results], [("resolve", "fail")])

    def test_each_case_sleeps_the_settle_of_its_change(self) -> None:
        pairs = scenarios.parse_dump([raw_pair("Mast A", "Mast B", [block("K1", "IS1")], [point("IT1", CLOSED)])])
        fake = FakeJmri(pairs)
        setter = run_twin.DeviceSetter(fake, {"IT1": None})  # type: ignore[arg-type]
        cases = scenarios.plan_cases(pairs, ["IS1"], ["IT1"])
        pauses: list[run_twin.Pause] = []

        def record(client: Any, mast: str, want: Any, wait: float, pause: run_twin.Pause) -> tuple[str, bool]:
            pauses.append(pause)
            aspect = fake.aspect(mast)
            return aspect, want(aspect)

        with mock.patch.object(scenarios, "await_aspect", record):
            results = scenarios.run_cases(fake, setter, cases, 8.0, run_twin.settle_times(100))  # type: ignore[arg-type]
        self.assertEqual(
            [(r.case.kind, r.status) for r in results], [("clear", "pass"), ("occupied", "pass"), ("conflict", "pass")]
        )
        into, out, hold = 0.15, 0.05, 0.3
        self.assertEqual(pauses, [(into, hold), (into, 0.0), (into, 0.0), (out, 0.0)])

    def test_a_logic_delay_of_0_is_refused_since_the_hold_follows_it(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            scenarios.main(["--scratch", str(tmp / "a"), "--logic-delay", "0"])
        self.assertFalse((tmp / "a").exists())

    def test_a_failed_case_exits_1(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        results = run_fake(frozenset({"IS2"}))
        report = {
            "pairs": scenarios.pair_counts(set(), set(), set()),
            "start_to_ready_s": 1,
            "dump_s": 2,
            "cases_s": 3,
            "stop": "stopped",
            "smoke": False,
            "logic_delay_ms": 100,
            "counts": scenarios.counts(results),
            "results": [scenarios.result_json(r) for r in results],
        }
        with mock.patch.object(scenarios, "run", lambda args: (dict(report), results)), mock.patch("builtins.print"):
            self.assertEqual(scenarios.main(["--scratch", str(tmp / "a")]), 1)
            passed = [r for r in results if r.status != "fail"]
            with mock.patch.object(scenarios, "run", lambda args: (dict(report), passed)):
                self.assertEqual(scenarios.main(["--scratch", str(tmp / "b")]), 0)


class SetterTest(unittest.TestCase):
    def test_posts_only_changes_and_sets_feedback(self) -> None:
        fake = FakeJmri([])
        setter = run_twin.DeviceSetter(fake, {"IT1": run_twin.Feedback("IS9R", "IS9N")})  # type: ignore[arg-type]
        setter.turnout("IT1", THROWN)
        setter.turnout("IT1", THROWN)
        self.assertEqual(
            fake.posts, [("sensor", "IS9R", ACTIVE), ("sensor", "IS9N", INACTIVE), ("turnout", "IT1", THROWN)]
        )
        with self.assertRaises(TwinError):
            setter.turnout("IT7", CLOSED)
        with self.assertRaises(TwinError):
            setter.sensor("IS1", 3)

    def test_a_turnout_moved_after_its_post_is_posted_again(self) -> None:
        """The tables' start-up LogixNG sets turnout start positions; run after ``set_all_known`` it left 227 and
        229 thrown while the setter thought them closed (probe 2026-11-29). The read-back finds and fixes that."""
        fake = FakeJmri([])
        setter = run_twin.DeviceSetter(fake, {"IT1": run_twin.Feedback("IS9R", "IS9N"), "IT2": None})  # type: ignore[arg-type]
        setter.settle = 0.0
        setter.set_all_known([])
        fake.state[("turnout", "IT2")] = THROWN  # the start-up LogixNG, after the twin
        fake.state[("sensor", "IS9R")], fake.state[("sensor", "IS9N")] = ACTIVE, INACTIVE
        fake.state[("turnout", "IT1")] = THROWN
        fake.posts.clear()
        setter.apply({}, {"IT1": CLOSED, "IT2": CLOSED})
        self.assertEqual(
            fake.posts,
            [
                ("sensor", "IS9R", INACTIVE),
                ("sensor", "IS9N", ACTIVE),
                ("turnout", "IT1", CLOSED),
                ("turnout", "IT2", CLOSED),
            ],
        )
        self.assertEqual((fake.state[("turnout", "IT1")], fake.state[("turnout", "IT2")]), (CLOSED, CLOSED))
        fake.posts.clear()
        setter.apply({}, {"IT1": CLOSED, "IT2": CLOSED})  # all true now: nothing posted
        self.assertEqual(fake.posts, [])

    def test_a_turnout_that_jmri_keeps_moving_is_refused_by_name(self) -> None:
        class Stubborn(FakeJmri):
            def request(
                self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any
            ) -> dict[str, Any]:
                reply = super().request(kind, name, method, wait, **data)
                self.state[("turnout", "IT2")] = THROWN  # an outside actor that always wins
                return reply

        fake = Stubborn([])
        setter = run_twin.DeviceSetter(fake, {"IT2": None})  # type: ignore[arg-type]
        setter.settle = 0.0
        with self.assertRaisesRegex(TwinError, "after 3 posts: IT2 wanted CLOSED, JMRI shows 4"):
            setter.apply({}, {"IT2": CLOSED})
        self.assertEqual([p for p in fake.posts if p[1] == "IT2"], [("turnout", "IT2", CLOSED)] * 4)

    def test_a_sensor_reply_without_the_state_set_is_refused(self) -> None:
        class Deaf(FakeJmri):
            def request(
                self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any
            ) -> dict[str, Any]:
                reply = super().request(kind, name, method, wait, **data)
                return {**reply, "state": INACTIVE} if kind == "sensor" else reply  # never goes ACTIVE

        fake = Deaf([])
        setter = run_twin.DeviceSetter(fake, {})  # type: ignore[arg-type]
        setter.sensor("IS1", INACTIVE)
        with self.assertRaisesRegex(TwinError, f"sensor IS1 reads {INACTIVE} after it was set to {ACTIVE}"):
            setter.sensor("IS1", ACTIVE)
        self.assertEqual(setter.sensors, {"IS1": INACTIVE})  # the refused state is not remembered
        with self.assertRaisesRegex(TwinError, "sensor IS9R reads"):  # a feedback sensor too
            run_twin.DeviceSetter(fake, {"IT1": run_twin.Feedback("IS9R", "IS9N")}).turnout(  # type: ignore[arg-type]
                "IT1", THROWN
            )

    def test_all_block_sensors_by_system_name(self) -> None:
        root = ET.fromstring(
            "<layout><sensors><sensor><systemName>IS1</systemName><userName>BS A</userName></sensor>"
            "<sensor><systemName>IS2</systemName></sensor></sensors>"
            "<layoutblock occupancysensor='BS A'/><layoutblock occupancysensor='IS2'/>"
            "<layoutblock occupancysensor='IS1'/><layoutblock occupancysensor=''/><layoutblock/></layout>"
        )
        self.assertEqual(run_twin.all_block_sensors(root), ["IS1", "IS2"])
        root.append(ET.fromstring("<layoutblock occupancysensor='BS Gone'/>"))
        with self.assertRaisesRegex(TwinError, "no sensor named 'BS Gone'"):
            run_twin.all_block_sensors(root)

    def test_feedback_modes(self) -> None:
        root = ET.fromstring(
            "<l><sensors><sensor><systemName>IS1</systemName><userName>FB R</userName></sensor>"
            "<sensor><systemName>IS2</systemName></sensor></sensors><turnouts>"
            '<turnout feedback="TWOSENSOR" sensor1="FB R" sensor2="IS2"><systemName>IT1</systemName>'
            '</turnout><turnout feedback="DIRECT"><systemName>IT2</systemName></turnout></turnouts></l>'
        )
        names = run_twin.Names(root)
        self.assertEqual(run_twin.turnout_feedback(root, names), {"IT1": run_twin.Feedback("IS1", "IS2"), "IT2": None})
        one = ET.fromstring('<l><turnout feedback="ONESENSOR" sensor1="IS1"><systemName>IT3</systemName></turnout></l>')
        with self.assertRaises(TwinError):
            run_twin.turnout_feedback(one, names)
        with self.assertRaises(TwinError):
            names.system("sensor", "nope")

    def test_await_aspect_hold_and_timeout(self) -> None:
        client = mock.Mock()
        client.request.return_value = {"aspect": "Stop"}
        now = [0.0]  # why: a clock that only sleep() moves, so neither the hold nor the timeout is waited out
        clock = mock.Mock(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        with mock.patch.object(run_twin, "time", clock):
            aspect, ok = run_twin.await_aspect(
                client, "M", lambda a: a == "Stop", wait=2.0, pause=run_twin.Pause(hold=0.3)
            )
            self.assertEqual((aspect, ok), ("Stop", True))
            self.assertGreater(client.request.call_count, 1)  # the hold kept it polling
            aspect, ok = run_twin.await_aspect(client, "M", lambda a: a == "Clear", wait=0.3)
            self.assertEqual((aspect, ok), ("Stop", False))

    def test_await_aspect_reads_nothing_before_the_settle_time(self) -> None:
        client = mock.Mock()
        client.request.return_value = {"aspect": "Stop"}
        with mock.patch.object(run_twin.time, "sleep") as sleep:
            aspect, ok = run_twin.await_aspect(client, "M", lambda a: a == "Stop", 8.0, run_twin.Pause(0.15))
        self.assertEqual((aspect, ok, client.request.call_count), ("Stop", True, 1))
        self.assertEqual(sleep.call_args_list[0].args, (0.15,))

    def test_settle_times_follow_the_logic_delay(self) -> None:
        self.assertEqual(run_twin.settle_times(500), (0.75, 0.25, 1.5))
        self.assertEqual(run_twin.settle_times(100), (0.15, 0.05, 0.3))


class InputsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def test_basic_aspects_checked(self) -> None:
        xml = self.tmp / "xml/signals/basic/aspects.xml"
        xml.parent.mkdir(parents=True)
        names = "".join(f"<aspect><name>{a}</name></aspect>" for a in sorted(scenarios.BASIC_ASPECTS))
        xml.write_text(f"<aspecttable><name>Basic</name><aspects>{names}</aspects></aspecttable>", encoding="utf-8")
        scenarios.check_basic_aspects(self.tmp)
        xml.write_text("<aspecttable><aspects><aspect><name>Clear</name></aspect></aspects></aspecttable>", "utf-8")
        with self.assertRaises(TwinError):
            scenarios.check_basic_aspects(self.tmp)
        with self.assertRaises(TwinError):
            scenarios.check_basic_aspects(self.tmp / "missing")

    def test_read_dump_waits_and_reports_errors(self) -> None:
        proc = mock.Mock(spec=subprocess.Popen)
        proc.poll.return_value = None
        (self.tmp / "sml_dump.json").write_text(json.dumps(DUMP), encoding="utf-8")
        self.assertEqual(len(scenarios.read_dump(self.tmp, proc, 1.0)), 3)
        (self.tmp / "sml_dump.json").unlink()
        (self.tmp / "sml_dump.error").write_text("routing did not settle\n", encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "routing did not settle"):
            scenarios.read_dump(self.tmp, proc, 1.0)
        (self.tmp / "sml_dump.error").unlink()
        proc.poll.return_value = 1
        with self.assertRaisesRegex(TwinError, "exited"):
            scenarios.read_dump(self.tmp, proc, 1.0)

    def test_sml_pairs(self) -> None:
        root = ET.fromstring(
            '<x><signalmastlogic source="A"><destinationMast destination="B"/>'
            '<destinationMast destination="C"/></signalmastlogic></x>'
        )
        self.assertEqual(scenarios.sml_pairs(root), {("A", "B"), ("A", "C")})

    def test_profile_runs_only_the_twin_scripts(self) -> None:
        tables = self.tmp / "tables.xml"
        tables.write_text("<layout-config/>", encoding="utf-8")
        twin = twin_profile.write_profile(self.tmp / "jmri", tables, 22057, (twin_profile.SML_DUMP_SCRIPT,))
        twin_profile.check_profile(twin)
        xml = (twin.profile / "profile/profile.xml").read_text("utf-8")
        self.assertLess(xml.index("tables.xml"), xml.index("sml_dump.py"))
        self.assertLess(xml.index("sml_dump.py"), xml.index("JsonServerAction"))
        with self.assertRaises(TwinError):
            twin_profile.write_profile(self.tmp / "other", tables, 22057, (tables,))
        (twin.profile / "profile/profile.xml").write_text(
            xml.replace(str(twin_profile.SML_DUMP_SCRIPT), str(self.tmp / "evil.py")), "utf-8"
        )
        with self.assertRaisesRegex(TwinError, "evil.py"):
            twin_profile.check_profile(twin)


class SharedFeedbackTest(unittest.TestCase):
    """Two turnouts on one feedback pair (``DCC Switch 3`` and ``Switch 3`` in the tables) are one set of points."""

    FB = {
        "IT:DCC3": run_twin.Feedback("IS:FB3R", "IS:FB3N"),
        "IT:SW3": run_twin.Feedback("IS:FB3R", "IS:FB3N"),
        "IT:SW5": run_twin.Feedback("IS:FB5R", "IS:FB5N"),
        "IT:SW7": None,
    }

    def test_the_twin_of_a_route_turnout_follows_it_so_the_feedback_posts_agree(self) -> None:
        shared = run_twin.shared_feedback(self.FB)
        self.assertEqual(shared, {"IT:DCC3": ("IT:SW3",), "IT:SW3": ("IT:DCC3",)})
        pair = scenarios.Pair(
            "Mast A", "IF$A", "Mast B", True, (), (scenarios.Item("Switch 3", "IT:SW3", THROWN, False),), (), (), ()
        )
        _, points = scenarios.clear_state(pair, [], sorted(self.FB), shared)
        self.assertEqual(points, {"IT:DCC3": THROWN, "IT:SW3": THROWN, "IT:SW5": CLOSED, "IT:SW7": CLOSED})
        client = FakeJmri([])
        run_twin.DeviceSetter(client, self.FB).apply({}, points)  # type: ignore[arg-type]
        posted = {name: state for _, name, state in client.posts}
        self.assertEqual((posted["IS:FB3R"], posted["IS:FB3N"]), (ACTIVE, INACTIVE))  # Switch 3 known THROWN

    def test_a_conflict_flips_the_twin_too(self) -> None:
        shared = run_twin.shared_feedback(self.FB)
        pair = scenarios.Pair(
            "Mast A", "IF$A", "Mast B", True, (), (scenarios.Item("Switch 3", "IT:SW3", THROWN, False),), (), (), ()
        )
        conflict = [c for c in scenarios.plan_cases([pair], [], sorted(self.FB), shared) if c.kind == "conflict"]
        self.assertEqual((conflict[0].turnouts["IT:SW3"], conflict[0].turnouts["IT:DCC3"]), (CLOSED, CLOSED))


if __name__ == "__main__":
    unittest.main()
