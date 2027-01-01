"""hartlib.layout.railroad: the fact files load once into typed objects, by layer, and every invariant between them holds."""

import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as _devices  # noqa: E402
from hartlib.layout import layer_files, railroad as R, railroad_layers  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from master_edit import change, drop  # noqa: E402
from railroad_copy import DATA_FILES, REPO, Copy  # noqa: E402


class RepoData(unittest.TestCase):
    def test_the_repo_facts_load_and_hold_but_for_the_known_problems(self) -> None:
        rr = R.Railroad()
        self.assertEqual(rr.switches[9].legs[0].closed, "Track EH-2")
        self.assertEqual(rr.switches[1].hardware, "M2T408")
        self.assertEqual(rr.main_upper_switches["125"].cp, "CP 123")
        self.assertEqual(rr.main_upper_switches["103"].cp, "")
        self.assertEqual(rr.device_map.occupancy["OS Switch 101"].jmri_name, "IS:HART:C3:B:OS101")
        self.assertEqual(rr.device_map.turnouts["107"].jmri_name, "IT:HART:C3:107")
        self.assertEqual(rr.hands["123"].hand, "R")
        # 18 home masts and 14 virtual destination masts on the main level
        self.assertEqual(len([r for r in rr.masts if r["level"] in (2, 3)]), 32)
        self.assertEqual(len(rr.masts), 62)  # with the lower level's 30, one file
        fails, known = R.run_check(rr)
        self.assertEqual(fails, [])
        self.assertEqual(known, [])

    def test_every_known_message_names_a_registered_invariant(self) -> None:
        names = {i.name for i in R.INVARIANTS}
        self.assertEqual({m.split(":", 1)[0] for m in R.KNOWN} - names, set())

    def test_the_sources_are_the_files_the_builders_name(self) -> None:
        from hartlib.layout import level_masts

        self.assertEqual(REPO.masts, level_masts.PATH)
        self.assertEqual(REPO.devices, _devices.MASTER)
        self.assertEqual(REPO.tables, paths.TABLES_XML)
        for name in DATA_FILES:
            self.assertTrue(getattr(REPO, name).is_file(), name)


class Layers(unittest.TestCase):
    """A Railroad built up to a layer refuses the layers the pipeline writes after it."""

    def test_a_later_layer_is_refused(self) -> None:
        rr = R.Railroad(upto="inputs")
        rr.plan_overrides  # an input: allowed
        for attr, writer in (
            ("hands", "build_hands.py"),
            ("device_map", "build_device_map.py"),
            ("masts", "build_masts.py"),
            ("tables", "build_tables.py"),
        ):
            with self.subTest(attr=attr), self.assertRaisesRegex(R.LayerError, writer):
                getattr(rr, attr)
        dm = R.Railroad(upto="device_map")
        self.assertTrue(dm.device_map.rows)
        with self.assertRaises(R.LayerError):
            dm.masts

    def test_check_runs_only_the_invariants_of_the_layers_read(self) -> None:
        ran = {p.invariant for p in R.Railroad(upto="inputs").check()}
        later = {i.name for i in R.INVARIANTS if R.LAYERS.index(i.layer) > 0}
        self.assertEqual(ran & later, set())
        fails, _ = R.run_check(R.Railroad(upto="inputs"))
        self.assertEqual(fails, [], "a KNOWN entry of a later layer is not stale when that layer is not read")

    def test_an_unknown_layer_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            R.Railroad(upto="schematic")

    def test_each_file_is_read_once(self) -> None:
        rr = R.Railroad(upto="device_map")
        self.assertIs(rr.device_map, rr.device_map)
        self.assertIs(rr.lower_level_devices, rr.lower_level_devices)


