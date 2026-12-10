"""The mast sheets read the LCOS standard: wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("docs/wiring/scripts")
import lcos_head_rules as RULES  # noqa: E402

DOC = json.loads((ROOT / "docs/wiring/lcos-staging-plan.json").read_text(encoding="utf-8"))
PLAN = DOC["heads"]
LEFT_OUT = {h for r in DOC["left_out"] for h in r["heads"]}


def sheets() -> dict:
    return json.loads(RULES.view())


class SheetsFromCodeTest(unittest.TestCase):
    doc: dict
    heads: dict

    @classmethod
    def setUpClass(cls):
        cls.doc = sheets()
        cls.heads = {h["id"]: h for h in cls.doc["heads"]}

    def test_reviewed_heads_read_as_the_staging_plan(self):
        for hid, plan in PLAN.items():
            with self.subTest(hid):
                got = self.heads[hid]["lcos"]
                self.assertEqual(self.heads[hid]["node"], plan["node"])
                self.assertEqual(
                    [(t["name"], t["clear"], t["otherwise"]) for t in got["turnouts"]],
                    [(t["name"], t["clear"], t["otherwise"]) for t in plan["turnouts"]],
                )
                self.assertLessEqual({u["name"] for u in plan["unchecked"]}, {u["name"] for u in got["unchecked"]})
                self.assertEqual(
                    sorted((b["sensor"], b["set"], bool(b.get("optional"))) for b in got["blocks"]),
                    sorted((b["sensor"], b["set"], bool(b.get("optional"))) for b in plan["blocks"]),
                )
                self.assertEqual(self.heads[hid]["status"], "ruled")
                self.assertEqual(self.heads[hid]["cap"] is not None, hid in LEFT_OUT)

    def test_remote_slots_number_from_eight_without_a_collision(self):
        for hid in PLAN:
            for kind in ("blocks", "turnouts"):
                boxes = [
                    b["checkbox"] for b in self.heads[hid]["lcos"][kind] if b.get("checkbox", "").startswith("Remote")
                ]
                self.assertEqual(len(boxes), len(set(boxes)))

    def test_optional_blocks_that_do_not_fit_are_not_entered(self):
        blocks = {b["sensor"]: b for b in self.heads["Mast 8RA S"]["lcos"]["blocks"]}
        for sensor in ("BS S-1", "BS Switch 29"):
            self.assertTrue(blocks[sensor]["optional"])
            self.assertTrue(blocks[sensor]["not_entered"])
            self.assertNotIn("checkbox", blocks[sensor])

    def test_a_head_that_loses_its_next_signal_block_shows_yellow_at_most(self):
        capped = [h for h in self.doc["heads"] if h["cap"]]
        self.assertTrue(capped)
        for h in capped:
            self.assertEqual(h["cap"]["max"], "Approach")
            self.assertNotEqual(h["signal"]["map"]["Clear"]["lamp"], "green")
            self.assertTrue(h["cap"]["reason"])

    def test_main_and_upper_calls_past_the_pick_are_proposed_staging_is_ruled(self):
        main = [h for h in self.doc["heads"] if h["level"] > 1]
        self.assertTrue(any(h["status"] == "proposed" for h in main))
        self.assertTrue(any(t["status"] == "proposed" for h in main for t in h["lcos"]["turnouts"]))
        self.assertTrue(all(h["status"] == "ruled" for h in self.doc["heads"] if h["level"] == 1))

    def test_every_head_and_route_row_stays_aligned_with_its_mast(self):
        for m in self.doc["masts"]:
            for i, row in enumerate(m["all"]):
                for hid in m["heads"]:
                    h = self.heads[hid]
                    self.assertEqual(row["lcos"][h["role"]], h["routes"][i]["lcos"])


if __name__ == "__main__":
    unittest.main()
