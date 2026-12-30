from __future__ import annotations

import io
import json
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
import train  # noqa: E402
from twin_tables import TwinError, paths  # noqa: E402

TABLES = """<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <sensors>
    <sensor><systemName>IS1</systemName><userName>BS A</userName></sensor>
    <sensor><systemName>IS2</systemName><userName>BS OS1</userName></sensor>
    <sensor><systemName>IS3</systemName></sensor>
    <sensor><systemName>IS4</systemName></sensor>
    <sensor><systemName>IS5</systemName></sensor>
    <sensor><systemName>IS:FB:T</systemName><userName>FB thrown</userName></sensor>
    <sensor><systemName>IS:FB:C</systemName><userName>FB closed</userName></sensor>
  </sensors>
  <turnouts>
    <turnout feedback="DIRECT"><systemName>IT1</systemName><userName>Switch 1</userName></turnout>
    <turnout feedback="TWOSENSOR" sensor1="FB thrown" sensor2="FB closed"><systemName>IT2</systemName>
      <userName>Switch 2</userName></turnout>
    <turnout feedback="TWOSENSOR" sensor1="IS:FB:T" sensor2="IS:FB:C"><systemName>IT4</systemName>
      <userName>DCC Switch 2</userName></turnout>
  </turnouts>
  <layoutblocks>
    <layoutblock occupancysensor="BS A"><systemName>ILB1</systemName><userName>A</userName></layoutblock>
    <layoutblock occupancysensor="BS OS1"><systemName>ILB2</systemName><userName>OS1</userName></layoutblock>
    <layoutblock occupancysensor="IS3"><systemName>ILB3</systemName><userName>B</userName></layoutblock>
    <layoutblock occupancysensor="IS4"><systemName>ILB4</systemName><userName>C</userName></layoutblock>
    <layoutblock><systemName>ILB5</systemName><userName>Dark</userName></layoutblock>
  </layoutblocks>
  <signalmasts>
    <signalmast><systemName>IF$1</systemName><userName>Mast 1</userName></signalmast>
    <signalmast><systemName>IF$2</systemName><userName>Mast 2</userName></signalmast>
    <signalmast><systemName>IF$3</systemName><userName>Mast 3</userName></signalmast>
  </signalmasts>
  <signalmastlogics>
    <signalmastlogic><sourceSignalMast>Mast 1</sourceSignalMast>
      <destinationMast><destinationSignalMast>Mast 2</destinationSignalMast></destinationMast></signalmastlogic>
    <signalmastlogic><sourceSignalMast>Mast 2</sourceSignalMast>
      <destinationMast><destinationSignalMast>Mast 3</destinationSignalMast></destinationMast></signalmastlogic>
  </signalmastlogics>
  <LayoutEditor name="Left">
    <layoutturnout ident="TO1" turnoutname="IT1" blockname="OS1" connectaname="TG2" connectbname="TG1">
      <signalBMast>Mast 1</signalBMast>
    </layoutturnout>
    <tracksegment ident="TG1" blockname="A"/>
    <tracksegment ident="TG2" blockname="B"/>
    <positionablepoint ident="E1" type="EDGE_CONNECTOR" connect1name="TG2" linkedpanel="Right" linkpointid="E2"
      eastboundsignalmast="Mast 2"/>
  </LayoutEditor>
  <LayoutEditor name="Right">
    <tracksegment ident="TG3" blockname="C"/>
    <positionablepoint ident="E2" type="EDGE_CONNECTOR" connect1name="TG3" linkedpanel="Left" linkpointid="E1"/>
  </LayoutEditor>
</layout-config>
"""

ROUTE = train.Route(
    "1-3",
    "Mast 1",
    "Mast 3",
    (("Switch 1", "CLOSED"), ("Switch 2", "THROWN")),
    ("A", "OS1", "B", "C"),
    (("Mast 1", 1), ("Mast 2", 3)),
)
PROTECTS = {"IF$1": ("IS2", "IS3"), "IF$2": ("IS4",)}


