"""Naming-layers step 14: a main or upper device is swapped to a physical name by its owner row alone (ADR-028).

A copy of the device master gets four field rows, as the owner would add them, and nothing else changes. Each has
assignment field, and jmri_name and system_name its planned device:
- main's Switch 107 (switch:107): M2T3308;
- main's detector BS 107-109 (det:block:107B-109A): M2S3302;
- the two heads of main's Mast 108R (mast:107:A:east:top and :bottom): IH3332 and IH3333.
Then, over the copy: the device map (build_device_map.master_outputs), masts.csv (build_masts.build), the beans
(hartlib.layout.tables_build.base), the railroad check (every invariant up to tables), the device-master check of the
rows against those tables (check_device_master.check_tables), the Digicon heads (hartlib.layout.wiring.digicon_rows,
hartlib.layout.tables_sml.digicon_masts) and the CATS desks (build_cats_panel.generate), all in temporary files. The
swapped devices bind their physical names everywhere: the turnout with TWOSENSOR feedback on its two planned feedback
pins (device_map_rows.follow_swaps), the detector as a wired M2S sensor, the mast on its heads
(device_map_rows.mast_on_heads); every other row, bean and desk binding is as committed. Runs over the committed
drawing (needs the plugin; skipped without it, failing with SCHEMATIC_REQUIRED=1).
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")  # repo_read_only.py

import build_device_map as bdm  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from hartlib.layout import devices, level_masts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import railroad  # noqa: E402
from hartlib.layout import tables, tables_build, tables_sml  # noqa: E402
from hartlib.layout import wiring  # noqa: E402

TURNOUT = ("2", "switch:107")
DETECTOR = ("2", "det:block:107B-109A")
TOP, BOTTOM, MAST = ("2", "mast:107:A:east:top"), ("2", "mast:107:A:east:bottom"), ("2", "mast:107:A:east")
HEADS = {TOP: "IH3332", BOTTOM: "IH3333"}
WIRED_MAST = "IF$shsm:basic:two-searchlight(IH3332)(IH3333)"
SWAP = {TURNOUT: "M2T3308", DETECTOR: "M2S3302", **HEADS}
# the rows the swap reaches: the four swapped, the heads' mast, the turnout's LCC alias and feedback (follow_swaps), and the block
# whose bean comment names its detector's sensor
FOLLOWING = {("2", "dcc:107"), ("2", "fb:107:N"), ("2", "fb:107:R"), ("2", "block:107B-109A")}
REACHED = {*SWAP, MAST, *FOLLOWING}


def swap_rows(rows: list[dict]) -> list[dict]:
    """The field rows with the swap rows added, as the owner adds them: key, layer, assignment and the two
    names only."""
    layer = {TURNOUT: "turnout", DETECTOR: "occupancy", TOP: "head", BOTTOM: "head"}
    out = [dict(r) for r in rows]
    for (level, ident), name in SWAP.items():
        row = dict.fromkeys(devices.COLUMNS, "")
        row.update(
            level=level, id=ident, layer=layer[(level, ident)], assignment="field", system_name=name, jmri_name=name
        )
        out.append(row)
    return sorted(out, key=devices.row_rank)


class SwapByRow(RepoReadOnly, unittest.TestCase):
    """The whole build over a copy of the device master with the swap rows in its field file."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        # registered before the guard: class cleanups run last first, so the guard is off when it runs (rmtree's
        # relative unlinks look like repo writes)
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        super().setUpClass()
        import build_layout_le as bl
        import build_masts as bm

        try:
            drawing = bdm.solve()
        except bl.BuildError as exc:
            skip_or_fail(exc)
        rr = railroad.Railroad(bdm.sources(), upto="inputs")
        out = bdm.build(drawing, bdm.MapInputs.of(rr))
        cls.before = {devices.key_of(r): r.cells() for r in devices.load()}
        cls.files = devices.pair_copy(cls.tmp / "data")
        cls.files.field.write_text(
            devices.master_text(swap_rows(list(devices.field_rows(cls.files)))), encoding="utf-8"
        )
        devices.write_all(
            cls.files,
            bdm.master_outputs(drawing, out, cls.files, warn=lambda line: None),
        )
        cls.rows = [r.cells() for r in devices.load(cls.files)]
        cls.after = {devices.key_of(r): dict(r) for r in cls.rows}
        with unittest.mock.patch.object(bm, "DEVICE_MAP", cls.files.master):
            text, _gen, _vgen = bm.build()
        cls.masts_path = cls.tmp / "masts.csv"
        cls.masts_path.write_text(text[bm.MASTS], encoding="utf-8")
        cls.committed_masts = bm.MASTS.read_text(encoding="utf-8")
        cls.tables_path = cls.tmp / "swapped_tables.xml"
        cls.tables_path.write_bytes(tables_build.base(cls.rows).tobytes())
        cls.committed_tables = tables_build.base([r.cells() for r in devices.load()])
        # the wiring file beside the copy's device master, so the Digicon heads read the copy's rows
        cls.wiring_path = cls.files.master.parent / paths.WIRING.name
        shutil.copy2(paths.WIRING, cls.wiring_path)
        cls.rr = railroad.Railroad(
            railroad.Sources.under().but(devices=cls.files.master, tables=cls.tables_path, masts=cls.masts_path)
        )

    # ---- the device master

    def test_only_the_rows_the_swap_reaches_change(self):
        self.assertEqual(set(self.before), set(self.after))
        changed = {k for k in self.before if self.before[k] != self.after[k]}
        self.assertEqual(changed, REACHED)

    def test_the_swapped_rows_are_field_devices(self):
        t, d = self.after[TURNOUT], self.after[DETECTOR]
        self.assertEqual((t["assignment"], t["jmri_name"], t["start"]), ("field", "M2T3308", ""))
        self.assertEqual(
            (d["assignment"], d["jmri_name"], d["detector"], d["start"]), ("field", "M2S3302", "wired", "")
        )

    def test_the_alias_and_feedback_follow_the_turnout(self):
        alias = self.after[("2", "dcc:107")]
        self.assertEqual((alias["assignment"], alias["jmri_name"]), ("field", alias["system_name"]))
        for nr in "NR":
            fb = self.after[("2", f"fb:107:{nr}")]
            self.assertEqual((fb["assignment"], fb["jmri_name"]), ("field", fb["system_name"]))
            self.assertTrue(fb["jmri_name"].startswith("M2S"))

    def test_the_mast_stands_on_the_swapped_heads(self):
        m = self.after[MAST]
        self.assertEqual((m["jmri_name"], m["system_name"], m["assignment"]), (WIRED_MAST, WIRED_MAST, "field"))
        for k, name in HEADS.items():
            self.assertEqual((self.after[k]["assignment"], self.after[k]["jmri_name"]), ("field", name))

    def test_masts_csv_changes_in_that_mast_alone_and_reads_back(self):
        old = self.committed_masts.splitlines()
        new = self.masts_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(old), len(new))
        diff = [b for a, b in zip(old, new) if a != b]
        self.assertEqual(len(diff), 1)
        self.assertIn("Mast 108R", diff[0])
        [row] = [r for r in level_masts.read(self.masts_path) if r["mast"] == "Mast 108R"]
        self.assertEqual(row["heads"], [("IH3332", "Head 108R Top"), ("IH3333", "Head 108R Bottom")])
        import le_names  # the Layout Editor build's reader takes the swapped mast for the field

        [le_row] = [r for r in le_names.read_level_masts(self.masts_path) if r["mast"] == "Mast 108R"]
        self.assertEqual(le_row["system_name"], WIRED_MAST)

    def test_the_railroad_check_passes(self):
        self.assertEqual([str(p) for p in self.rr.check()], [])

    # ---- the beans

    def beans(self, root) -> dict[tuple[str, str], tuple[str, dict]]:
        """{(kind, system name): (user name, attributes)} of the turnouts and sensors."""
        out = {}
        for kind, els in (("turnout", tables.turnouts(root)), ("sensor", tables.sensors(root))):
            for el in els:
                out[(kind, tables.system_name(el))] = (tables.user_name(el), dict(el.attrib))
        return out

    def test_the_swapped_beans_bind_the_physical_names(self):
        got = self.beans(tables.read(self.tables_path))
        was = self.beans(self.committed_tables.root)
        alias = self.after[("2", "dcc:107")]["system_name"]
        fbs = {self.after[("2", f"fb:107:{nr}")]["system_name"] for nr in "NR"}
        gone = set(was) - set(got)
        new = set(got) - set(was)
        self.assertEqual(gone, {("turnout", "IT:HART:C3:107"), ("sensor", "IS:HART:C3:B:107-109")})
        self.assertEqual(
            new, {("turnout", "M2T3308"), ("turnout", alias), ("sensor", "M2S3302")} | {("sensor", s) for s in fbs}
        )
        self.assertEqual(got[("turnout", "M2T3308")][0], "Switch 107")
        self.assertEqual(got[("turnout", "M2T3308")][1]["feedback"], "TWOSENSOR")
        self.assertEqual(got[("sensor", "M2S3302")][0], "BS 107-109")
        # every other turnout and sensor as committed
        self.assertEqual(
            {k: v for k, v in got.items() if k not in new}, {k: v for k, v in was.items() if k not in gone}
        )

    def test_the_beans_bind_the_physical_heads(self):
        def beans(root):
            return {
                (el.tag, tables.system_name(el)): tables.user_name(el)
                for el in tables.signal_heads(root) + tables.masts(root)
            }

        got = beans(tables.read(self.tables_path))
        was = beans(self.committed_tables.root)
        gone, new = set(was) - set(got), set(got) - set(was)
        self.assertEqual(
            {n for _t, n in gone},
            {
                "IH:HART:C3:108R_Top",
                "IH:HART:C3:108R_Bottom",
                "IF$shsm:basic:two-searchlight(IH:HART:C3:108R_Top)(IH:HART:C3:108R_Bottom)",
            },
        )
        self.assertEqual(
            {n: got[(t, n)] for t, n in new},
            {"IH3332": "Head 108R Top", "IH3333": "Head 108R Bottom", WIRED_MAST: "Mast 108R"},
        )

    def test_the_heads_are_digicon_heads_by_their_rows(self):
        got = wiring.digicon_rows(self.wiring_path)
        self.assertEqual(
            sorted({(r["system_name"], r["mast_user_name"]) for r in got}),
            [("IH3332", "Mast 108R"), ("IH3333", "Mast 108R"), ("IH432", "Mast 6LB")],
        )
        self.assertEqual(
            [r["port_id"] for r in got if r["system_name"] == "IH3332"], ["C33-OU2-1", "C33-OU2-2", "C33-OU2-3"]
        )
        self.assertEqual({r["system_name"] for r in wiring.digicon_rows()}, {"IH432"})  # the committed rows
        root = tables.read(self.tables_path)
        self.assertEqual(tables_sml.digicon_masts(root, self.wiring_path), {"Mast 108R", "Mast 6LB"})

    def test_the_device_master_check_passes_on_the_copy(self):
        import check_device_master as cdm

        lines = [dict(r) for r in self.rows if r["role"] not in devices.OUT_OF_MAPS and not devices.is_unplaced(r)]
        self.assertEqual(cdm.check_tables(lines, self.rr), [])
        self.assertEqual(cdm.check_bean_cells([dict(r) for r in self.rows], self.rr.tables.root), [])

    # ---- the desks

    def test_the_desks_bind_the_physical_names(self):
        import build_cats_panel as bcp
        import cats_panel_facts as cpf
        import publish_draft as pd

        out = self.tmp / "desks"
        out.mkdir()
        paths_ = {"ctc": out / "ctc.xml", "abs": out / "abs.xml", "bindings": out / "bindings.json"}
        with unittest.mock.patch.object(bcp, "load_facts", lambda: cpf.load_facts(self.rr)):
            bcp.generate(pd.plugin(), paths_["ctc"], paths_["bindings"], paths_["abs"])
        got = json.loads(paths_["bindings"].read_text(encoding="utf-8"))
        was = json.loads(bcp.BINDINGS.read_text(encoding="utf-8"))
        changed = {
            (part, k)
            for part in ("switches", "blocks", "masts")
            for k in set(got[part]) | set(was[part])
            if got[part].get(k) != was[part].get(k)
        }
        self.assertEqual({part for part, _k in changed}, {"switches", "blocks"})
        text = json.dumps({f"{p}/{k}": got[p][k] for p, k in changed})
        self.assertNotIn("HART:C3:107", text)
        self.assertNotIn("C3:B:107-109", text)
        self.assertNotIn("HART:C3:108R", text)
        self.assertIn('"JMRIPREFIX": "M2T"', text)
        self.assertIn('"DECADDR": "3308"', text)
        self.assertIn('"DECADDR": "3302"', text)
        # the desks differ from the committed ones only in those IOSPECs
        for key, path in (("ctc", bcp.OUT), ("abs", bcp.OUT_ABS)):
            old = path.read_text(encoding="utf-8").splitlines()
            new = paths_[key].read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(old), len(new))
            diff = [(a, b) for a, b in zip(old, new) if a != b]
            self.assertTrue(diff)
            self.assertTrue(all("IOSPEC" in a and "IOSPEC" in b for a, b in diff), diff[:3])


if __name__ == "__main__":
    unittest.main()
