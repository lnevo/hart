"""check_wiring_crosswalk: heads in tables.xml must follow wiring.csv's wired heads, and every level's masts and
heads must follow masts.csv."""

import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import level_masts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import wiring  # noqa: E402

ROOT = paths.REPO_ROOT
SPEC = importlib.util.spec_from_file_location(
    "check_wiring_crosswalk", ROOT / "jmri/build/schematic/check_wiring_crosswalk.py"
)
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


def row(port, node, sig, name, mast, role):
    packed = name[2:]
    return {
        "port_id": port,
        "mqtt_node": node,
        "signal_index": sig,
        "uid": str(int(packed) - int(node) * 100),
        "packed": packed,
        "topic": f"track/signalhead/{packed}",
        "system_name": name,
        "mast_user_name": mast,
        "head_role": role,
    }


WIRING = [
    # Two-head mast, three lamps each.
    *[row(f"C2-OU1-{p}", "2", "0", "IH232", "Mast 24RA", "T") for p in (1, 2, 3)],
    *[row(f"C2-OU1-{p}", "2", "6", "IH238", "Mast 24RA", "B") for p in (4, 5, 6)],
    # Dwarf spread over two OUs.
    row("C12-OU2-7", "12", "2", "IH1234", "Mast 32R", "S"),
    row("C12-OU3-8", "12", "2", "IH1234", "Mast 32R", "S"),
    row("C12-OU3-7", "12", "2", "IH1234", "Mast 32R", "S"),
    # One-head high mast (ADR-024).
    *[row(f"C4-OU2-{p}", "4", "0", "IH432", "Mast 6LB", "T") for p in (1, 2, 3)],
]

COMMENTS = {
    "IH232": "Node: 2 Signal: 0 | OU: 1 Ports: 1,2,3",
    "IH238": "Node: 2 Signal: 6 | OU: 1 Ports: 4,5,6",
    "IH1234": "Node: 12 Signal: 2 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7",
    "IH432": "Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3",
    "IH433": "Node: 4 Signal: 1 | OU: 2 Ports: 4,5,6",  # defined but not wired
}

MASTS = {
    "Mast 24RA": "IF$shsm:basic:two-searchlight(IH232)(IH238)",
    "Mast 32R": "IF$shsm:basic:one-low(IH1234)",
    "Mast 6LB": "IF$shsm:basic:one-searchlight(IH432)",
    "Mast 1001": "IF$vsm:basic:one-low($1001)",
}


def tables(comments=COMMENTS, masts=MASTS) -> ET.Element:
    heads = "".join(
        f"<signalhead><systemName>{n}</systemName><comment>{c}</comment></signalhead>" for n, c in comments.items()
    )
    ms = "".join(
        f"<signalmast><systemName>{s}</systemName><userName>{u}</userName></signalmast>" for u, s in masts.items()
    )
    return ET.fromstring(
        f"<layout-config><signalheads>{heads}</signalheads><signalmasts>{ms}</signalmasts></layout-config>"
    )


def with_place(root: ET.Element, mast: str, comment: str, head: str, head_comment: str) -> ET.Element:
    for el in root.iter("signalmast"):
        if el.findtext("userName") == mast:
            ET.SubElement(el, "comment").text = comment
    for el in root.iter("signalhead"):
        if el.findtext("systemName") == head:
            el.find("comment").text = head_comment
    return root


