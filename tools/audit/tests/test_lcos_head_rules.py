"""sml_snapshot.py and lcos_head_rules.py: the SML snapshot from a fixture twin run (turnout needs, sensors by user
name, clear aspects, dropped pairs, the stale check), and the per-head LCOS rules on Mast 2L: which routes each head
keeps (ruling 9: the plant switch majority, a tie by head), the turnouts it checks, Stop and Approach blocks, the
LCOS outcome per route computed from the head's settings, and the differences that gives."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tools/wiring/{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module        # its dataclasses look their module up while the module loads
    spec.loader.exec_module(module)
    return module


SNAP = _load("sml_snapshot")
RULES = _load("lcos_head_rules")
BUMPER = sys.modules["lcos_bumper_side"]       # the module lcos_head_rules imported, not a second copy


def block(name: str, sensor: str) -> dict:
    return {"auto": True, "name": name, "sensor": f"IS:TWIN:{sensor}", "state": 4, "system": "IB:AUTO:1"}


def turnout(name: str, state: int) -> dict:
    return {"auto": True, "name": name, "state": state, "system": "IT:TWIN:M2T1"}


def pair(source: str, dest: str, blocks: list, turnouts: list) -> dict:
    return {"source": source, "dest": dest, "enabled": True, "blocks": blocks, "turnouts": turnouts,
            "masts": [], "sensors": []}


OS1, T13_1, T13_3, OS3 = (block("OS Switch 1", "S1"), block("Track 1-3 at 1", "S1"), block("Track 1-3 at 3", "S3"),
                          block("OS Switch 3", "S3"))
BRICK, OS5 = block("Track Brick-Plane", "S5P"), block("OS Switch 5", "S5")
OS7, OS7B, BARN = block("OS Switch 7", "S7"), block("OS Switch 7b", "S7B"), block("Track Barn", "SBARN")
DUMP = [
    pair("Mast 2L", "Bumper W-1", [OS1, T13_1, T13_3, OS3, block("Track W-1", "SW1")],
         [turnout("Switch 3", 2), turnout("Switch 1", 2)]),
    pair("Mast 2L", "Bumper W-2", [OS1, T13_1, T13_3, OS3, block("Track W-2", "SW2")],
         [turnout("Switch 3", 4), turnout("Switch 1", 2)]),
    pair("Mast 2L", "Mast 8RA", [OS1, BRICK, OS5, block("Track Scale", "SSCALE")],
         [turnout("Switch 5", 4), turnout("Switch 1", 4)]),
    pair("Mast 2L", "Mast 8RB", [OS1, BRICK, OS5, block("Track East Ext", "SEAST")],
         [turnout("Switch 5", 2), turnout("Switch 1", 4)]),
    pair("Mast 2L", "Mast 6R", [OS1, BRICK], [turnout("Switch 1", 4)]),     # a mast masts.csv no longer has
    pair("Mast 8RA", "Mast 32R", [OS7, BARN, block("Track S-1", "SS1")], [turnout("Switch 7", 2)]),
    pair("Mast 8RA", "Mast 24RB", [OS7, BARN, block("Track S-R", "SSR")], [turnout("Switch 7", 2)]),
    pair("Mast 8RB", "Mast 32R", [OS7B, OS7, BARN, block("Track S-1", "SS1")], [turnout("Switch 7", 4)]),
    pair("Mast 8RB", "Mast 34R", [OS7B, block("Track Main East", "SME")], [turnout("Switch 7", 2)]),
]
CLEAR = {("Mast 2L", "Bumper W-1"): "Approach", ("Mast 2L", "Bumper W-2"): "Diverging Approach",
         ("Mast 2L", "Mast 8RA"): "Diverging Clear", ("Mast 2L", "Mast 8RB"): "Diverging Approach",
         ("Mast 8RA", "Mast 32R"): "Clear"}
SCENARIOS = {"results": [{"pair": f"{s} -> {d}", "kind": "clear", "status": "pass", "aspect": a}
                         for (s, d), a in CLEAR.items()]
             + [{"pair": "Mast 8RA -> Mast 24RB", "kind": "occupied", "status": "pass", "aspect": "Stop"}]}
NAMES = {"S1": "BS Switch 1", "S3": "BS Switch 3", "S5": "BS Switch 5", "S5P": "BS Brick-Plane", "SW1": "BS W-1",
         "SW2": "BS W-2", "SSCALE": "BS Scale", "SEAST": "BS East Ext", "S7": "BS Switch 7", "S7B": "BS Switch 7b",
         "SBARN": "BS Barn", "SS1": "BS S-1", "SSR": "BS S-R", "SME": "BS Main East"}


def mast(name: str, mtype: str = "", heads: str = "", switch: str = "") -> dict:
    system = f"IF$shsm:basic:{mtype}(IH1)" if heads else "IF$vsm:basic:one-low($1001)"
    return {"mast": name, "level": 1, "switch": switch, "facing": "", "protects": "", "system_name": system,
            "head_system_names": heads}


TWO = "IH:A=Head {0} Top;IH:B=Head {0} Bottom"
MASTS = [mast("Mast 2L", "two-searchlight", TWO.format("2L"), "1"),
         mast("Mast 8RA", "one-searchlight", "IH:C=Head 8RA", "7"),
         mast("Mast 8RB", "two-searchlight", TWO.format("8RB"), "7"),
         mast("Mast 32R", "one-searchlight", "IH:D=Head 32R"), mast("Mast 34R", "one-searchlight", "IH:E=Head 34R"),
         mast("Mast 24RB", "one-searchlight", "IH:F=Head 24RB"), mast("Bumper W-1"), mast("Bumper W-2")]


def snapshot() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "2026-11-29-142937"
        (run / SNAP.DUMP.parent).mkdir(parents=True)
        (run / SNAP.DUMP).write_text(json.dumps(DUMP), encoding="utf-8")
        (run / SNAP.SCENARIOS).write_text(json.dumps(SCENARIOS), encoding="utf-8")
        return json.loads(SNAP.text(SNAP.snapshot(run, [m["mast"] for m in MASTS], NAMES)))


def build() -> dict:
    plan = {("Mast 2L", "T"): RULES.PlanHead(4, 434, ("OU3-1", "OU3-2", "OU3-3")),
            ("Mast 2L", "B"): RULES.PlanHead(4, 435, ("OU3-4", "OU3-5", "OU3-6"))}
    return RULES.build(RULES.Inputs(snapshot(), MASTS, plan, {}, {}, {"BS Switch 1": (4, 2)}))


def head(doc: dict, ident: str) -> dict:
    return next(h for h in doc["heads"] if h["id"] == ident)


class Extract(unittest.TestCase):
    def setUp(self):
        self.snap = snapshot()
        self.pairs = {(p["source"], p["dest"]): p for p in self.snap["pairs"]}

    def test_run_stamp_and_dropped_pair(self):
        self.assertEqual(self.snap["run"]["folder"], "2026-11-29-142937")
        self.assertEqual(self.snap["run"]["date"], "2026-11-29")
        self.assertEqual(self.snap["dropped"], ["Mast 2L -> Mast 6R"])
        self.assertNotIn(("Mast 2L", "Mast 6R"), self.pairs)

    def test_turnout_needs_blocks_in_path_order_and_sensor_user_names(self):
        p = self.pairs[("Mast 2L", "Bumper W-2")]
        self.assertEqual(p["turnouts"], [{"name": "Switch 3", "need": "R"}, {"name": "Switch 1", "need": "N"}])
        self.assertEqual([(b["name"], b["sensor"]) for b in p["blocks"]][:2],
                         [("OS Switch 1", "BS Switch 1"), ("Track 1-3 at 1", "BS Switch 1")])
        self.assertEqual(self.snap["shared_sensors"]["BS Switch 1"], ["OS Switch 1", "Track 1-3 at 1"])

    def test_clear_aspect_only_from_a_passed_clear_case(self):
        self.assertEqual(self.pairs[("Mast 2L", "Bumper W-2")]["clear_aspect"], "Diverging Approach")
        self.assertIsNone(self.pairs[("Mast 8RA", "Mast 24RB")]["clear_aspect"])

    def test_text_is_the_same_bytes_twice(self):
        self.assertEqual(SNAP.text(self.snap), SNAP.text(snapshot()))

    def test_bad_turnout_state_stops(self):
        bad = [pair("Mast 2L", "Bumper W-1", [OS1], [turnout("Switch 1", 8)])]
        with self.assertRaises(SNAP.SnapshotError):
            SNAP.pairs_of(bad, {}, NAMES, {"Mast 2L", "Bumper W-1"})

    def test_block_without_a_sensor_stops(self):
        bad = [pair("Mast 2L", "Bumper W-1", [dict(OS1, sensor=None)], [])]
        with self.assertRaises(SNAP.SnapshotError):
            SNAP.pairs_of(bad, {}, NAMES, {"Mast 2L", "Bumper W-1"})

    def test_a_dump_error_item_stops(self):
        for bad in ([pair("Mast 2L", "Bumper W-1", [OS1], [{"error": "getTurnouts: boom"}])],
                    [pair("Mast 2L", "Bumper W-1", [{"error": "getBlocks: boom"}], [])]):
            with self.assertRaisesRegex(SNAP.SnapshotError, "boom"):
                SNAP.pairs_of(bad, {}, NAMES, {"Mast 2L", "Bumper W-1"})

    def test_masts_are_the_runs_not_masts_csvs(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "2026-11-29-142937"
            (run / SNAP.DUMP.parent).mkdir(parents=True)
            (run / SNAP.DUMP).write_text(json.dumps(DUMP), encoding="utf-8")
            (run / SNAP.TWIN_TABLES).parent.mkdir(parents=True)
            masts = "".join(f"<m><userName>{m['mast']}</userName></m>" for m in MASTS)
            (run / SNAP.TWIN_TABLES).write_text(f"<layout><signalmasts>{masts}</signalmasts></layout>",
                                                encoding="utf-8")
            now = [m["mast"] for m in MASTS] + ["Mast 99"]       # added to masts.csv after the run
            snap = SNAP.snapshot(run, now, NAMES)
        self.assertNotIn("Mast 99", snap["masts"])
        self.assertEqual(SNAP.stale(snap, now), ["Mast 99 is in masts.csv, not in the snapshot"])


class Stale(unittest.TestCase):
    def test_current_snapshot_is_not_stale(self):
        self.assertEqual(SNAP.stale(snapshot(), [m["mast"] for m in MASTS]), [])

    def test_a_mast_added_and_one_renamed(self):
        now = [m["mast"] for m in MASTS if m["mast"] != "Mast 34R"] + ["Mast 34RX", "Mast 99"]
        found = SNAP.stale(snapshot(), now)
        self.assertIn("Mast 99 is in masts.csv, not in the snapshot", found)
        self.assertIn("Mast 34R is in the snapshot, no longer in masts.csv", found)
        self.assertIn("pair Mast 8RB -> Mast 34R names a mast masts.csv no longer has", found)

    def test_check_mode_exits_1_on_a_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sml_resolved.json"
            snap = snapshot()
            snap["masts"] = snap["masts"] + ["Mast 99"]          # a mast masts.csv does not have
            out.write_text(SNAP.text(snap), encoding="utf-8")
            masts = Path(tmp) / "masts.csv"
            masts.write_text(",".join(SNAP.level_masts.FIELDS) + "\n", encoding="utf-8")
            said = io.StringIO()
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                code = SNAP.main(["--check", "--out", str(out), "--masts", str(masts)])
            self.assertEqual(code, 1)
            self.assertIn("run make twin, then", said.getvalue())

    def test_sheets_carry_the_staleness(self):
        doc = RULES.build(RULES.Inputs(snapshot(), MASTS + [mast("Mast 99", "one-searchlight", "IH:G=Head 99")],
                                       {}, {}, {}))
        self.assertEqual(doc["stale"], ["Mast 99 is in masts.csv, not in the snapshot"])


class Mast2L(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = build()
        cls.top, cls.bottom = head(cls.doc, "Mast 2L T"), head(cls.doc, "Mast 2L B")
        cls.routes = {r["dest"]: r for r in cls.bottom["routes"]}

    def test_top_head_keeps_only_w1_at_approach(self):
        self.assertEqual([r["dest"] for r in self.top["routes"] if r["kept"]], ["Bumper W-1"])
        r = next(r for r in self.top["routes"] if r["dest"] == "Bumper W-1")
        self.assertIsNone(r["jmri"]["next_clear"])
        self.assertEqual(r["jmri"]["next_stop"], {"aspect": "Approach", "head": "Approach"})
        # Ruling 15: Switch 3, which its rules would check clear Normal, is unchecked by the owner's override
        self.assertEqual({t["name"]: t["clear"] for t in self.top["lcos"]["turnouts"]}, {"Switch 1": "N"})

    def test_ruling_15_unchecks_switch_3_on_the_top_head(self):
        self.assertEqual([(u["name"], u["reason"]) for u in self.top["lcos"]["unchecked"]], [("Switch 3", "ruling 15")])
        w2 = next(r for r in self.top["routes"] if r["dest"] == "Bumper W-2")
        self.assertFalse(w2["lit"])                              # JMRI keeps Head T red toward W-2 (Diverging Approach)
        self.assertEqual(w2["lcos_aspect"], {"next_clear": None, "next_stop": "Clear"})
        self.assertEqual(w2["lcos"], {"next_clear": None, "next_stop": "Approach"})     # Clear lit on the yellow pin
        self.assertNotIn("BS W-2", {b["sensor"] for b in self.top["lcos"]["blocks"]})
        self.assertEqual(self.top["compare"], {"cases": 6, "match": 5, "less_restrictive": 1, "more_cautious": 0})
        self.assertEqual(self.top["differences"], [
            {"kind": "proceeds_off_route", "text": "LCOS: toward Bumper W-2, with the next signal at Stop, the mast "
                                                   "shows Approach (yellow over red) where JMRI shows Diverging Approach."},
            {"kind": "unwatched_block", "text": "LCOS: this head does not watch BS W-2, so it shows yellow toward "
                                                "Bumper W-2 while BS W-2 is occupied; JMRI shows Stop."}])
        # Head B keeps W-2 dropped: its Switch 1 check (clear Reverse) holds it red
        self.assertTrue(self.routes["Bumper W-2"]["dropped"])
        self.assertEqual(self.routes["Bumper W-2"]["lcos"]["next_stop"], "Stop")

    def test_bottom_head_keeps_the_plant_switch_majority(self):
        # JMRI lights it for W-2 (Switch 1 N), 8RA and 8RB (Switch 1 R): it keeps the two that need Switch 1 R
        self.assertEqual(sorted(d for d, r in self.routes.items() if r["lit"]), ["Bumper W-2", "Mast 8RA", "Mast 8RB"])
        self.assertEqual(sorted(d for d, r in self.routes.items() if r["kept"]), ["Mast 8RA", "Mast 8RB"])
        for dest in ("Mast 8RA", "Mast 8RB"):
            self.assertEqual(self.routes[dest]["jmri"]["next_clear"], {"aspect": "Diverging Clear", "head": "Clear"})
            self.assertEqual(self.routes[dest]["jmri"]["next_stop"],
                             {"aspect": "Diverging Approach", "head": "Approach"})

    def test_turnout_checks(self):
        # Switch 1 R for both kept routes: Stop when off. Switch 5 (N to 8RB, R to 8RA) is where they split: checked,
        # clear Normal, Approach when not (ruling 11). Switch 7, the next signal's, is never checked (ruling 10).
        lcos = self.bottom["lcos"]
        got = [(t["name"], t["clear"], t["otherwise"], t["reason"]) for t in lcos["turnouts"]]
        self.assertEqual(got, [("Switch 1", "R", "Stop", "own route"),
                               ("Switch 5", "N", "Approach", "split: Normal clear, Reverse Approach")])
        self.assertEqual(lcos["unchecked"], [])
        self.assertEqual(lcos["start"], "Clear")
        kinds = {d["kind"] for d in self.bottom["differences"]}
        self.assertFalse(kinds & {"turnout_motion", "turnout_stop_over_approach"})

    def test_split_watches_its_own_blocks_only_up_to_switch_5(self):
        self.assertEqual(self.bottom["split"], {"switch": "Switch 5", "before": ["BS Switch 1", "BS Brick-Plane"],
                                                "os": "BS Switch 5", "clear": "N"})
        self.assertIn({"kind": "split", "text": "LCOS watches this head's own blocks only up to Switch 5, which its "
                                                "routes need both ways: Stop on BS Switch 1, BS Brick-Plane and BS "
                                                "Switch 5, Approach when Switch 5 is not Normal, and Approach on the "
                                                "next signals' blocks. JMRI also watches BS Scale and BS East Ext "
                                                "past it."}, self.bottom["differences"])
        stop = ["BS Switch 1", "BS Brick-Plane", "BS Switch 5"]
        self.assertEqual(self.routes["Mast 8RA"]["lcos_blocks"], {"stop": stop, "approach": ["BS Switch 7", "BS Barn"]})
        self.assertEqual(self.routes["Mast 8RB"]["lcos_blocks"], {"stop": stop, "approach": ["BS Switch 7b"]})
        self.assertEqual(self.routes["Mast 8RA"]["lcos"], {"next_clear": "Approach", "next_stop": "Approach"})
        self.assertEqual(self.routes["Mast 8RB"]["lcos"], {"next_clear": "Clear", "next_stop": "Approach"})

    def test_a_split_head_takes_approach_from_the_next_signals_blocks(self):
        # Ruling 13: the kept routes' next signals' blocks are Approach (Stop wins over a block the head also stops on);
        # 8RB's next signal at Stop now gives Approach, as JMRI does, not Clear.
        sets = {b["sensor"]: b["set"] for b in self.bottom["lcos"]["blocks"]}
        self.assertEqual(sets, {"BS Switch 1": "Stop", "BS Brick-Plane": "Stop", "BS Switch 5": "Stop",
                                "BS Switch 7": "Approach", "BS Barn": "Approach", "BS Switch 7b": "Approach"})
        self.assertEqual(self.bottom["compare"], {"cases": 6, "match": 4, "less_restrictive": 0, "more_cautious": 2})

    def test_motion_only_when_switched_on_and_no_split(self):
        t = SNAP.Turnout
        kept = [RULES.Route("Mast A", False, False, (t("Switch 5", "N"),), (), (), None),
                RULES.Route("Mast B", False, False, (t("Switch 5", "R"),), (), (), None)]
        self.assertIsNone(RULES.find_split(kept))               # no OS Switch 5 block on the routes
        RULES.USE_MOTION_ONLY = True
        try:
            got, skipped, _ = RULES.checks(kept)
        finally:
            RULES.USE_MOTION_ONLY = False
        self.assertEqual([(c.name, c.clear, c.reason) for c in got],
                         [("Switch 5", "ANY", "motion only: needed both ways")])
        self.assertEqual(skipped, [])
        self.assertEqual(RULES.checks(kept)[1], [RULES.Skip("Switch 5", "not checked: needed both ways")])

    def test_the_dropped_route_is_a_difference_from_the_model(self):
        w2 = self.routes["Bumper W-2"]
        self.assertEqual(w2["lcos"], {"next_clear": None, "next_stop": "Stop"})
        self.assertEqual(sorted(d for d, r in self.routes.items() if r["dropped"]), ["Bumper W-2"])
        self.assertIn({"kind": "dropped_route", "text": "LCOS: this head toward Bumper W-2: with the next signal at "
                                                        "Stop it shows Stop, JMRI Approach."},
                      self.bottom["differences"])
        kinds = {d["kind"] for d in self.bottom["differences"]}
        self.assertFalse(kinds & {"turnout_both_ways", "turnout_every_route", "stop_and_approach"})

    def test_stop_blocks_per_route_one_per_sensor(self):
        stops = {d: [w["sensor"] for w in r["stop_blocks"]] for d, r in self.routes.items()}
        self.assertEqual(stops["Bumper W-2"], ["BS Switch 1", "BS Switch 3", "BS W-2"])
        self.assertEqual(stops["Mast 8RA"], ["BS Switch 1", "BS Brick-Plane", "BS Switch 5", "BS Scale"])
        self.assertEqual(stops["Mast 8RB"], ["BS Switch 1", "BS Brick-Plane", "BS Switch 5", "BS East Ext"])

    def test_approach_blocks_are_what_the_next_mast_watches_on_every_pair(self):
        appr = {d: [w["sensor"] for w in r["approach_blocks"]] for d, r in self.routes.items()}
        self.assertEqual(appr["Mast 8RA"], ["BS Switch 7", "BS Barn"])
        self.assertEqual(appr["Mast 8RB"], ["BS Switch 7b"])
        self.assertEqual(appr["Bumper W-2"], [])

    def test_split_head_blocks_stop_up_to_and_including_the_split_os(self):
        sets = {b["sensor"]: b["set"] for b in self.bottom["lcos"]["blocks"]}
        self.assertEqual({s for s, v in sets.items() if v == "Stop"}, {"BS Switch 1", "BS Brick-Plane", "BS Switch 5"})
        first = self.bottom["lcos"]["blocks"][0]
        self.assertEqual(first["rule_source"], RULES.RULE_SOURCE)

    def test_a_fixture_head_without_a_split_keeps_route_stop(self):
        # The made-up fixture's 8RA, which knows only Switch 7; not the real 8RA S, whose routes split at Switch 15.
        one = head(self.doc, "Mast 8RA S")                   # fixture: 32R and 24RB both need Switch 7 N: no split
        self.assertIsNone(one["split"])
        sets = {b["sensor"]: b["set"] for b in one["lcos"]["blocks"]}
        self.assertEqual(sets, {"BS Switch 7": "Stop", "BS Barn": "Stop", "BS S-1": "Stop", "BS S-R": "Stop"})

    def test_a_head_with_no_route_is_pinned_red(self):
        # Ruling 12: JMRI keeps it red, so it is a STOP/CLEAR signal with Clear on the red pin, nothing checked.
        none = head(self.doc, "Mast 32R S")
        self.assertEqual(none["lcos"], {"start": None, "no_route": True, "turnouts": [], "unchecked": [],
                                        "blocks": []})
        self.assertEqual(none["signal"]["type"], "STOP/CLEAR")
        self.assertEqual(none["signal"]["wire"], ["red"])
        self.assertTrue(none["signal"]["pinned_red"])
        self.assertEqual(none["differences"], [])
        self.assertFalse(self.bottom["lcos"]["no_route"])

    def test_top_head_red_yellow_clear_on_the_yellow_pin(self):
        # Ruling 12: 2L T shows only red or yellow in JMRI (its one route ends at a bumper): STOP/APPROACH/CLEAR,
        # Clear on port B, wire red and yellow, its green pin free; LCOS's Clear toward W-1 lights yellow, as JMRI's
        # Approach does, so the bumper difference is gone.
        sig = self.top["signal"]
        self.assertEqual(sig["type"], "STOP/APPROACH/CLEAR")
        self.assertEqual(sig["jmri_lamps"], ["red", "yellow"])
        self.assertEqual({a: (m["lamp"], m["port"], m["pin"]) for a, m in sig["map"].items()},
                         {"Stop": ("red", "A", "C4-OU3-1"), "Approach": ("yellow", "B", "C4-OU3-2"),
                          "Clear": ("yellow", "B", "C4-OU3-2")})
        self.assertEqual(sig["wire"], ["red", "yellow"])
        self.assertEqual(sig["free_pins"], ["C4-OU3-3"])
        w1 = next(r for r in self.top["routes"] if r["dest"] == "Bumper W-1")
        self.assertEqual(w1["lcos_aspect"], {"next_clear": None, "next_stop": "Clear"})
        self.assertEqual(w1["lcos"], {"next_clear": None, "next_stop": "Approach"})
        self.assertFalse([d for d in self.top["differences"] if d["kind"] == "bumper"])

    def test_a_three_lamp_head_keeps_its_three_pins(self):
        sig = self.bottom["signal"]
        self.assertEqual((sig["type"], sig["wire"], sig["free_pins"], sig["pinned_red"]),
                         ("STOP/APPROACH/CLEAR", ["red", "yellow", "green"], [], False))
        self.assertEqual({a: m["port"] for a, m in sig["map"].items()}, {"Stop": "A", "Approach": "B", "Clear": "C"})
        self.assertEqual(self.routes["Mast 8RB"]["lcos"], self.routes["Mast 8RB"]["lcos_aspect"])

    def test_the_top_head_is_red_in_lcos_on_the_bottom_heads_routes(self):
        for r in self.top["routes"]:
            if r["dest"] not in ("Bumper W-1", "Bumper W-2"):     # W-2: yellow under ruling 15
                self.assertEqual(r["lcos"]["next_stop"], "Stop", r["dest"])

    def test_ports_from_the_plan_and_checkbox(self):
        self.assertEqual(self.bottom["node"], "C4")
        self.assertEqual(self.bottom["ports"]["from"], "plan")
        self.assertEqual((self.bottom["ports"]["signal"], self.bottom["ports"]["A"]["pin"]), (3, "C4-OU3-4"))
        first = self.bottom["lcos"]["blocks"][0]
        self.assertEqual((first["sensor"], first["checkbox"]), ("BS Switch 1", "Local 1"))

    def test_all_view_gives_both_heads_lamps(self):
        m = next(x for x in self.doc["masts"] if x["mast"] == "Mast 2L")
        w1 = next(r for r in m["all"] if r["dest"] == "Bumper W-1")
        self.assertEqual(w1["lamps"], {"T": {"next_clear": None, "next_stop": "Approach"},
                                       "B": {"next_clear": None, "next_stop": "Stop"}})
        self.assertEqual(w1["lcos"]["T"]["next_stop"], "Approach")           # Clear on the yellow pin (ruling 12)
        self.assertEqual(w1["heads"], ["T"])


class OwnerOverrides(unittest.TestCase):
    """UNCHECKED_BY_RULING (lcos_owner_overrides.py): checked up front, never skipped."""
    MOD = sys.modules["lcos_owner_overrides"]

    def test_the_table_holds_ruling_15(self):
        self.assertEqual(self.MOD.UNCHECKED_BY_RULING["Mast 2L T"], {"Switch 3": "ruling 15"})

    def test_an_unknown_head_is_an_error(self):
        with mock.patch.dict(self.MOD.UNCHECKED_BY_RULING, {"Mast 99X T": {"Switch 3": "ruling 99"}}):
            with self.assertRaisesRegex(self.MOD.OverrideError, "names Mast 99X T, not a signal head"):
                build()

    def test_a_turnout_the_head_does_not_check_is_an_error(self):
        with mock.patch.dict(self.MOD.UNCHECKED_BY_RULING, {"Mast 2L B": {"Switch 3": "ruling 99"}}):
            with self.assertRaisesRegex(self.MOD.OverrideError,
                                        "Mast 2L B does not check Switch 3, so ruling 99 has nothing to uncheck"):
                build()

    def test_an_empty_entry_or_reason_is_an_error(self):
        for bad in ({}, {"Switch 1": ""}):
            with self.subTest(bad=bad), self.assertRaisesRegex(self.MOD.OverrideError, "needs at least one turnout"):
                self.MOD.check_heads(["Mast 2L B"], {"Mast 2L B": bad})

    def test_a_head_without_an_entry_is_unchanged(self):
        self.assertEqual(self.MOD.unchecked("Mast 2L B", ["Switch 1"]), {})

    def test_the_view_reports_it_as_a_build_error(self):
        with mock.patch.dict(self.MOD.UNCHECKED_BY_RULING, {"Mast 99X T": {"Switch 3": "ruling 99"}}), \
                mock.patch.object(RULES, "load_inputs", lambda: RULES.Inputs(snapshot(), MASTS, {}, {}, {})):
            with self.assertRaisesRegex(RULES.LcosRulesError, "cannot build the LCOS sheets: .*Mast 99X T"):
                RULES.view()


class Checks(unittest.TestCase):
    def test_only_the_heads_own_turnouts_are_checked(self):
        t = SNAP.Turnout
        a = RULES.Route("Mast A", False, False, (t("Switch 1", "N"), t("Switch 9", "N")), (), (), None,
                        (t("Switch 9", "R"), t("Switch 11", "N")))
        b = RULES.Route("Mast B", False, False, (t("Switch 1", "N"),), (), (), None)
        got, skipped, diffs = RULES.checks([a, b])
        self.assertEqual([(c.name, c.clear, c.otherwise, c.reason) for c in got], [("Switch 1", "N", "Stop", "own route")])
        self.assertEqual(skipped, [RULES.Skip("Switch 9", "not checked: not on every route")])
        self.assertEqual([d["kind"] for d in diffs], ["turnout_motion"])

    def test_only_switches_past_the_split_are_past_it(self):
        t, w = SNAP.Turnout, RULES.Watch
        a = RULES.Route("Mast A", False, False, (t("Switch 3", "N"), t("Switch 5", "N"), t("Switch 7", "N")),
                        (w("BS 3", ("OS Switch 3",)), w("BS 5", ("OS Switch 5",)), w("BS 7", ("OS Switch 7",))), (), None)
        b = RULES.Route("Mast B", False, False, (t("Switch 3", "R"), t("Switch 5", "R"), t("Switch 7", "R")),
                        (w("BS 3x", ("Siding",)), w("BS 5", ("OS Switch 5",)), w("BS 7", ("OS Switch 7",))), (), None)
        split = RULES.find_split([a, b])
        self.assertEqual(split.switch, "Switch 5")
        got, skipped, diffs = RULES.checks([a, b], split)
        self.assertEqual([(c.name, c.reason) for c in got], [("Switch 5", RULES.SPLIT)])
        self.assertEqual(skipped, [RULES.Skip("Switch 3", "not checked: needed both ways"),
                                   RULES.Skip("Switch 7", "not checked: past the split")])
        self.assertEqual([d["kind"] for d in diffs], ["turnout_motion"])

    def test_a_non_split_route_gives_approach_on_the_next_signals_block(self):
        t, w = SNAP.Turnout, RULES.Watch
        r = RULES.Route("Mast N", False, False, (t("Switch 1", "N"),), (w("BS Own", ("Own",)),),
                        (w("BS Next", ("Next",)),), None)
        own = [RULES.Check("Switch 1", "N", "Stop")]
        blocks = {"BS Own": "Stop", "BS Next": "Approach"}
        self.assertEqual(RULES.lcos_outcome(r, (), own, blocks), "Clear")
        self.assertEqual(RULES.lcos_outcome(r, ("BS Next",), own, blocks), "Approach")
        self.assertEqual(RULES.lcos_outcome(r, ("BS Next", "BS Own"), own, blocks), "Stop")   # Stop wins
        thrown = RULES.Route("Mast N", False, False, (t("Switch 1", "R"),), r.stop, r.approach, None)
        self.assertEqual(RULES.lcos_outcome(thrown, (), own, blocks), "Stop")

    def test_compare_counts_matches_and_both_kinds_of_mismatch(self):
        got = RULES.compare([("Stop", "Stop"), ("Stop", "Clear"), ("Approach", "Clear"), ("Clear", "Approach")])
        self.assertEqual(got.json(), {"cases": 4, "match": 1, "less_restrictive": 2, "more_cautious": 1})

    def test_turnout_checkbox_local_and_remote(self):
        self.assertEqual(RULES._checkbox((4, 2), "C4", 0)["checkbox"], "Local 2")
        self.assertEqual(RULES._checkbox((13, 0), "C4", 0)["checkbox"], "Remote 8 (Node 13)")
        self.assertEqual(RULES._checkbox((4, 2), "C4", -1)["checkbox"], "Local 1")


class Mast34LB(unittest.TestCase):
    """Ruling 13 on a 34L B-like head: kept routes to bumper EH-1 (Switch 23 N, then Switch 13 R) and to Mast 2L
    (Switch 23 R); the unlit route to Mast 8LA follows EH-1 past the split and leaves it at Switch 13 (N)."""

    def setUp(self):
        t, w = SNAP.Turnout, RULES.Watch
        own = (w("BS 33", ("OS Switch 33",)), w("BS 31", ("OS Switch 31",)), w("BS 23b", ("OS Switch 23b",)))
        past = (w("BS S-R", ("Track S-R",)), w("BS 15", ("OS Switch 15",)), w("BS 13", ("OS Switch 13",)))
        lead = (t("Switch 33", "N"), t("Switch 31", "N"))
        self.eh1 = RULES.Route("Bumper EH-1", True, True, lead + (t("Switch 23", "N"), t("Switch 15", "N"),
                               t("Switch 13", "R")), own + past + (w("BS EH-1", ("Track EH-1",)),), (), None)
        self.to2l = RULES.Route("Mast 2L", False, True, lead + (t("Switch 23", "R"),),
                                own + (w("BS 23a", ("OS Switch 23a",)),), (w("BS Switch 1", ("OS Switch 1",)),), None)
        self.to8la = RULES.Route("Mast 8LA", False, False, lead + (t("Switch 23", "N"), t("Switch 15", "N"),
                                 t("Switch 13", "N")), own + past + (w("BS Barn", ("Track Barn",)),),
                                 (w("BS Switch 7", ("OS Switch 7",)),), None)
        self.kept = [self.eh1, self.to2l]
        self.split = RULES.find_split(self.kept)

    def test_the_bumper_side_of_the_split_gets_the_approach(self):
        assert self.split is not None
        self.assertEqual((self.split.switch, self.split.clear), ("Switch 23", "R"))
        got, skipped, _ = RULES.checks(self.kept, self.split)
        self.assertEqual(got[-1], RULES.Check("Switch 23", "R", "Approach", RULES.SPLIT_R))
        self.assertEqual(RULES.lcos_outcome(self.eh1, (), got, {}), "Approach")      # bumper route: yellow, as JMRI
        self.assertEqual(RULES.lcos_outcome(self.to2l, (), got, {}), "Clear")
        self.assertEqual({k.name for k in skipped}, {"Switch 15", "Switch 13"})

    def test_an_unlit_route_past_the_split_is_held_at_stop_by_switch_13(self):
        got, _, _ = RULES.checks(self.kept, self.split)
        self.assertEqual(RULES.lcos_outcome(self.to8la, (), got, {}), "Approach")    # before ruling 13: no Stop
        extra, diffs = RULES.unlit_checks(self.kept, [self.to8la], got, self.split)
        self.assertEqual(extra, [RULES.Check("Switch 13", "R", "Stop",
                                             "Stop toward Mast 8LA: a route this head does not light")])
        self.assertEqual(RULES.lcos_outcome(self.to8la, (), got + extra, {}), "Stop")
        self.assertEqual(RULES.lcos_outcome(self.eh1, (), got + extra, {}), "Approach")
        self.assertEqual([d["kind"] for d in diffs], ["unlit_route_check"])
        self.assertIn("toward Mast 2L while Switch 13 is Normal", diffs[0]["text"])

    def test_no_unlit_check_without_a_split(self):
        self.assertEqual(RULES.unlit_checks([self.eh1], [self.to8la], [], None), ([], []))

    def test_a_bumper_route_that_leaves_at_the_split_adds_no_bumper_side_check(self):
        assert self.split is not None
        got, _, _ = RULES.checks(self.kept, self.split)
        self.assertEqual(BUMPER.leaves(self.kept, self.split.switch, self.split.clear), [])
        self.assertEqual(RULES.bumper_side_checks(self.kept, got, self.split), ([], []))


def _route(dest: str, *needs: str):
    """A route through Switch N (needs "5N", "7R", ...) in that order, one OS block each; to a bumper when `dest`
    starts with Bumper (JMRI holds it at Stop)."""
    t, w = SNAP.Turnout, RULES.Watch
    return RULES.Route(dest, dest.startswith("Bumper"), False, tuple(t(f"Switch {n[:-1]}", n[-1]) for n in needs),
                       tuple(w(f"BS {n[:-1]}", (f"OS Switch {n[:-1]}",)) for n in needs), (), None)


class BumperSide(unittest.TestCase):
    """Ruling 14: kept routes split at Switch 5 (Normal clear); on the Normal side Mast A goes on through Switches 7
    and 9 Normal, Bumper X leaves it at Switch 7, Bumper Y at Switch 9, and Mast C does not cross Switch 7."""

    def setUp(self):
        self.a, self.x = _route("Mast A", "5N", "7N", "9N"), _route("Bumper X", "5N", "7R")
        self.y, self.b = _route("Bumper Y", "5N", "7N", "9R"), _route("Mast B", "5R")
        self.c = _route("Mast C", "5N", "9N")

    def test_the_switch_where_each_bumper_route_leaves_the_mast_routes(self):
        kept = [self.a, self.x, self.y, self.b]
        split = RULES.find_split(kept)
        assert split is not None
        self.assertEqual((split.switch, split.clear), ("Switch 5", "N"))
        self.assertEqual(BUMPER.leaves(kept, split.switch, split.clear),
                         [BUMPER.Leave("Switch 7", "N", ("Bumper X",)), BUMPER.Leave("Switch 9", "N", ("Bumper Y",))])
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual(added, [RULES.Check("Switch 7", "N", "Approach", "bumper side: Normal clear, Reverse Approach"),
                                 RULES.Check("Switch 9", "N", "Approach", "bumper side: Normal clear, Reverse Approach")])
        for r, shown in ((self.x, "Approach"), (self.y, "Approach"), (self.a, "Clear"), (self.b, "Approach")):
            self.assertEqual(RULES.lcos_outcome(r, (), own + added, {}), shown, r.dest)
        self.assertEqual(diffs, [])

    def test_a_route_that_does_not_cross_the_switch_is_a_difference_unless_it_shows_approach_anyway(self):
        kept = [self.a, self.x, self.c, self.b]
        split = RULES.find_split(kept)
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual([c.name for c in added], ["Switch 7"])
        # Mast C shows Clear and does not cross Switch 7: listed; Mast B is already Approach from Switch 5: not
        self.assertEqual([d["kind"] for d in diffs], ["bumper_side_check"])
        self.assertEqual(diffs[0]["text"], "LCOS: Switch 7 is checked to show Approach toward Bumper X, so it also "
                                           "drops this head to Approach toward Mast C while Switch 7 is Reverse; JMRI "
                                           "does not.")

    def test_no_mast_on_the_clear_side_adds_nothing(self):
        kept = [self.x, self.y, _route("Bumper Z", "5R")]
        split = RULES.find_split(kept)
        assert split is not None
        self.assertEqual(BUMPER.leaves(kept, split.switch, split.clear), [])
        self.assertEqual(RULES.bumper_side_checks(kept, [], split), ([], []))

    def test_no_split_adds_nothing(self):
        self.assertEqual(RULES.bumper_side_checks([self.a, self.x], [], None), ([], []))

    def test_a_switch_already_checked_is_not_checked_twice(self):
        kept = [self.a, self.x, self.b]
        split = RULES.find_split(kept)
        own = [RULES.Check("Switch 7", "N", "Stop")]
        self.assertEqual(RULES.bumper_side_checks(kept, own, split), ([], []))

    def test_a_bumper_route_that_does_not_cross_the_switch_is_not_a_difference(self):
        # Bumper W never leaves Mast A (it names no switch past the split), so the Switch 7 check drops it to Approach
        # while Switch 7 is Reverse; JMRI shows Approach toward a bumper anyway, so it is not listed
        kept = [self.a, self.x, _route("Bumper W", "5N"), self.b]
        split = RULES.find_split(kept)
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual([c.name for c in added], ["Switch 7"])
        self.assertEqual(diffs, [])

    def test_a_switch_already_checked_the_other_way_stops(self):
        kept = [self.a, self.x, self.b]
        split = RULES.find_split(kept)
        own = [RULES.Check("Switch 7", "R", "Stop")]
        with self.assertRaisesRegex(BUMPER.BumperSideError, "Switch 7 is already checked clear R"):
            RULES.bumper_side_checks(kept, own, split)

    def test_bumper_routes_leaving_one_switch_both_ways_stop(self):
        kept = [_route("Mast M", "5N", "6N", "8N"), _route("Mast P", "5N", "6R", "8R"),
                _route("Bumper X", "5N", "6N", "8R"), _route("Bumper Y", "5N", "6R", "8N")]
        with self.assertRaisesRegex(BUMPER.BumperSideError, "Switch 8 on both sides"):
            BUMPER.leaves(kept, "Switch 5", "N")

    def test_a_clear_side_that_is_not_n_or_r_stops(self):
        with self.assertRaisesRegex(BUMPER.BumperSideError, "is not N or R"):
            BUMPER.leaves([self.a], "Switch 5", "X")  # type: ignore[arg-type]


class KeptRoutes(unittest.TestCase):
    def route(self, dest: str, need: str):
        return RULES.Route(dest, False, False, (SNAP.Turnout("Switch 1", need),), (), (), None)

    def test_a_tie_keeps_main_on_top_and_diverged_on_the_bottom(self):
        lit = [self.route("A", "N"), self.route("B", "R")]
        m = mast("Mast 2L", "two-searchlight", TWO.format("2L"), "1")
        top, bottom = RULES.heads_of(m)
        self.assertEqual([r.dest for r in RULES.kept_routes(m, top, lit)], ["A"])
        self.assertEqual([r.dest for r in RULES.kept_routes(m, bottom, lit)], ["B"])


class DisabledPairs(unittest.TestCase):
    """A pair stored disabled is no route, except a Digicon mast's: the build disables those on purpose."""

    def doc(self, digicon: frozenset) -> dict:
        snap = snapshot()
        for p in snap["pairs"]:
            if (p["source"], p["dest"]) in (("Mast 8RA", "Mast 24RB"), ("Mast 8RB", "Mast 34R")):
                p["enabled"] = False
        plan = {("Mast 2L", "B"): RULES.PlanHead(4, 435, ("OU3-4", "OU3-5", "OU3-6"))}
        return RULES.build(RULES.Inputs(snap, MASTS, plan, {}, {}, {"BS Switch 1": (4, 2)}, digicon=digicon))

    @staticmethod
    def dests(doc: dict, name: str) -> list[str]:
        return [r["dest"] for r in next(m for m in doc["masts"] if m["mast"] == name)["all"]]

    def test_a_digicon_sources_disabled_pair_is_a_route_with_a_note(self):
        doc = self.doc(frozenset({"Mast 8RA"}))
        self.assertEqual(sorted(self.dests(doc, "Mast 8RA")), ["Mast 24RB", "Mast 32R"])
        m = next(m for m in doc["masts"] if m["mast"] == "Mast 8RA")
        route = next(r for r in m["all"] if r["dest"] == "Mast 24RB")
        self.assertTrue(route["digicon"])
        self.assertEqual(route["aspect_source"], "rule")
        self.assertEqual((route["next_clear"], route["next_stop"]), (None, "Approach"))   # Mast 24RB has no pairs: always at Stop
        self.assertIn("Toward Mast 24RB: JMRI runs this pair through signal_coordinator (Digicon), not ABS.", m["notes"])
        self.assertFalse(next(r for r in m["all"] if r["dest"] == "Mast 32R")["digicon"])

    def test_any_other_sources_disabled_pair_is_still_dropped(self):
        doc = self.doc(frozenset({"Mast 8RA"}))
        self.assertEqual(self.dests(doc, "Mast 8RB"), ["Mast 32R"])
        self.assertEqual(self.dests(self.doc(frozenset()), "Mast 8RA"), ["Mast 32R"])


