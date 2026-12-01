"""sml_snapshot.py and lcos_head_rules.py: the SML snapshot from a fixture twin run (turnout needs, sensors by user
name, clear aspects, dropped pairs, the stale check), and the per-head LCOS rules on Mast 2L: which routes each head
carries, Stop and Approach blocks, the bumper difference and the one-position-per-switch difference."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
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
    plan = {("Mast 2L", "B"): RULES.PlanHead(4, 435, ("OU3-4", "OU3-5", "OU3-6"))}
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

    def test_top_head_carries_only_w1_at_approach(self):
        self.assertEqual([r["dest"] for r in self.top["routes"]], ["Bumper W-1"])
        r = self.top["routes"][0]
        self.assertIsNone(r["jmri"]["next_clear"])
        self.assertEqual(r["jmri"]["next_stop"], {"aspect": "Approach", "head": "Approach"})

    def test_bottom_head_carries_w2_and_the_two_8r_masts(self):
        self.assertEqual(sorted(self.routes), ["Bumper W-2", "Mast 8RA", "Mast 8RB"])
        self.assertEqual(self.routes["Bumper W-2"]["jmri"]["next_stop"]["aspect"], "Diverging Approach")
        for dest in ("Mast 8RA", "Mast 8RB"):
            self.assertEqual(self.routes[dest]["jmri"]["next_clear"], {"aspect": "Diverging Clear", "head": "Clear"})
            self.assertEqual(self.routes[dest]["jmri"]["next_stop"],
                             {"aspect": "Diverging Approach", "head": "Approach"})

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

    def test_bumper_difference(self):
        kinds = [d for d in self.top["differences"] if d["kind"] == "bumper"]
        self.assertEqual(len(kinds), 1)
        self.assertIn("Bumper W-1", kinds[0]["text"])
        self.assertEqual(self.top["routes"][0]["lcos"], {"next_clear": None, "next_stop": "Clear"})

    def test_head_settings_and_switch_differences(self):
        needs = {t["name"]: t["need"] for t in self.bottom["lcos"]["turnouts"]}
        self.assertEqual(needs, {"Switch 3": "R", "Switch 1": "N/R", "Switch 5": "N/R"})
        kinds = [d["kind"] for d in self.bottom["differences"]]
        self.assertEqual(kinds.count("turnout_both_ways"), 2)
        self.assertIn("turnout_every_route", kinds)          # Switch 3 R, needed only toward W-2
        sets = {b["sensor"]: b["set"] for b in self.bottom["lcos"]["blocks"]}
        self.assertEqual(sets["BS W-2"], "Stop")
        self.assertEqual(sets["BS Barn"], "Approach")
        self.assertIn("LCOS: BS W-2 stops this head on every route; JMRI only toward Bumper W-2.",
                      [d["text"] for d in self.bottom["differences"]])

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
        self.assertEqual(w1["heads"], ["T"])


if __name__ == "__main__":
    unittest.main()