class Invariants(Copy):
    """Each invariant finds what it is for in an edited copy, and nothing in the repo's files but KNOWN."""

    def test_the_copy_is_clean(self) -> None:
        for inv in R.INVARIANTS:
            if inv.layer != "tables":
                with self.subTest(invariant=inv.name):
                    self.assertEqual([p for p in self.problems(inv.name) if f"{inv.name}: {p}" not in R.KNOWN], [])

    def test_switch_numbers(self) -> None:
        # switches.csv itself refuses a number on two levels (read_switch_rows); a control point can still list one
        self.edit("interlockings", '2,,"115,121",', '2,CP 115,"115,121,9",')
        self.edit("interlockings", "cp:123,2,,", "cp:123,2,CP 124,")
        self.edit("interlockings", '1,Brick,"1,3"', '1,Brick,"1,3,99"')
        got = self.problems("switch-numbers")
        self.assertIn("Switch 9 is a switch of levels 1 (switches.csv) and 2 (interlockings.csv)", got)
        self.assertTrue(any("CP 124 is named CP 123 by its lowest switch" in p for p in got), got)
        self.assertTrue(
            any("level 1 interlocking Brick lists Switch 99, which is no level 1 switch" in p for p in got), got
        )
        self.edit("interlockings", "2,CP 124,", "3,CP 124,")
        self.edit("interlockings", '2,,"107,', '2,CP 107,"123,107,')
        self.assertTrue(
            any(
                "level 2 interlocking CP 107 lists Switch 123, which is no level 2 switch" in p
                for p in self.problems("switch-numbers")
            ),
            self.problems("switch-numbers"),
        )

    def test_switches_csv_rows_match_the_main_and_upper_switches(self) -> None:
        """Every main and upper switch has rows in switches.csv, on its control point's level, and no row is for a
        number that is no main or upper switch."""
        self.edit("switches", "2,107,107,", "3,107,107,")
        self.edit("switches", "2,123,123,,,,R,plan,,,,,,,,\n", "")
        self.append("switches", "3,299,299,,,,,,,,,,,")
        got = self.problems("switch-numbers")
        self.assertTrue(any("Switch 107 is level 3, its control point CP 107 level 2" in p for p in got), got)
        self.assertIn("Switch 123 (CP 123, level 2): no row in switches.csv", got)
        self.assertTrue(any("Switch 299 is in no main or upper control point and gives no area" in p for p in got), got)

    def test_lcos_nodes(self) -> None:
        self.edit("switches", "2,103,103,,,,L,plan,North,", "2,103,103,,,,L,plan,Attic,")
        self.edit("lcos_nodes", "1,Peninsula,4,", "2,Peninsula,4,")  # a lower level node given to the main level
        self.edit("lcos_nodes", "1,North,12,", "1,North,62,")  # and one that the lower level uses, left out
        got = self.problems("lcos-nodes")
        self.assertIn("no main or upper node in lcos_nodes.csv for Attic (switches 103)", got)
        self.assertTrue(
            any("node 4 is level 2, but it is the lower level's (turnout Switch 1 (M2T408))" in p for p in got), got
        )
        self.assertTrue(
            any(p.startswith("lower level node 12 (") and "is not in lcos_nodes.csv" in p for p in got), got
        )

    def test_the_committed_nodes_hold(self) -> None:
        """lcos_nodes.csv lists every level's nodes: the lower level's as built, main and upper's to hand out."""
        self.assertEqual(self.problems("lcos-nodes"), [])
        nodes = R.Railroad(self.src, upto="inputs").lcos_nodes
        self.assertEqual({n.node for n in nodes if n.level == 1}, {0, 1, 2, 3, 4, 5, 11, 12, 13})

    def test_a_staging_rows_node_is_its_addresss(self) -> None:
        """The node of a packed address in a lower level system name (a head inside a mast's too) is the row's node."""
        self.assertEqual(self.problems("lcos-nodes"), [])
        change(self.src.devices, ("1", "turnout", "Switch 1"), node="3")
        change(self.src.devices, ("1", "mast", "Mast 6LB"), node="12")
        got = self.problems("lcos-nodes")
        self.assertTrue(any("turnout Switch 1 is on node 3, but its address M2T408 is node 4's" in p for p in got), got)
        self.assertTrue(any("mast Mast 6LB is on node 12, but its address IH432 is node 4's" in p for p in got), got)

    def test_staging_devices(self) -> None:
        self.add_lower_level_row(
            layer="turnout",
            role="turnout",
            user_name="Switch 997",
            jmri_name="IT:HART:C3:997",
            system_name="M2T408",
            dcc="100",
        )
        got = self.problems("staging-devices")
        # the added row is hand-kept, so it comes first in the master
        self.assertTrue(any("DCC 100 is Switch 997 and Switch 1" in p for p in got), got)
        self.assertTrue(any("turnouts Switch 997 and Switch 1 are both M2T408" in p for p in got), got)
        self.assertEqual(len(got), 2, got)  # an LCC alias carries its turnout's DCC address: no clash
        drop(self.src.devices, ("1", "turnout", "Switch 997"))
        change(self.src.devices, ("1", "turnout", "Switch 1"), dcc="")
        self.assertIn(
            "Switch 1 (switches.csv): devices.csv has no lower level turnout row with a system_name and dcc",
            self.problems("staging-devices"),
        )

    def test_a_staging_mast_on_a_block_staging_has_not(self) -> None:
        self.edit("masts", "1,Mast 2R,st:brick,1,Track Main West,", "1,Mast 2R,st:brick,1,Track Nowhere,")
        self.assertIn(
            "masts.csv: Mast 2R: block Track Nowhere is no level 1 block row of the device master",
            self.problems("masts"),
        )

    def test_staging_blocks(self) -> None:
        # a leg's ID is a device of the master (read_switch_rows), but here an occupancy, not a block
        self.edit("switches", "1,1,,os:1,os:3,block:1C-5A,", "1,1,,os:1,os:3,det:os:3,")
        self.assertIn(
            "Switch 1 (switches.csv): thrown leg BS Switch 3 is no lower level block row of the device master",
            self.problems("staging-blocks"),
        )

    def test_plan_overrides(self) -> None:
        data = layer_files.read("plan_overrides", "main_upper", self.src.plan_overrides.parent)
        old = next(k for k, v in R.read_plan_overrides(self.src.plan_overrides).relabel.items() if v == "107")
        places = next(e for e in data["edits"] if e["op"] == "relabel")["places"]
        next(p for p in places if p["label"] == "107")["label"] = "999"
        data["edits"].append({"op": "move", "switch": "T0"})
        layer_files.write({("plan_overrides", "main_upper"): data}, self.src.plan_overrides.parent)
        got = self.problems("plan-overrides")
        self.assertIn(f"plan_overrides.json[main_upper]: relabel {old!r} -> '999': 999 is no main or upper switch", got)
        self.assertIn("Switch 107 (CP 107): no plan switch is relabelled to it in plan_overrides.json[main_upper]", got)
        self.assertIn("plan_overrides.json[main_upper]: move edit names 'T0', which the relabel does not rename", got)

    def test_block_lengths_rows_are_device_ids(self) -> None:
        """naming-layers step 5: a block_lengths.csv row's (level, id) is a block of the device master, and a
        measured row names a row of it (ADR-039 lane L8)."""
        self.assertEqual([p for p in self.problems("staging-blocks") if "block_lengths" in p], [])
        self.assertEqual(R.Railroad(self.src).block_lengths["Track W-1"].id, "block:3B-end")
        self.edit("block_lengths", "1,block:3C-end,", "1,block:3Z-end,")
        got = self.problems("staging-blocks")
        self.assertIn("block_lengths.csv line 3: block:3Z-end is no level 1 block row of the device master", got)

    def test_hands(self) -> None:
        self.append("switches", "3,299,299,,,,L,owner,,,,,,test")
        got = self.problems("hands")
        self.assertTrue(any("299 is no label the plan's relabel gives" in p for p in got), got)
        self.assertTrue(any("299 is no main or upper switch" in p for p in got), got)

    def test_device_map(self) -> None:
        drop(self.src.devices, self.key("turnout", "Switch 103"))
        change(self.src.devices, self.key("turnout", "Switch 107"), level="3")
        got = self.problems("device-map")
        self.assertIn("Switch 103 (local, level 2): no turnout row in devices.csv", got)
        self.assertTrue(
            any("Switch 107 is level 3 local, the control points say level 2 CP 107" in p for p in got), got
        )

    def test_device_map_nodes_dcc_and_names(self) -> None:
        """The DCC addresses, system names and LCC aliases of every level are check_device_master.py's
        (jmri/build/schematic/tests/test_check_device_master.py)."""
        change(self.src.devices, self.key("turnout", "Switch 101"), node="99")
        change(self.src.devices, self.key("head", "Head 108R Top"), jmri_name="IH:HART:C3:108RX_Top")
        got = self.problems("device-map")
        self.assertTrue(any("turnout Switch 101 is on node 99, no level 2 node" in p for p in got), got)
        self.assertTrue(any("head Head 108R Top: jmri_name 'IH:HART:C3:108RX_Top'" in p for p in got), got)

    def test_a_head_may_be_on_the_other_levels_node_of_its_zone_only(self) -> None:
        """Main and upper nodes are not kept apart within a zone (docs/wiring/README.md): Head 108R Top (level 2, CP 107,
        West) may go on upper West node 23, never on upper North node 22 (both given to level 3 in this copy)."""
        self.upper_nodes()
        change(self.src.devices, self.key("head", "Head 108R Top"), node="23")
        got = self.problems("device-map")
        self.assertFalse(any("Head 108R Top is on node 23" in p for p in got), got)
        change(self.src.devices, self.key("head", "Head 108R Top"), node="22")
        got = self.problems("device-map")
        self.assertTrue(any("head Head 108R Top is on node 22, no level 2 node" in p for p in got), got)

    def upper_nodes(self) -> None:
        """Nodes 22 and 23 added to the copy on level 3: the committed list has no node on it."""
        self.append("lcos_nodes", "node:north-upper-a,3,North,22,test")
        self.append("lcos_nodes", "node:west-upper-a,3,West,23,test")

    def test_a_detector_may_be_on_the_other_levels_node_of_its_zone_only(self) -> None:
        self.upper_nodes()
        change(self.src.devices, self.key("occupancy", "BS Switch 107"), node="23")
        got = self.problems("device-map")
        self.assertFalse(any("BS Switch 107 is on node 23" in p for p in got), got)
        change(self.src.devices, self.key("occupancy", "BS Switch 107"), node="22")
        got = self.problems("device-map")
        self.assertTrue(any("occupancy BS Switch 107 is on node 22, no level 2 node" in p for p in got), got)

    def test_a_helix_block_is_never_on_a_staging_node(self) -> None:
        """A helix block may sit on either main or upper node, never on one of the lower level's (as built)."""
        change(self.src.devices, self.key("occupancy", "BS Helix Outer"), node="11")
        got = self.problems("device-map")
        self.assertTrue(any("occupancy BS Helix Outer is on node 11, no level 2 node" in p for p in got), got)

    def test_device_map_finds_clashes_and_missing_aliases_before_the_tables(self) -> None:
        """The rows of every level are held to each other at the device_map layer (railroad check --upto
        device_map), before tables.xml is built."""
        change(self.src.devices, self.key("turnout", "Switch 101"), system_name="M2T408", dcc="100")
        drop(self.src.devices, self.key("turnout", "DCC Switch 103"))
        got = self.problems("device-map", upto="device_map")
        self.assertTrue(
            any(
                re.search(r"Switch 101 \(level 2, turnout\): dcc '100' is Switch 1 \(level 1, turnout\)'s as well", p)
                for p in got
            ),
            got,
        )
        self.assertTrue(
            any(
                re.search(
                    r"Switch 101 \(level 2, turnout\): system_name 'M2T408' is Switch 1 \(level 1, turnout\)'s", p
                )
                for p in got
            ),
            got,
        )
        self.assertTrue(
            any(re.search(r"Switch 103 \(level 2, turnout\): 0 LCC aliases carry its DCC address", p) for p in got), got
        )

    def test_name_clash(self) -> None:
        """The lower level switches' DCC addresses are aliases "DCC <n>", not "Switch <n>": an alias
        named like a main level turnout would rename it in a rename pass."""
        self.assertEqual(self.problems("name-clash", upto="device_map"), [])
        # a lower level row named like a main turnout is the clash
        self.add_lower_level_row(
            layer="turnout",
            role="turnout",
            user_name="Switch 107",
            jmri_name="IT:HART:C1:107",
            system_name="M2T1208",
            dcc="107",
        )
        got = self.problems("name-clash", upto="device_map")
        self.assertEqual(len(got), 1, got)
        self.assertEqual(
            got[0],
            "devices.csv: Switch 107 (level 1, turnout): lower level turnout Switch 107 is "
            "level 2 turnout Switch 107 as well",
        )

    def test_level_masts(self) -> None:
        self.edit("masts", "Mast 110LA,cp:107,109,Track 109-115,", "Mast 110LA,cp:107,125,Track Nowhere,")
        got = self.problems("masts")
        self.assertIn("masts.csv: Mast 110LA faces Track Nowhere, which is no device map block", got)
        self.assertIn("masts.csv: Mast 110LA protects Switch 125, which is not in CP 107", got)
        lines = self.src.masts.read_text(encoding="utf-8").splitlines(keepends=True)
        self.src.masts.write_text("".join(l for l in lines if not l.startswith("2,Mast 108R,")), encoding="utf-8")
        self.assertIn("masts.csv: device map mast Mast 108R has no row", self.problems("masts"))

    def test_tables(self) -> None:
        rr = R.Railroad(self.src)
        self.assertEqual(R.INVARIANTS[-1].run(rr), [])  # the checkout's tables.xml holds them all
        t = rr.tables
        t.turnouts.pop("Switch 1")
        t.turnouts["Switch 107"] = "IT107"  # devices.csv's rows: check_device_master.py's, every level
        got = R.INVARIANTS[-1].run(rr)
        self.assertEqual(got, ["Switch 1 (switches.csv): no turnout Switch 1 in tables.xml"])

    def test_tables_masts_of_every_level(self) -> None:
        rr = R.Railroad(self.src)
        t = rr.tables
        t.masts.pop("Mast 2L")
        t.masts["Mast 110LA"] = "IF$x"
        got = R.INVARIANTS[-1].run(rr)
        self.assertTrue(
            any(p.startswith("masts.csv: Mast 2L: tables.xml has no such mast, the file says IF$") for p in got), got
        )
        self.assertTrue(
            any(p.startswith("masts.csv: Mast 110LA: tables.xml has IF$x, the file says IF$") for p in got), got
        )

    def test_tables_staging_switches(self) -> None:
        rr = R.Railroad(self.src)
        rr.tables.turnouts.pop("Switch 3")
        rr.tables.blocks.discard("Track Brick-Plane")
        got = R.INVARIANTS[-1].run(rr)
        self.assertIn("Switch 3 (switches.csv): no turnout Switch 3 in tables.xml", got)
        self.assertIn("Switch 1 (switches.csv): no block Track Brick-Plane in tables.xml", got)


