from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
import check_bean_comments  # noqa: E402


class BeanCommentFormatTest(unittest.TestCase):
    def test_comment_from_port_ids_groups_and_spills(self) -> None:
        from_ports = check_bean_comments.comment_from_port_ids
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
        comments = check_bean_comments.load_wiring_head_comments()
        self.assertEqual(comments, {"Head 6LB": "Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3"})

    def test_wiring_head_comments_from_wiring_csv(self) -> None:
        """A head's comment is its node, LCOS signal and ports as wiring.csv gives them, grouped by board when its
        pins span two."""
        rows = [
            "level,kind,id,device,switch_a,switch_b,parallel,half,node,index,board,ports,status,notes,number,position",
            # each head by its device ID; the name store (the repo's device master) names it
            '1,head,mast:23:A-1A:A:east:top,,,,,,node:north-lower-a,0,OU1,"1,2,3",wired,',
            '1,head,mast:23:A-1A:A:east:bottom,,,,,,node:north-lower-a,6,OU1,"4,5,6",wired,',
            '1,head,mast:31:C:east:single,,,,,,node:north-lower-b,2,OU2,"7,OU3-8,OU3-7",wired,',
        ]
        plan = "mast_user_name,heads,packed_ids\nMast 24RA,2,232 238\nMast 32R,1,1234\n"
        with tempfile.TemporaryDirectory() as d:
            wiring, head_plan = Path(d) / "wiring.csv", Path(d) / "signal_head_plan.csv"
            wiring.write_text("\n".join(rows) + "\n", encoding="utf-8")
            head_plan.write_text(plan, encoding="utf-8")
            comments = check_bean_comments.load_wiring_head_comments(wiring, head_plan)
        self.assertEqual(comments["Head 24RA Top"], "Node: 2 Signal: 0 | OU: 1 Ports: 1,2,3")
        self.assertEqual(comments["Head 24RA Bottom"], "Node: 2 Signal: 6 | OU: 1 Ports: 4,5,6")
        self.assertEqual(comments["Head 32R"], "Node: 12 Signal: 2 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7")


if __name__ == "__main__":
    unittest.main()