class WiringCrosswalkTest(unittest.TestCase):
    def test_matching_tables_pass(self):
        self.assertEqual(check.problems(WIRING, tables()), [])

    def test_a_wired_head_reads_its_masts_place_first(self):
        """The mast's comment without its direction leads the head's."""
        wiring_text = COMMENTS["IH432"]
        good = with_place(tables(), "Mast 6LB", "Plane | Switch 5 | West", "IH432", f"Plane | Switch 5 | {wiring_text}")
        self.assertEqual(check.problems(WIRING, good), [])
        wrong = with_place(
            tables(), "Mast 6LB", "Plane | Switch 5 | West", "IH432", f"Brick | Switch 3 | {wiring_text}"
        )
        self.assertEqual(1, len(check.problems(WIRING, wrong)))

    def test_wrong_ih_number_on_mast_fails(self):
        masts = dict(MASTS, **{"Mast 24RA": "IF$shsm:basic:two-searchlight(IH1232)(IH1233)"})
        found = check.problems(WIRING, tables(masts=masts))
        self.assertIn("Mast 24RA: heads IH1232 IH1233, wiring plan IH232 IH238", found)

    def test_swapped_head_order_fails(self):
        masts = dict(MASTS, **{"Mast 24RA": "IF$shsm:basic:two-searchlight(IH238)(IH232)"})
        found = check.problems(WIRING, tables(masts=masts))
        self.assertTrue(any(f.startswith("Mast 24RA: heads") for f in found), found)

    def test_wired_head_on_no_mast_fails(self):
        masts = {k: v for k, v in MASTS.items() if k != "Mast 32R"}
        found = check.problems(WIRING, tables(masts=masts))
        self.assertIn("Mast 32R: wired mast missing from tables.xml", found)
        self.assertIn("IH1234 (Mast 32R S): wired head is on no mast", found)

    def test_undefined_wired_head_fails(self):
        comments = {k: v for k, v in COMMENTS.items() if k != "IH238"}
        found = check.problems(WIRING, tables(comments=comments))
        self.assertIn("IH238 (Mast 24RA B): wired head not defined in tables.xml", found)

    def test_unwired_head_mast_fails(self):
        masts = dict(MASTS, **{"Mast 99X": "IF$shsm:basic:one-low(IH999)"})
        found = check.problems(WIRING, tables(masts=masts))
        self.assertIn("Mast 99X: head mast IH999 has no head in wiring.csv", found)

    def test_comment_disagreeing_with_ports_fails(self):
        comments = dict(COMMENTS, IH232="Node: 12 Signal: 0 | OU: 2 Ports: 1,2,3")
        found = check.problems(WIRING, tables(comments=comments))
        self.assertTrue(any(f.startswith("IH232: comment") for f in found), found)

    def test_wired_mast_on_an_unwired_head_fails(self):
        masts = dict(MASTS, **{"Mast 6LB": "IF$shsm:basic:one-searchlight(IH433)"})
        found = check.problems(WIRING, tables(masts=masts))
        self.assertIn("Mast 6LB: heads IH433, wiring plan IH432", found)
        self.assertIn("IH432 (Mast 6LB T): wired head is on no mast", found)

    def test_head_mast_named_by_user_name_fails(self):
        masts = dict(MASTS, **{"Mast 99X": "IF$shsm:basic:one-low(Head 99X)"})
        found = check.problems(WIRING, tables(masts=masts))
        self.assertTrue(any(f.startswith("Mast 99X: head mast") for f in found), found)

    def test_duplicate_mast_user_name_fails(self):
        root = tables()
        dup = ET.SubElement(root.find("signalmasts"), "signalmast")
        ET.SubElement(dup, "systemName").text = "IF$shsm:basic:one-low(IH238)"
        ET.SubElement(dup, "userName").text = "Mast 24RA"
        found = check.problems(WIRING, root)
        self.assertIn("Mast 24RA: two head masts share this userName", found)

    def test_system_name_must_match_packed_and_topic(self):
        bad = [dict(r) for r in WIRING]
        bad[0]["system_name"] = "IH1232"
        with self.assertRaisesRegex(check.WiringError, "system_name IH1232 but packed 232"):
            check.problems(bad, tables())
        bad = [dict(r) for r in WIRING]
        bad[0]["topic"] = "track/signalhead/1241"
        with self.assertRaisesRegex(check.WiringError, "topic track/signalhead/1241"):
            check.problems(bad, tables())

    def test_packed_must_be_node_times_100_plus_uid(self):
        bad = [dict(r) for r in WIRING]
        bad[0]["uid"] = "33"
        with self.assertRaisesRegex(check.WiringError, "not node 2 x 100 \\+ uid 33"):
            check.problems(bad, tables())

    def test_bad_role_is_reported_not_a_traceback(self):
        bad = [dict(r) for r in WIRING]
        bad[0]["head_role"] = "M"
        with self.assertRaisesRegex(check.WiringError, "head_role 'M'"):
            check.problems(bad, tables())

    def test_repo_tables_follow_wiring_plan(self):
        rows = wiring.digicon_rows()
        root = ET.parse(paths.TABLES_XML).getroot()
        self.assertEqual(check.problems(rows, root), [])

    def test_main_and_upper_masts_are_checked_against_masts_csv(self):
        """A main or upper mast on virtual heads (IH:HART:C3:...) is not in the wiring plan yet: it must carry the
        heads masts.csv gives it, and its virtual heads are no reason to fail the read."""
        rows = wiring.digicon_rows()
        root = ET.parse(paths.TABLES_XML).getroot()
        mast = next(m for m in root.iter("signalmast") if (m.findtext("userName") or "") == "Mast 108LA")
        mast.find("systemName").text = "IF$shsm:basic:two-searchlight(IH:HART:C3:108LA_Top)(IH:HART:C3:108LB_Top)"
        self.assertEqual(
            check.problems(rows, root),
            [
                "Mast 108LA: internal heads IH:HART:C3:108LA_Top IH:HART:C3:108LB_Top, masts.csv "
                "IH:HART:C3:108LA_Top IH:HART:C3:108LA_Bottom"
            ],
        )

    def test_staging_masts_are_checked_against_masts_csv(self):
        """A staging mast on internal heads (IH:HART:C1:...; ADR-024) must carry the heads masts.csv gives it, in
        order."""
        rows = wiring.digicon_rows()
        want = {m: h for m, h in check.internal_heads().items() if h[0].startswith("IH:HART:C1:")}
        mast, heads = next((m, h) for m, h in sorted(want.items()) if len(h) == 2)
        root = ET.parse(paths.TABLES_XML).getroot()
        el = next(m for m in root.iter("signalmast") if (m.findtext("userName") or "") == mast)
        el.find("systemName").text = f"IF$shsm:basic:two-searchlight({heads[1]})({heads[0]})"
        self.assertEqual(
            check.problems(rows, root),
            [f"{mast}: internal heads {heads[1]} {heads[0]}, masts.csv {heads[0]} {heads[1]}"],
        )