class Known(unittest.TestCase):
    def broken_rows(self) -> R.LowerLevelDevices:
        """The repo's lower level rows with one more turnout on Switch 1's DCC address."""
        path = R.Sources.under().devices
        rows = R.read_lower_level_rows(path) + [
            (
                999,
                {
                    **dict.fromkeys(R.LOWER_LEVEL_COLUMNS, ""),
                    "layer": "turnout",
                    "role": "turnout",
                    "user_name": "Switch 999",
                    "dcc": "100",
                },
            )
        ]
        return R.read_lower_level_devices(path, rows)

    def test_unknown_problems_fail_and_stale_known_entries_fail(self) -> None:
        rr = R.Railroad(upto="device_map")
        rr.__dict__["lower_level_devices"] = self.broken_rows()
        problem = (
            "staging-devices: devices_generated.csv: Switch 1 and Switch 999 (level 1, turnout): DCC 100 is "
            "Switch 1 and Switch 999"
        )
        fails, _ = R.run_check(rr, {})
        self.assertIn(problem, fails)
        fails, _ = R.run_check(rr, {problem: "test"})
        self.assertNotIn(problem, fails)
        fails, _ = R.run_check(R.Railroad(upto="device_map"), {**R.KNOWN, "device-map: nothing like this": "test"})
        self.assertEqual(fails, ["KNOWN entry no longer happens; remove it from KNOWN: device-map: nothing like this"])

    def test_the_command(self) -> None:
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(R.main(["check", "--upto", "inputs"]), 0)
            self.assertEqual(R.main(["invariants"]), 0)
        self.assertIn("railroad facts: 5 invariants up to inputs, 0 failure(s)", out.getvalue())
        self.assertIn("name-clash (device_map):", out.getvalue())