class Setups(unittest.TestCase):
    def test_setup_from_the_lamps_jmri_shows(self):
        self.assertEqual(RULES.setup_of(["red"]).map, {"Stop": "red", "Clear": "red"})
        self.assertEqual(RULES.setup_of([]).type, "STOP/CLEAR")
        ry = RULES.setup_of(["red", "yellow"])
        self.assertEqual((ry.type, ry.wire, ry.shows("Clear")), ("STOP/APPROACH/CLEAR", ["red", "yellow"], "Approach"))
        full = RULES.setup_of(["yellow", "green"])
        self.assertEqual((full.wire, full.shows("Clear")), (["red", "yellow", "green"], "Clear"))

    def test_ports_from_the_device_master_when_no_plan(self):
        dev = {"Head 32R": RULES.wiring.head_text("Node: 14 Signal: 1 | OU: 1 Ports: 4,5,6")}
        doc = RULES.build(RULES.Inputs(snapshot(), MASTS, {}, {}, {}, device_heads=dev))
        one = head(doc, "Mast 32R S")
        self.assertEqual(one["node"], "C14")
        self.assertEqual({k: one["ports"][k] for k in ("from", "signal", "uid", "packed")},
                         {"from": "device map", "signal": 1, "uid": 33, "packed": 1433})
        self.assertEqual(one["signal"]["free_pins"], ["C14-OU1-5", "C14-OU1-6"])

    def test_head_text_parses_only_a_heads_wiring(self):
        self.assertEqual(RULES.wiring.head_text("Node: 14 Signal: 0 | OU: 1 Ports: 1,2,3"),
                         RULES.wiring.HeadText(14, 0, ("OU1-1", "OU1-2", "OU1-3")))
        self.assertIsNone(RULES.wiring.head_text("Node: 4 Turnout: 0 | OU: 1 Ports: 1,2"))
        self.assertIsNone(RULES.wiring.head_text(""))


