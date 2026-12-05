from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

import sys
sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "check_bean_comments", SCRIPTS / "check_bean_comments.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class BeanCommentFormatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.m = load_module()

    def test_wiring_comment_pipes_and_labels(self) -> None:
        fmt = self.m.format_lcos_comment
        self.assertEqual(
            fmt("Node 4 / OU-1 / Ports 1,2 / DCC 100"),
            "Node: 4 | DCC: 100 | OU: 1 Ports: 1,2",
        )
        self.assertEqual(
            fmt("Node 1 / OU-2 / Ports 8 / OU-3 / Ports 1"),
            "Node: 1 | OU: 2 Ports: 8 | OU: 3 Ports: 1",
        )
        self.assertEqual(fmt("Node 1 / IN-1 / Ports 1"), "Node: 1 | IN: 1 Ports: 1")
        self.assertEqual(
            fmt("Node: 4 | OU-1: Port: 1,2 | DCC: 100"),
            "Node: 4 | DCC: 100 | OU: 1 Ports: 1,2",
        )
        self.assertEqual(
            fmt("Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2"),
            "Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2",
        )
        self.assertEqual(
            fmt("Node: 4 Sensor: 3 | IN: 1 Ports: 1"),
            "Node: 4 Sensor: 3 | IN: 1 Ports: 1",
        )
        self.assertEqual(
            fmt("Node: 4 Signal: 6 | OU: 3 Ports: 1,2,3"),
            "Node: 4 Signal: 6 | OU: 3 Ports: 1,2,3",
        )
        self.assertEqual(fmt("Block 4-2"), "Node: 4 Block: 2")
        self.assertEqual(fmt("Node: 4 Block: 1"), "Node: 4 Block: 1")

    def test_mast_comment_includes_protected_switch(self) -> None:
        mast = self.m.mast_protect_comment
        self.assertEqual(mast("Mast 2L", "Brick"), "Brick | Switch 1")
        self.assertEqual(mast("Mast 8LA", "Barn"), "Barn | Switch 7")
        self.assertEqual(mast("Mast 8RA", "Barn"), "Barn | Switch 7")
        self.assertEqual(mast("Mast 2035", "Princess"), "Princess")
        self.assertEqual(mast("Mast 2L", "Brick | Switch 1"), "Brick | Switch 1")

    def test_block_prose_keeps_occupancy_and_stop(self) -> None:
        refresh = self.m.refresh_block_prose
        self.assertEqual(
            refresh("Lead 117 to 116; occupancy Block 13-1 / M2S1300; stop"),
            "Lead Switch 7 to Switch 13; occupancy Block 13-1 / M2S1300; stop",
        )
        self.assertEqual(
            refresh("Run-through east of 103; occupancy Block 2-8 / M2S207; stop"),
            "Run-through east of Switch 15; occupancy Block 2-8 / M2S207; stop",
        )
        self.assertEqual(
            self.m.BLOCK_COMMENTS["Track Barn"],
            "Lead Switch 7 to Switch 13; occupancy Block 13-1 / M2S1300; stop",
        )
        self.assertEqual(
            self.m.BLOCK_COMMENTS["Track Scale"],
            "Plane diverging lead to Track Barn; occupancy Block 4-8 / M2S407; stop",
        )

    def test_comment_from_port_ids_groups_and_spills(self) -> None:
        from_ports = self.m.comment_from_port_ids
        self.assertEqual(
            from_ports(["C4-OU2-1", "C4-OU2-2", "C4-OU2-3"]),
            "Node: 4 | OU: 2 Ports: 1,2,3",
        )
        self.assertEqual(
            from_ports(["C4-OU2-7", "C4-OU3-8", "C4-OU3-7"]),
            "Node: 4 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7",
        )
        self.assertEqual(
            from_ports(["C11-OU3-7", "C11-OU3-8", "C11-OU2-7"]),
            "Node: 11 | OU: 3 Ports: 7,8 | OU: 2 Ports: 7",
        )
        self.assertEqual(
            from_ports(
                ["C4-OU1-1", "C4-OU1-2"],
                dcc="100",
                label="Turnout",
                index=0,
            ),
            "Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2",
        )

    def test_wiring_head_comments_match_live_user_names(self) -> None:
        # The wiring plan lists wired heads only (ADR-024): Mast 6LB's one head IH432 is `Head 6LB`.
        comments = self.m.load_wiring_head_comments()
        self.assertEqual(comments, {"Head 6LB": "Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3"})

    def test_wiring_head_comments_from_wiring_csv(self) -> None:
        """A head's comment is its node, LCOS signal and ports as wiring.csv gives them, grouped by board when its
        pins span two."""
        import tempfile
        rows = [
            "level,kind,id,device,switch_a,switch_b,parallel,half,node,index,board,ports,status,notes",
            # each head by its device ID; the name store (the repo's device master) names it
            '1,head,mast:23:A-1A:A:east:top,,,,,,2,0,OU1,"1,2,3",wired,',
            '1,head,mast:23:A-1A:A:east:bottom,,,,,,2,6,OU1,"4,5,6",wired,',
            '1,head,mast:31:C:east:single,,,,,,12,2,OU2,"7,OU3-8,OU3-7",wired,',
        ]
        plan = "mast_user_name,heads,packed_ids\nMast 24RA,2,232 238\nMast 32R,1,1234\n"
        with tempfile.TemporaryDirectory() as d:
            wiring, head_plan = Path(d) / "wiring.csv", Path(d) / "signal_head_plan.csv"
            wiring.write_text("\n".join(rows) + "\n", encoding="utf-8")
            head_plan.write_text(plan, encoding="utf-8")
            comments = self.m.load_wiring_head_comments(wiring, head_plan)
        self.assertEqual(comments["Head 24RA Top"], "Node: 2 Signal: 0 | OU: 1 Ports: 1,2,3")
        self.assertEqual(comments["Head 24RA Bottom"], "Node: 2 Signal: 6 | OU: 1 Ports: 4,5,6")
        self.assertEqual(comments["Head 32R"], "Node: 12 Signal: 2 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7")

    def test_head_comment_from_wiring(self) -> None:
        self.assertEqual(
            self.m.comment_for(
                "signalhead", "IH432", "Head 6LB", "Node: 4 | OU-2: Port: 1,2"
            ),
            "Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3",
        )

    def test_lcc_aliases_use_device_map_names(self) -> None:
        self.assertEqual(self.m.user_name_for("turnout", "MTT100"), "DCC Switch 1")
        self.assertEqual(self.m.user_name_for("turnout", "MTT102"), "DCC Switch 5")
        self.assertEqual(self.m.user_name_for("turnout", "MTT119"), "DCC Switch 9")
        self.assertEqual(
            self.m.comment_for("turnout", "MTT100", "DCC Switch 1", ""),
            "Node: 4 Turnout: 0 | OU: 1 Ports: 1,2",
        )
        leftover = self.m.comment_for("turnout", "MTT102", "DCC Switch 5", "")
        self.assertEqual(leftover, "Node: 4 Turnout: 2 | OU: 1 Ports: 5,6")
        self.assertNotIn("leftover", leftover.lower())
        self.assertNotIn("alias", leftover.lower())

    def test_section_direction_sensor_comment(self) -> None:
        text = (
            '<section systemName="IY:AUTO:0482" userName="Mast 6LB:Mast 24RA" '
            'creationtype="signalmastlogic">'
        )
        names = self.m.section_names(text)
        self.assertEqual(names, {"IY:AUTO:0482": "Mast 6LB:Mast 24RA"})
        self.assertEqual(
            self.m.section_direction_comment("IS:IY:AUTO:0482:forward", names),
            "SML section forward direction: Mast 6LB:Mast 24RA (IY:AUTO:0482)",
        )
        self.assertEqual(
            self.m.section_direction_comment("IS:IY:AUTO:0999:reverse", names),
            "SML section reverse direction: IY:AUTO:0999",
        )

    def test_block_name_pass_gets_no_comment(self) -> None:
        text = (
            "<blocks>\n"
            '    <block systemName="IB3">\n'
            "      <systemName>IB3</systemName>\n"
            "      <userName>Track Scale</userName>\n"
            "    </block>\n"
            "</blocks>\n"
        )
        out, _ = self.m.refresh_comments(text)
        self.assertNotIn("<comment>", out)
        self.assertFalse(
            self.m.is_block_name_pass(
                "<systemName>IB3</systemName><userName>Track Scale</userName>"
                "<permissive>no</permissive>"
            )
        )


if __name__ == "__main__":
    unittest.main()