class VirtualNames(unittest.TestCase):
    ROLES = {"block": "track", "occupancy": "track", "head": "head"}

    def row(self, layer, user, jmri, role=None):
        """A row as build_device_map makes it, with the role its writer gives it."""
        role = role or self.ROLES.get(layer) or ("lcc_alias" if user.startswith("DCC ") else "turnout")
        return R.DeviceRow.from_dict(dict(level="2", layer=layer, user_name=user, jmri_name=jmri, role=role))

    def test_a_row_has_the_role_it_is_given_and_never_one_from_its_name(self) -> None:
        self.assertEqual(R.DeviceRow(level=2, layer="block", user_name="OS Switch 7", role="track").role, "track")
        given = R.DeviceRow.from_dict(dict(level=2, layer="turnout", user_name="DCC Switch 1", role="lcc_alias"))
        self.assertEqual(given.role, "lcc_alias")
        with self.assertRaisesRegex(R.FactsError, "level 2 turnout 'DCC Switch 1' has role ''"):
            R.DeviceRow.from_dict(dict(level=2, layer="turnout", user_name="DCC Switch 1"), line=7)
        with self.assertRaisesRegex(R.FactsError, "has role 'siding', not one of"):
            R.DeviceRow(level=2, layer="block", user_name="Track 1-3", role="siding")
        with self.assertRaises(TypeError):  # role is a field with no default
            R.DeviceRow(level=2, layer="head", user_name="Head 2L")

    def test_a_blocks_occupancy_row_is_found_by_its_blocks_column(self) -> None:
        occ = self.row("occupancy", "BS Odd Name", "IS:HART:C3:B:1-3")
        dm = R.DeviceMap(rows=[self.row("block", "Track 1-3", ""), replace(occ, blocks="Track 1-3")])
        self.assertEqual(dm.occupancy["Track 1-3"].user_name, "BS Odd Name")
        self.assertEqual(R.DeviceMap(rows=[occ]).occupancy, {})  # an occupancy row serving no block
        twice = R.DeviceMap(
            rows=[
                replace(occ, blocks="Track 1-3", line=4),
                replace(occ, user_name="BS 1-3", blocks="Track 1-3", line=9),
            ],
            path=Path("d.csv"),
        )
        with self.assertRaisesRegex(R.FactsError, "d.csv: occupancy BS Odd Name and BS 1-3 both serve block Track 1-3"):
            twice.occupancy  # noqa: B018

    def test_the_level_devices_naming_rule(self) -> None:
        ok = [
            self.row("block", "Track 1-3", ""),
            self.row("occupancy", "BS 1-3", "IS:HART:C3:B:1-3"),
            self.row("turnout", "Switch 1", "IT:HART:C3:1"),
            self.row("turnout", "DCC Switch 1", "IT:HART:C3:1"),
            self.row("head", "Head 2L", "IH:HART:C3:2L"),
        ]
        self.assertEqual(R.check_virtual_names(ok), [])
        bad = R.check_virtual_names(
            ok + [self.row("block", "Track 3-5", ""), self.row("turnout", "Switch 3", "IT:HART:C3:1")]
        )
        self.assertTrue(any("blocks and occupancy rows differ" in p for p in bad), bad)
        self.assertIn("turnout Switch 3: jmri_name 'IT:HART:C3:1', not IT:HART:C3:<switch number>", bad)
        self.assertIn("turnout rows: a virtual name is empty or given twice", bad)

    def test_the_rule_reads_ids_not_names(self) -> None:
        """Naming-layers step 13: a turnout's switch number comes from its id, a block's detector is det:<its id>,
        and a block, detector or mast the owner names keeps its generated virtual names (held to their form only)."""
        ok = [
            replace(self.row("block", "Track Coal Spur", ""), id="block:1B-end"),
            replace(self.row("occupancy", "BS 1 Spur", "IS:HART:C3:B:1_Spur"), id="det:block:1B-end"),
            replace(self.row("turnout", "Switch Coal", "IT:HART:C3:1"), id="switch:1"),
            replace(self.row("turnout", "DCC Switch Coal", "IT:HART:C3:1", role="lcc_alias"), id="dcc:1"),
            replace(self.row("head", "Head Coal", "IH:HART:C3:2L"), id="mast:1:B:west:single"),
        ]
        owner = {(2, "block:1B-end"), (2, "switch:1"), (2, "mast:1:B:west")}
        self.assertEqual(R.check_virtual_names(ok, owner), [])
        bad = R.check_virtual_names(ok)  # the same names taken as generated
        self.assertTrue(any(p.startswith("occupancy BS 1 Spur: jmri_name") for p in bad), bad)
        self.assertTrue(any("Head Coal" in p for p in bad), bad)
        self.assertFalse(any(p.startswith("turnout") for p in bad), bad)  # the number is the id's
        moved = R.check_virtual_names([ok[0], replace(ok[1], id="det:block:3A-end")] + ok[2:], owner)
        self.assertTrue(any("blocks and occupancy rows differ" in p for p in moved), moved)
        self.assertIn(
            "turnout Switch Coal: jmri_name 'IT:HART:C3:1', not IT:HART:C3:<switch number>",
            R.check_virtual_names([replace(ok[2], id="switch:3")], owner),
        )
        self.assertEqual(R.DeviceMap(rows=ok).turnouts, {"1": ok[2]})
        # paired row by row: a row with no id among rows with ids is named, not a reason to drop the ids
        mixed = R.check_virtual_names(
            ok + [self.row("block", "Track 3-5", ""), self.row("occupancy", "BS 3-5", "IS:HART:C3:B:3-5")], owner
        )
        self.assertEqual(mixed, ["rows with no id among rows with ids: block Track 3-5, occupancy BS 3-5"])
        # a swap (ADR-028): the owner's jmri_name on a turnout is a field device, held to no virtual rule
        swap = [replace(ok[2], jmri_name="M2T408")] + ok[3:]
        self.assertTrue(R.check_virtual_names(swap, owner))
        self.assertEqual(R.check_virtual_names(swap, owner, swapped={(2, "switch:1")}), [])
        # by the row's own column (naming-layers step 14): assignment field is a field device, its alias too
        field = [
            replace(ok[2], jmri_name="M2T408", assignment="field"),
            replace(ok[3], jmri_name="MTT120", assignment="field"),
        ] + ok[4:]
        self.assertEqual(R.check_virtual_names(field, owner), [])

    def test_a_block_or_occupancy_row_given_twice(self) -> None:
        """Two rows of one block (or of one occupancy sensor) are caught, not folded into one by a set."""
        ok = [self.row("block", "Track 1-3", ""), self.row("occupancy", "BS 1-3", "IS:HART:C3:B:1-3")]
        self.assertIn("block rows given twice: Track 1-3", R.check_virtual_names(ok + ok[:1]))
        self.assertIn("occupancy rows given twice: BS 1-3", R.check_virtual_names(ok + ok[1:]))