class RepoHeads(unittest.TestCase):
    """Ruling 12 on the repo's own data: the heads the project page names."""
    doc: dict
    @classmethod
    def setUpClass(cls):
        cls.doc = RULES.build(RULES.load_inputs())

    def heads(self, wire: list[str], level: int | None = None) -> list[str]:
        return [h["id"] for h in self.doc["heads"]
                if h["signal"]["wire"] == wire and (level is None or h["level"] == level)]

    def test_2l_t_and_40la_t(self):
        two, forty = head(self.doc, "Mast 2L T"), head(self.doc, "Mast 40LA T")
        self.assertEqual((two["signal"]["map"]["Clear"]["lamp"], two["signal"]["free_pins"]), ("yellow", []))
        self.assertEqual(two["signal"]["map"]["Clear"]["pin"], "C4-OU3-2")
        self.assertTrue(forty["signal"]["pinned_red"])
        self.assertEqual((forty["signal"]["map"]["Clear"]["pin"], forty["signal"]["free_pins"]), ("C11-OU2-1", []))

    def test_each_placed_head_has_only_the_pins_it_lights(self):
        """docs/wiring/README.md: 1 pin pinned red, 2 red and yellow, otherwise 3; none reserved. Every head has a node
        and a pin for each lamp it wires."""
        for h in self.doc["heads"]:
            if h["level"] == 1:
                with self.subTest(head=h["id"]):
                    self.assertTrue(h["ports"], "no pins")
                    self.assertEqual(len([p for p in "ABC" if p in h["ports"]]), len(h["signal"]["wire"]))
                    self.assertEqual(h["signal"]["free_pins"], [])
                    self.assertTrue(all(a["pin"] for a in h["signal"]["map"].values()))

    def test_c4_board_plan(self):
        """2R on OU3-3, OU3-7 and OU3-8 around 2L B; 6R on the new OU5; signals in board order (docs/wiring/README.md)."""
        def pins(head_id: str) -> tuple[int, list[str]]:
            p = head(self.doc, head_id)["ports"]
            return p["signal"], [p[x]["pin"] for x in "ABC" if x in p]
        self.assertEqual(pins("Mast 2R S"), (3, ["C4-OU3-3", "C4-OU3-7", "C4-OU3-8"]))
        self.assertEqual(pins("Mast 6R T"), (7, ["C4-OU5-1", "C4-OU5-2", "C4-OU5-3"]))
        self.assertEqual(pins("Mast 6R B"), (8, ["C4-OU5-4", "C4-OU5-5", "C4-OU5-6"]))
        self.assertEqual(pins("Mast 6LB S"), (0, ["C4-OU2-1", "C4-OU2-2", "C4-OU2-3"]))

    def test_red_only_and_red_yellow_counts(self):
        self.assertEqual(self.heads(["red"], 1), ["Mast 40LA T"])
        self.assertEqual(self.heads(["red", "yellow"], 1), ["Mast 2L T"])
        self.assertEqual(len(self.heads(["red"])), 11)
        self.assertEqual(len(self.heads(["red", "yellow"])), 6)

    def test_34l_b_stays_red_toward_8la_and_yellow_to_the_bumpers(self):
        # Ruling 13: Switch 13 checked, Stop when Normal (toward 8LA); Switch 23 clear Reverse, so the EH bumper
        # routes are yellow; no case left where JMRI is red and LCOS green.
        h = head(self.doc, "Mast 34L B")
        got = {t["name"]: (t["clear"], t["otherwise"]) for t in h["lcos"]["turnouts"]}
        self.assertEqual((got["Switch 13"], got["Switch 23"]), (("R", "Stop"), ("R", "Approach")))
        self.assertFalse([r["dest"] for r in h["routes"] for c in ("next_clear", "next_stop")
                          if r["jmri"][c] and r["jmri"][c]["head"] == "Stop" and r["lcos"][c] == "Clear"])
        self.assertEqual(h["compare"]["less_restrictive"], 0)
        node = next(n for n in self.doc["nodes"] if n["id"] == h["node"])
        self.assertEqual(node["compare"]["cases"],
                         sum(x["compare"]["cases"] for x in self.doc["heads"] if x["mast"] in node["masts"]))