SHSM = "jmri.implementation.configurexml.SignalHeadSignalMastXml"
VSM = "jmri.implementation.configurexml.VirtualSignalMastXml"
MAST_ROWS = [
    {
        "mast": "Mast 4RA",
        "system_name": "IF$shsm:basic:one-searchlight(IH:HART:C1:4RA_Top)",
        "heads": [("IH:HART:C1:4RA_Top", "Head 4RA")],
    },
    {"mast": "Bumper W-1", "system_name": "IF$vsm:basic:one-low($1001)", "heads": []},
]


def mast_tables(masts=None, heads=None):
    """A tables root holding MAST_ROWS' masts and heads as build_tables writes them; masts and heads override
    (user name, system name, class) and (system name, user name)."""
    if masts is None:
        masts = [
            ("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM),
            ("Bumper W-1", MAST_ROWS[1]["system_name"], VSM),
        ]
    if heads is None:
        heads = [("IH:HART:C1:4RA_Top", "Head 4RA")]
    root = ET.Element("layout-config")
    he = ET.SubElement(root, "signalheads")
    for sn, user in heads:
        h = ET.SubElement(he, "signalhead")
        ET.SubElement(h, "systemName").text = sn
        ET.SubElement(h, "userName").text = user
    me = ET.SubElement(root, "signalmasts")
    for user, sn, cls in masts:
        m = ET.SubElement(me, "virtualsignalmast" if cls == VSM else "signalmast", {"class": cls})
        ET.SubElement(m, "systemName").text = sn
        ET.SubElement(m, "userName").text = user
    return root


class MastsFollowMastsCsv(unittest.TestCase):
    """mast_problems: what sync_signals.py --check held until 2026-12-21."""

    def test_matching_tables_pass(self):
        self.assertEqual(check.mast_problems(MAST_ROWS, mast_tables()), [])

    def test_a_head_mast_with_the_virtual_class_fails(self):
        root = mast_tables(
            masts=[("Mast 4RA", MAST_ROWS[0]["system_name"], VSM), ("Bumper W-1", MAST_ROWS[1]["system_name"], VSM)]
        )
        self.assertEqual(check.mast_problems(MAST_ROWS, root), [f"Mast 4RA: class {VSM}, masts.csv gives {SHSM}"])

    def test_a_hidden_mast_with_the_head_mast_class_fails(self):
        root = mast_tables(
            masts=[("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM), ("Bumper W-1", MAST_ROWS[1]["system_name"], SHSM)]
        )
        self.assertEqual(check.mast_problems(MAST_ROWS, root), [f"Bumper W-1: class {SHSM}, masts.csv gives {VSM}"])

    def test_another_system_name_fails(self):
        root = mast_tables(
            masts=[("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM), ("Bumper W-1", "IF$vsm:basic:one-low($1002)", VSM)]
        )
        self.assertEqual(
            check.mast_problems(MAST_ROWS, root),
            [
                "Bumper W-1: system name IF$vsm:basic:one-low($1002) in tables.xml, IF$vsm:basic:one-low($1001) in masts.csv"
            ],
        )

    def test_another_user_name_is_a_mast_missing_and_one_extra(self):
        root = mast_tables(
            masts=[("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM), ("Bumper W-2", MAST_ROWS[1]["system_name"], VSM)]
        )
        self.assertEqual(
            check.mast_problems(MAST_ROWS, root),
            ["Bumper W-1: in masts.csv, missing from tables.xml", "Bumper W-2: in tables.xml, not in masts.csv"],
        )

    def test_a_mast_of_no_mast_name_is_not_held(self):
        root = mast_tables(
            masts=[
                ("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM),
                ("Bumper W-1", MAST_ROWS[1]["system_name"], VSM),
                ("Test Mast", "IF$vsm:basic:one-low($9999)", VSM),
            ]
        )
        self.assertEqual(check.mast_problems(MAST_ROWS, root), [])

    def test_two_masts_of_one_user_name_fail(self):
        root = mast_tables(
            masts=[
                ("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM),
                ("Mast 4RA", MAST_ROWS[0]["system_name"], SHSM),
                ("Bumper W-1", MAST_ROWS[1]["system_name"], VSM),
            ]
        )
        self.assertEqual(
            check.mast_problems(MAST_ROWS, root), ["Mast 4RA: two masts in tables.xml share this user name"]
        )

    def test_heads_missing_renamed_or_left_over_fail(self):
        self.assertEqual(
            check.mast_problems(MAST_ROWS, mast_tables(heads=[])),
            ["Mast 4RA: head IH:HART:C1:4RA_Top (Head 4RA) missing from tables.xml"],
        )
        self.assertEqual(
            check.mast_problems(MAST_ROWS, mast_tables(heads=[("IH:HART:C1:4RA_Top", "Head 4RB")])),
            ["Mast 4RA: head IH:HART:C1:4RA_Top is 'Head 4RB' in tables.xml, 'Head 4RA' in masts.csv"],
        )
        extra = [("IH:HART:C1:4RA_Top", "Head 4RA"), ("IH:HART:C1:9L_Top", "Head 9L"), ("IH9", "Lamp")]
        self.assertEqual(
            check.mast_problems(MAST_ROWS, mast_tables(heads=extra)),
            ["IH:HART:C1:9L_Top (Head 9L): head in tables.xml on no masts.csv mast"],
        )

    def test_repo_tables_follow_masts_csv(self):
        root = ET.parse(paths.TABLES_XML).getroot()
        rows = level_masts.read(level_masts.PATH)
        self.assertTrue(any(r["system_name"].startswith("IF$vsm:") for r in rows))  # hidden masts are held too
        self.assertEqual(check.mast_problems(rows, root), [])


if __name__ == "__main__":
    unittest.main()