class FakeJmri:
    """Sensors, turnouts and masts that act like the twin: a mast is Stop while a protected block is not clear."""

    def __init__(self, stuck: dict[str, str] | None = None, deaf_turnouts: bool = False) -> None:
        self.sensors: dict[str, int] = {}
        self.turnouts: dict[str, int] = {}
        self.stuck = stuck or {}
        self.deaf = deaf_turnouts
        self.posts: list[tuple[str, str, int]] = []

    def close(self) -> None:
        pass

    def known(self, name: str) -> int:
        if name == "IT2":  # TWOSENSOR: the feedback sensors decide
            thrown, closed = self.sensors.get("IS:FB:T", 0), self.sensors.get("IS:FB:C", 0)
            return {(2, 4): 4, (4, 2): 2}.get((thrown, closed), 0)
        return self.turnouts.get(name, 0)

    def request(self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any) -> dict[str, Any]:
        if method == "post":
            self.posts.append((kind, name, data["state"]))
            if kind == "sensor":
                self.sensors[name] = data["state"]
            elif not self.deaf:
                self.turnouts[name] = data["state"]
        if kind == "sensor":
            return {"name": name, "state": self.sensors.get(name, 0)}
        if kind == "turnout":
            return {"name": name, "state": self.known(name)}
        if name in self.stuck:
            return {"name": name, "aspect": self.stuck[name]}
        assert name in PROTECTS, f"masts are asked for by system name, not {name!r}"
        lined = self.known("IT1") == 2 and self.known("IT2") == 4
        clear = all(self.sensors.get(s) == 4 for s in PROTECTS[name])
        return {"name": name, "aspect": "Clear" if lined and clear else "Stop"}


ONESENSOR = """    <turnout feedback="ONESENSOR" sensor1="IS5"><systemName>IT3</systemName><userName>Switch 3</userName></turnout>
"""


def tables(extra_turnouts: str = "") -> ET.Element:
    return ET.fromstring(TABLES.split("\n", 1)[1].replace("  </turnouts>", extra_turnouts + "  </turnouts>"))


def walk(
    fake: FakeJmri, length: int = 1, route: train.Route = ROUTE, root: ET.Element | None = None
) -> tuple[bool, train.Walk, list[dict[str, Any]]]:
    root = tables() if root is None else root
    log = io.StringIO()
    w = train.Walk(fake, root, route, log, train.Pace(length, 0.0))  # type: ignore[arg-type]
    ok = w.run(train.all_block_sensors(root))
    return ok, w, [json.loads(line) for line in log.getvalue().splitlines()]


class PanelTest(unittest.TestCase):
    def test_contacts_and_mast_sites(self) -> None:
        panels = train.read_panels(tables())
        self.assertEqual(panels.touching, {frozenset(p) for p in (("A", "OS1"), ("OS1", "B"), ("B", "C"))})
        self.assertEqual(panels.masts["Mast 1"], [train.MastSite(frozenset(("A", "OS1")), "OS1")])
        self.assertEqual(panels.masts["Mast 2"], [train.MastSite(frozenset(("B", "C")), None)])  # across the edge

    def test_good_route_has_no_problems(self) -> None:
        root = tables()
        self.assertEqual(train.check_route(ROUTE, root, train.read_panels(root), train.sml_pairs(root)), [])

    def test_bad_routes_are_named(self) -> None:
        root = tables()
        panels, pairs = train.read_panels(root), train.sml_pairs(root)
        cases = {
            "do not touch": ROUTE._replace(blocks=("A", "OS1", "C", "B")),
            "no layout block named 'Z'": ROUTE._replace(blocks=("A", "OS1", "B", "Z")),
            "does not face from 'OS1' into 'A'": ROUTE._replace(
                blocks=("C", "B", "OS1", "A"), masts=(("Mast 1", 3),), dest="Mast 2"
            ),
            "no Signal Mast Logic from 'Mast 2' to 'Mast 9'": ROUTE._replace(dest="Mast 9"),
            "must be the route's source": ROUTE._replace(source="Mast 2"),
            "is not CLOSED or THROWN": ROUTE._replace(turnouts=(("Switch 1", "REVERSE"),)),
            "no turnout named 'Switch 9'": ROUTE._replace(turnouts=(("Switch 9", "CLOSED"),)),
            "must rise": ROUTE._replace(masts=(("Mast 1", 3), ("Mast 2", 1))),
            "passes at least one mast": ROUTE._replace(masts=(), source="Mast 3"),
            "has no occupancy sensor": ROUTE._replace(blocks=("A", "OS1", "B", "Dark")),
        }
        for want, route in cases.items():
            with self.subTest(want):
                self.assertTrue(
                    any(want in p for p in train.check_route(route, root, panels, pairs)),
                    train.check_route(route, root, panels, pairs),
                )

    def test_built_in_routes_match_the_tables(self) -> None:
        if not paths.TABLES_XML.is_file():
            self.skipTest("no tables.xml in this checkout")
        root = ET.parse(paths.TABLES_XML).getroot()
        panels, pairs = train.read_panels(root), train.sml_pairs(root)
        routes = train.built_in()
        self.assertEqual(list(routes), ["4LA-24RA", "40LB-24L-2R", "40LA-24L-2R"])
        self.assertEqual(
            routes["40LA-24L-2R"],
            train.Route(
                "40LA-24L-2R",
                "Mast 40LA",
                "Mast 2R",
                (("Switch 39", "THROWN"), ("Switch 35", "CLOSED"), ("Switch 23", "CLOSED")),
                ("Track K-1", "OS Switch 39", "OS Switch 35b", "Track West Ext", "OS Switch 23a", "Track Main West"),
                (("Mast 40LA", 1), ("Mast 24L", 4)),
            ),
        )
        for key, route in routes.items():
            with self.subTest(key):
                self.assertEqual(train.check_route(route, root, panels, pairs), [])

    def test_a_bad_routes_file_is_a_twin_error(self) -> None:
        path = Path(tempfile.mkdtemp()) / "routes.csv"
        for text, want in (
            ("masts\nN0195;N0001\n", "line 2: 107 is no mast"),
            ("masts\nN0195\n", "needs two masts"),
            ("masts\nN0195;N0185\n", "no resolved Signal Mast Logic from 'Mast 4LA' to 'Mast 2R'"),
            ("masts\n", "has no route"),
            ("mast\n", "no column masts"),
        ):
            path.write_text(text, encoding="utf-8")
            with self.subTest(want), self.assertRaisesRegex(TwinError, want):
                train.built_in(path)