class UnplacedStagingHeads(unittest.TestCase):
    """check() refuses a staging head with no node, but the restored 2R and 6R heads until C4's board plan."""
    @staticmethod
    def doc(head_id: str) -> dict:
        head = {"id": head_id, "level": 1, "node": "", "routes": [], "lcos": {"blocks": []}}
        return {"heads": [head], "nodes": [], "masts": []}

    def test_a_staging_head_with_no_node_fails(self):
        self.assertEqual(RULES.check(self.doc("Mast 8RA S")), ["Mast 8RA S: a staging head with no LCOS node"])

    def test_every_staging_head_has_a_node(self):
        """C4's board plan placed Masts 2R and 6R (docs/wiring/README.md), so no staging head is exempt."""
        self.assertEqual(RULES.NOT_ON_A_BOARD_YET, frozenset())
        self.assertEqual(RULES.check(self.doc("Mast 2R S")), ["Mast 2R S: a staging head with no LCOS node"])

    def test_an_exempt_head_is_let_off_and_must_leave_the_set_once_placed(self):
        with mock.patch.object(RULES, "NOT_ON_A_BOARD_YET", frozenset({"Mast 2R S"})):
            self.assertEqual(RULES.check(self.doc("Mast 2R S")), [])
            doc = self.doc("Mast 2R S")
            doc["heads"][0]["node"] = "C4"
            self.assertEqual(RULES.check(doc), ["Mast 2R S: has a node, remove it from NOT_ON_A_BOARD_YET"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SheetColumns(unittest.TestCase):
    """The sheet page's sortCols under node: a column labelled with its lamp ("Clear (yellow)") sorts by its aspect."""
    def test_a_lamp_labelled_column_sorts_as_its_aspect(self):
        page = (ROOT / "www/library/lcos-sheets.html").read_text(encoding="utf-8")
        rank = re.search(r"var RANK = \{[^}]*\};", page)
        sort = re.search(r"function sortCols\(cols\) \{.*?\n      \}\n", page, re.S)
        assert rank and sort
        cols = [{"asp": "Stop"}, {"asp": "Approach"}, {"asp": "Clear (yellow)", "rank": "Clear"}]
        js = (rank.group(0) + sort.group(0) +
              f"process.stdout.write(JSON.stringify(sortCols({json.dumps(cols)}).map(c => c.asp)));")
        out = subprocess.run([shutil.which("node") or "node", "-e", js], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), ["Clear (yellow)", "Approach", "Stop"])


if __name__ == "__main__":
    unittest.main()