class SmallHelpers(Copy):
    """Public helpers and loaders the module split moves, held to their behaviour."""

    def test_natural_orders_numbers_as_numbers(self) -> None:
        self.assertEqual(sorted(["Switch 101", "Switch 9"], key=R.natural), ["Switch 9", "Switch 101"])

    def test_switch_number_of_a_label(self) -> None:
        self.assertEqual([R.switch_number(x) for x in ("129A", "223*", "7", "", None)], ["129", "223", "7", "", ""])

    def test_device_list_splits_and_trims(self) -> None:
        self.assertEqual(R.device_list(" Track 1; Track 2 ;;"), ["Track 1", "Track 2"])
        self.assertEqual(R.device_list(""), [])

    def test_device_facts_flags_a_stray_and_a_missing_fact(self) -> None:
        base = dict.fromkeys(R.DEVICE_COLUMNS, "")
        self.assertEqual(R.device_facts({**base, "layer": "turnout"}), [])
        self.assertIn("a turnout row has stop", R.device_facts({**base, "layer": "turnout", "stop": "yes"}))
        self.assertIn("a mast row names no facing block", R.device_facts({**base, "layer": "mast"}))
        mast = {**base, "layer": "mast", "facing": "Track 1", "dir": "east"}
        self.assertEqual(R.device_facts(mast), [])
        self.assertEqual(R.device_facts({**mast, "dir": "west"}), [])
        for bad in ("", "up", "West"):  # a mast's dir is east or west, never read from its name
            self.assertIn(f"dir {bad!r} is not one of east, west", R.device_facts({**mast, "dir": bad}))
        self.assertIn("a turnout row has dir", R.device_facts({**base, "layer": "turnout", "dir": "east"}))
        self.assertIn(
            "an occupancy row names no blocks", R.device_facts({**base, "layer": "occupancy", "detector": "none"})
        )

    def test_join_main_upper_stops_on_a_switch_in_both(self) -> None:
        rr = R.Railroad(self.src, upto="inputs")
        cps, local = rr.level_control_points, rr.local_switches
        joined = R.join_main_upper(cps, local)
        self.assertEqual(len(joined), sum(len(c.switches) for c in cps) + len(local))
        with self.assertRaises(R.FactsError):
            R.join_main_upper(cps, [replace(local[0], switch=cps[0].switches[0])])

    def test_switches_and_helix_tracks_load_from_the_checkout(self) -> None:
        rr = R.Railroad(self.src, upto="inputs")
        self.assertTrue(rr.switches)
        self.assertTrue(rr.helix_tracks)
        self.assertTrue(all(h.block.startswith("Track ") for h in rr.helix_tracks.values()))
        self.assertEqual(R.read_helix_tracks(self.src.plan_overrides), rr.helix_tracks)
        self.assertEqual([h.block for h in rr.helix_tracks.values()], ["Track Helix Outer", "Track Helix Inner"])

    def test_a_helix_track_named_twice_stops(self) -> None:
        self.edit("plan_overrides", '"125": "block:37B-helix"', '"125": "block:39B-helix"')
        with self.assertRaisesRegex(R.FactsError, "named 'Helix Outer'"):
            R.read_helix_tracks(self.src.plan_overrides)

    def test_sources_but_swaps_one_file(self) -> None:
        other = self.src.but(switches=Path("x.csv"))
        self.assertEqual(other.switches, Path("x.csv"))
        self.assertEqual(other.devices, self.src.devices)

    def test_a_layer_beyond_upto_is_refused(self) -> None:
        rr = R.Railroad(self.src, upto="inputs")
        self.assertTrue(rr.has("inputs") and not rr.has("hands"))
        with self.assertRaises(R.LayerError):
            rr.hands
        with self.assertRaises(ValueError):
            R.Railroad(self.src, upto="nope")

    def test_the_staging_rows_are_read_once(self) -> None:
        """lower_level_devices and switches both start from one read of the lower level's rows of devices.csv."""
        reads = []
        real = railroad_layers.read_lower_level_rows
        self.addCleanup(setattr, railroad_layers, "read_lower_level_rows", real)
        railroad_layers.read_lower_level_rows = lambda path: reads.append(path) or real(path)
        rr = R.Railroad(self.src, upto="inputs")
        self.assertTrue(rr.lower_level_devices)
        self.assertTrue(rr.switches)
        self.assertEqual(reads, [self.src.devices])
        self.assertTrue(R.switch_turnouts(self.src.devices, rr.lower_level_rows, [next(iter(rr.switches))]))
        self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()
