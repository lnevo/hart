"""Saved rescore workflow under node with stub agents; every point by record (R65): wiki/report-cards.md."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
# why: the module, not its Lane class, is imported, so unittest does not run the Lane tests here too
import test_workflows  # noqa: E402

FLOWS, HARNESS = test_workflows.FLOWS, test_workflows.HARNESS
UX_SHA = "0123456789ab" + "c" * 28
UX_FILE = "/Users/u/.cache/hart/ux-measure/ux6-0123456789ab-0123456789.json"
UX_RUN: dict[str, Any] = {
    "commit": UX_SHA,
    "path": UX_FILE,
    "errors": {},
    "unreached": [],
    "not_run": [],
    "held_back": "contrast_incomplete 12",
}
WRITE: dict[str, Any] = {"pr": 9, "points": ["data 9.7"], "slips": [], "left": ""}


def refused(args: dict) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "-e", HARNESS, str(FLOWS / "rescore.js"), "{}", json.dumps(args)],
        capture_output=True,
        text=True,
        timeout=60,
    )


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Rescore(unittest.TestCase):
    # why: borrowed, not inherited, so the Lane tests do not run twice
    run_flow = test_workflows.Lane.run_flow

    def write_prompt(self, out: dict) -> str:
        return next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")

    def test_rescore_needs_a_real_date_and_known_cards(self) -> None:
        for args, said in (
            ({"categories": ["ux"]}, "args.date"),
            ({"categories": ["data", "process"], "date": "2026-12-06"}, "not process"),
            ({"date": "2026-12-06"}, "args.categories"),
        ):
            with self.subTest(args=args):
                done = refused(args)
                self.assertNotEqual(0, done.returncode)
                self.assertIn(said, done.stderr)

    def test_no_agent_judges_a_card_and_record_writes_every_point(self) -> None:
        # why: R65: project, code, data and ax have no measure agent at all; the record is the measure
        out = self.run_flow(
            "rescore",
            {"write": WRITE},
            {"categories": ["project", "code", "data", "ax"], "label": "after x", "date": "2026-12-14"},
        )
        self.assertEqual(["write scores"], [c["label"] for c in out["calls"]])
        w = self.write_prompt(out)
        self.assertIn(
            "python3 factory/agent/report_cards_v2.py record --label 'after x' --card project --card code --card data "
            "--card ax --result ~/.cache/hart/report-cards/rescore-2026-12-14-project-code-data-ax-result.json.",
            w,
        )
        self.assertEqual(1, w.count("python3 factory/agent/report_cards_v2.py record"))
        self.assertIn("never append, edit or type a value, area or table in docs/report-cards/scores.json yourself", w)
        self.assertIn("never run report_cards_v2.py adjust", w)
        self.assertIn("never turn a finding of yours into a score", w)
        self.assertIn("python3 factory/agent/report_cards_page.py check", w)
        for gone in ("append {date, value, label}", "replace its table with these areas", "judge"):
            self.assertNotIn(gone, w)
        self.assertEqual(["data 9.7"], out["result"]["recorded"])
        self.assertEqual(9, out["result"]["written"]["pr"])
        self.assertEqual("worktree", out["calls"][0]["isolation"])

    def test_the_write_schema_asks_for_the_points_record_wrote_and_no_scores(self) -> None:
        out = self.run_flow("rescore", {"write": WRITE}, {"categories": ["data"], "date": "2026-12-06"})
        schema = out["calls"][0]["schema"]
        self.assertEqual(["pr", "points", "slips", "left"], schema["required"])
        for score in ("value", "areas", "score"):
            self.assertNotIn(score, schema["properties"])

    def test_an_empty_write_answer_is_written_nothing(self) -> None:
        for answer in (None, {}, {"pr": 0, "points": [], "slips": [], "left": ""}, {"pr": 9, "slips": [], "left": ""}):
            with self.subTest(answer=answer):
                out = self.run_flow("rescore", {"write": answer}, {"categories": ["data"], "date": "2026-12-06"})
                self.assertIsNone(out["result"]["written"])
                self.assertEqual([], out["result"]["recorded"])
                self.assertIn("write agent returned nothing", out["logs"][-1])

    def test_record_runs_only_at_the_commit_asked_for(self) -> None:
        out = self.run_flow(
            "rescore", {"write": WRITE}, {"categories": ["data", "code"], "date": "2026-12-06", "commit": "abc1234"}
        )
        w = self.write_prompt(out)
        self.assertIn(
            "compare the full SHA of HEAD with each card's commit: data the full SHA of git rev-parse abc1234, "
            "code the full SHA of git rev-parse abc1234.",
            w,
        )
        self.assertIn("Never check out or reset to another commit.", w)
        self.assertIn("drop its --card <id> from the command, run nothing when no card is left", w)

    def test_rescore_ships_on_a_branch_of_its_own_and_counts_up(self) -> None:
        out = self.run_flow("rescore", {"write": WRITE}, {"categories": ["data", "ax"], "date": "2026-12-06"})
        w = self.write_prompt(out)
        self.assertIn("TOPIC=rescore-2026-12-06-data-ax-<the first 7 characters of HEAD>. Never merge.", w)
        self.assertIn("run it again with -2, then -3 added to TOPIC", w)
        self.assertIn("never shorten TOPIC or name the branch by hand", w)

    def test_rescore_refuses_a_label_that_breaks_the_title(self) -> None:
        for bad in ('a "b"', "a $(x)", "a\nb", "it's"):
            with self.subTest(label=bad):
                done = refused({"categories": ["data"], "date": "2026-12-06", "label": bad})
                self.assertNotEqual(0, done.returncode)
                self.assertIn("args.label", done.stderr)

    def test_rescore_starts_the_pr_body_with_the_lane_line(self) -> None:
        lane = "Lane UF-R of wiki/projects/ux-facts.md"
        out = self.run_flow("rescore", {"write": WRITE}, {"categories": ["data"], "date": "2026-12-06", "lane": lane})
        self.assertIn(
            f'TOPIC=rescore-2026-12-06-data-<the first 7 characters of HEAD>. The PR body\'s first line is exactly "{lane}". Never merge.',
            self.write_prompt(out),
        )
        out = self.run_flow("rescore", {"write": WRITE}, {"categories": ["data"], "date": "2026-12-06"})
        self.assertNotIn("first line", self.write_prompt(out))
        bad_args: list[tuple[str, object]] = [
            ("lane", v)
            for v in ("Lane UF-R", "Lane x of wiki/projects/a.md; rm -rf /", "lane UF-R of wiki/projects/ux-facts.md")
        ]
        # why: a LOCAL value the script does not know is refused, not read as false
        bad_args += [("onMac", v) for v in ("yes", "true", 2)]
        for key, bad in bad_args:
            with self.subTest(**{key: bad}):
                done = refused({"categories": ["data"], "date": "2026-12-06", key: bad})
                self.assertNotEqual(0, done.returncode)
                self.assertIn(f"args.{key}", done.stderr)

    def test_a_ux_run_not_measured_leaves_the_other_cards_recorded(self) -> None:
        out = self.run_flow(
            "rescore",
            {"measure ux script": {**UX_RUN, "errors": {"/crew/": "no load event"}}, "write": WRITE},
            {"categories": ["ux", "data"], "date": "2026-12-06"},
        )
        self.assertEqual(["ux"], out["result"]["missing"])
        w = self.write_prompt(out)
        self.assertIn("--card data --result", w)
        self.assertNotIn("--card ux", w)
        self.assertIn("Not measured, so not recorded: ux (script: not measured: /crew/ (no load event))", w)
        self.assertIn("its score stays as it is", out["logs"][0])

    def test_the_default_commit_is_origin_main_and_the_default_label_rescore(self) -> None:
        w = self.write_prompt(self.run_flow("rescore", {"write": WRITE}, {"categories": ["ax"], "date": "2026-12-06"}))
        self.assertIn("ax the full SHA of git rev-parse origin/main.", w)
        self.assertIn("record --label 'rescore' --card ax --result", w)
        self.assertIn('TITLE="report cards: rescore"', w)

    def test_the_write_prompt_carries_no_score_from_an_agent(self) -> None:
        out = self.run_flow("rescore", {"measure ux script": UX_RUN, "write": WRITE},
                            {"categories": ["ux", "data"], "date": "2026-12-06"})  # fmt: skip
        w = self.write_prompt(out)
        for number in ('"value"', '"areas"', '"score"', "9.7"):
            self.assertNotIn(number, w)

    def test_the_result_file_is_named_for_the_run_and_its_points_come_back(self) -> None:
        out = self.run_flow("rescore", {"write": WRITE}, {"categories": ["code"], "date": "2026-12-06"})
        w = self.write_prompt(out)
        self.assertIn("--result ~/.cache/hart/report-cards/rescore-2026-12-06-code-result.json.", w)
        self.assertIn('Return its result file\'s "points" as points, copied exactly.', w)
        self.assertIn("recorded: data 9.7", out["logs"][-1])

    def test_a_ux_run_with_nothing_held_back_adds_no_notes_line(self) -> None:
        out = self.run_flow("rescore", {"measure ux script": {**UX_RUN, "held_back": " "}, "write": WRITE},
                            {"categories": ["ux"], "date": "2026-12-06"})  # fmt: skip
        self.assertNotIn("Notes from the measure step", self.write_prompt(out))

    def test_a_card_left_unmeasured_is_named_in_the_log_and_the_pr_body(self) -> None:
        out = self.run_flow("rescore", {"measure ux script": {**UX_RUN, "unreached": ["https://x/"]}, "write": WRITE},
                            {"categories": ["ux", "project"], "date": "2026-12-06"})  # fmt: skip
        self.assertEqual("not measured: ux (script: links not reached: https://x/); its score stays as it is",
                         out["logs"][0])  # fmt: skip
        self.assertIn("Name each in the PR body as not measured, with the reason.", self.write_prompt(out))

    def test_a_slip_is_counted_for_the_owner(self) -> None:
        out = self.run_flow("rescore", {"write": {**WRITE, "slips": ["SLIP Data: 9.5 from 9.7"]}},
                            {"categories": ["data"], "date": "2026-12-06"})  # fmt: skip
        self.assertIn("1 slip(s) to tell the owner", out["logs"][-1])

    def test_with_every_card_unmeasured_nothing_is_written(self) -> None:
        out = self.run_flow("rescore", {"measure ux script": None}, {"categories": ["ux"], "date": "2026-12-06"})
        self.assertEqual(["measure ux script"], [c["label"] for c in out["calls"]])
        self.assertEqual({"ux": "script: the agent returned nothing"}, out["result"]["not_measured"])
        self.assertIsNone(out["result"]["written"])


if __name__ == "__main__":
    unittest.main()