class WalkTest(unittest.TestCase):
    def test_a_good_route_passes_every_check(self) -> None:
        fake = FakeJmri()
        ok, w, events = walk(fake)
        self.assertTrue(ok)
        rules = sorted((c.mast, c.rule) for c in w.checks)
        self.assertEqual(
            rules,
            sorted((m, r) for m in ("Mast 1", "Mast 2") for r in ("clear-ahead", "recovers", "stop-when-occupied")),
        )
        self.assertEqual(w.aspects["Mast 1"], {"before": "Clear", "after": "Stop", "recovered": "Clear"})
        self.assertIn(("sensor", "IS:FB:T", 2), fake.posts)  # TWOSENSOR feedback follows the route
        self.assertEqual([e["kind"] for e in events][:3], ["start", "turnout", "turnout"])
        self.assertEqual(events[-1], {**events[-1], "kind": "end", "value": "pass"})
        self.assertTrue(all({"t", "route", "kind", "name", "value"} <= set(e) for e in events))
        self.assertEqual([e["t"] for e in events], sorted(e["t"] for e in events))
        blocks = [(e["name"], e["value"]) for e in events if e["kind"] == "block"]
        self.assertEqual(blocks[:4], [("A", "occupied"), ("OS1", "occupied"), ("A", "clear"), ("B", "occupied")])
        self.assertEqual(blocks[-1], ("C", "clear"))
        before = next(e for e in events if e["kind"] == "aspect" and e["phase"] == "before")
        self.assertEqual((before["name"], before["block"]), ("Mast 1", "OS1"))

    def test_a_longer_train_clears_further_behind(self) -> None:
        _, _, events = walk(FakeJmri(), length=2)
        blocks = [(e["name"], e["value"]) for e in events if e["kind"] == "block"]
        self.assertEqual(blocks[:4], [("A", "occupied"), ("OS1", "occupied"), ("B", "occupied"), ("A", "clear")])

    def test_a_mast_that_never_drops_fails(self) -> None:
        ok, w, events = walk(FakeJmri(stuck={"IF$2": "Clear"}))
        self.assertFalse(ok)
        self.assertEqual([(c.mast, c.rule) for c in w.checks if not c.ok], [("Mast 2", "stop-when-occupied")])
        self.assertEqual(events[-1]["value"], "fail")

    def test_a_mast_stuck_at_stop_fails_ahead_and_recovery(self) -> None:
        ok, w, _ = walk(FakeJmri(stuck={"IF$1": "Stop"}))
        self.assertFalse(ok)
        self.assertEqual(
            sorted(c.rule for c in w.checks if not c.ok), ["clear-ahead", "recovers", "stop-when-occupied"]
        )  # Stop all along is not a drop

    def test_a_turnout_that_does_not_move_stops_the_walk(self) -> None:
        # the start's read-back (DeviceSetter.confirm) stops it before the route is lined
        with self.assertRaisesRegex(TwinError, "IT1 wanted CLOSED, JMRI shows 0"):
            walk(FakeJmri(deaf_turnouts=True))

    def test_unhandled_feedback_and_bad_length_are_errors(self) -> None:
        with self.assertRaisesRegex(TwinError, "IT3: feedback ONESENSOR"):  # refused before any post
            walk(FakeJmri(), root=tables(ONESENSOR))
        with self.assertRaisesRegex(TwinError, "at least one block"):
            walk(FakeJmri(), length=0)

    def test_every_turnout_starts_closed_and_shared_feedback_moves_together(self) -> None:
        fake = FakeJmri()
        walk(fake)
        turnouts = [(n, v) for k, n, v in fake.posts if k == "turnout"]
        self.assertEqual(sorted(turnouts[:3]), [("IT1", 2), ("IT2", 2), ("IT4", 2)])  # known state first
        self.assertEqual(sorted(turnouts[3:]), [("IT2", 4), ("IT4", 4)])  # Switch 2 and DCC Switch 2: one set of points
        self.assertEqual(fake.sensors["IS:FB:T"], 2)


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def test_route_file_round_trip_and_errors(self) -> None:
        path = self.tmp / "routes.json"
        path.write_text(json.dumps([ROUTE._asdict()]), encoding="utf-8")
        self.assertEqual(train.load_routes(path), {"1-3": ROUTE})
        path.write_text('[{"key": "x"}]', encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "cannot read routes"):
            train.load_routes(path)
        path.write_text(json.dumps([ROUTE._asdict(), ROUTE._asdict()]), encoding="utf-8")
        with self.assertRaisesRegex(TwinError, "repeat the key 1-3"):
            train.load_routes(path)

    def test_bad_arguments_exit_1_before_jmri(self) -> None:
        busy = self.tmp / "busy"
        busy.mkdir()
        (busy / "x").write_text("x", encoding="utf-8")
        with mock.patch.object(train, "run") as run:
            for argv in (["--route", "nope"], ["--length", "0"], []):
                scratch = busy if argv == [] else self.tmp / "fresh"
                self.assertEqual(train.main(["--scratch", str(scratch), *argv]), 1)
            self.assertEqual(train.main(["--scratch", str(busy / "x")]), 1)  # a file, not a folder
            run.assert_not_called()

    def test_a_repeated_route_is_walked_once(self) -> None:
        with (
            mock.patch.object(train, "run", return_value={"routes": {}, "total_s": 0}) as run,
            mock.patch.object(train, "built_in", return_value={"1-3": ROUTE}),
        ):
            train.main(["--scratch", str(self.tmp / "fresh"), "--route", "1-3", "--route", "1-3"])
        self.assertEqual(run.call_args.args[1], [ROUTE])

    def test_run_writes_events_and_results(self) -> None:
        tables_path = self.tmp / "tables.xml"
        tables_path.write_text(TABLES, encoding="utf-8")
        profile = mock.Mock(tables=tables_path)
        proc = mock.Mock(pid=42)
        with (
            mock.patch.object(train.run_twin, "prepare", return_value=(profile, "0 renamed")),
            mock.patch.object(train.run_twin, "start_jmri", return_value=proc),
            mock.patch.object(train.run_twin, "wait_ready", return_value=FakeJmri()) as ready,
            mock.patch.object(train.run_twin, "stop_jmri", return_value="stopped") as stop,
            mock.patch.object(train, "built_in", return_value={"1-3": ROUTE}),
            mock.patch.object(train.time, "sleep"),
        ):
            code = train.main(["--scratch", str(self.tmp / "run"), "--settle", "0"])
        self.assertEqual(code, 0)
        stop.assert_called_once_with(proc)
        self.assertIs(ready.call_args.args[4], profile)  # the launch check runs on the twin profile
        result = json.loads((self.tmp / "run/result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["routes"]["1-3"]["ok"], True)
        self.assertEqual(result["routes"]["1-3"]["checks"], 6)
        lines = (self.tmp / "run/events.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(lines[0])["kind"], "start")

    def test_a_route_that_does_not_match_the_tables_stops_before_jmri(self) -> None:
        tables_path = self.tmp / "tables.xml"
        tables_path.write_text(TABLES, encoding="utf-8")
        with (
            mock.patch.object(train.run_twin, "prepare", return_value=(mock.Mock(tables=tables_path), "")),
            mock.patch.object(train.run_twin, "start_jmri") as start,
            mock.patch.object(train, "built_in", return_value={"bad": ROUTE._replace(dest="Mast 9")}),
        ):
            self.assertEqual(train.main(["--scratch", str(self.tmp / "run")]), 1)
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
