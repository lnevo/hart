"""The rescore UX step, make ux-measure then record by file: wiki/projects/process-followups.md."""

from __future__ import annotations

import json
import shutil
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

ARGS = {"categories": ["ux"], "label": "after x", "date": "2026-12-11", "commit": "abc1234"}
WRITE = {"pr": 9, "slips": [], "left": ""}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RescoreUx(unittest.TestCase):
    # why: borrowed, not inherited, so the Lane tests do not run twice
    run_flow = test_workflows.Lane.run_flow
    ux_answers = test_workflows.Lane.ux_answers
    AREAS, CARDS, QUESTIONS, UX_FILE, UX_SHA = (
        test_workflows.Lane.AREAS,
        test_workflows.Lane.CARDS,
        test_workflows.Lane.QUESTIONS,
        test_workflows.Lane.UX_FILE,
        test_workflows.Lane.UX_SHA,
    )

    def flow(self, script: dict[str, Any] | None = None) -> dict[str, Any]:
        answers = {**self.ux_answers(), "write": WRITE}
        if script is not None:
            answers["measure ux script"] = script
        return self.run_flow("rescore", answers, ARGS)

    def prompts(self, out: dict[str, Any]) -> dict[str, str]:
        return {c["label"]: c["prompt"] for c in out["calls"]}

    def test_the_script_step_runs_make_ux_measure_and_never_make_remote(self) -> None:
        script = self.prompts(self.flow())["measure ux script"]
        self.assertIn("Run make ux-measure COMMIT=abc1234 JSON=1 in the main checkout", script)
        self.assertIn("Never run it through make remote", script)
        self.assertNotIn('make remote CMD="', script)
        self.assertIn("Return that path as path", script)

    def test_the_write_step_records_ux_by_script_from_the_measured_file(self) -> None:
        out = self.flow()
        write = self.prompts(out)["write scores"]
        # why: the command names the measured file itself, so the write agent has no path to fill in (LE-4)
        self.assertIn(f"report_cards_v2.py record --label 'after x' --card ux --ux-file '{self.UX_FILE}'.", write)
        self.assertIn("Never append, edit or type a ux value or table in scores.json yourself", write)
        self.assertIn("except for ux, append {date, value, label}", write)
        got = json.loads(write.split("\n", 2)[2].rsplit("\nReturn", 1)[0])
        self.assertEqual(self.UX_FILE, got[0]["ux_file"])
        self.assertEqual(9, out["result"]["written"]["pr"])

    def test_a_run_with_no_result_file_on_the_mac_is_not_measured(self) -> None:
        script = self.ux_answers()["measure ux script"]
        for path in (
            None,
            "",
            "/Users/u/.cache/hart/ux-measure/ux2-run-2026-12-09.json",
            "ux2-0123456789ab-0123456789.json",
        ):
            with self.subTest(path=path):
                answer = {k: v for k, v in script.items() if k != "path"} if path is None else {**script, "path": path}
                out = self.flow(answer)
                self.assertEqual(["ux"], out["result"]["missing"])
                self.assertIn("no result file in this Mac's ux-measure cache", out["result"]["not_measured"]["ux"])
                self.assertNotIn("write scores", [c["label"] for c in out["calls"]])

    def test_a_file_from_the_cache_folder_hart_ux_cache_names_is_taken(self) -> None:
        path = "/tmp/elsewhere/ux2-0123456789ab-0123456789.json"
        out = self.flow({**self.ux_answers()["measure ux script"], "path": path})
        self.assertEqual([], out["result"]["missing"])

    def test_a_ux_3_run_file_is_taken(self) -> None:
        path = "/Users/u/.cache/hart/ux-measure/ux3-0123456789ab-0123456789.json"
        out = self.flow({**self.ux_answers()["measure ux script"], "path": path})
        self.assertEqual([], out["result"]["missing"])

    def test_a_file_of_another_commit_is_not_measured(self) -> None:
        # why: the 9 December file has another commit in its name; a rescore of today's commit must not score it
        path = "/Users/u/.cache/hart/ux-measure/ux2-8d33d114d9d1-748e42b172.json"
        out = self.flow({**self.ux_answers()["measure ux script"], "path": path})
        self.assertEqual(["ux"], out["result"]["missing"])
        self.assertIn(
            f"is a run of 8d33d114d9d1, not of the measured commit {self.UX_SHA}", out["result"]["not_measured"]["ux"]
        )
        self.assertNotIn("write scores", [c["label"] for c in out["calls"]])

    def scripted_flow(self, facts: float = 8.84, prefix: str = "ux5") -> dict[str, Any]:
        # why: under ux-5 the read step lists Facts and Value in scripted, not site_wide (report_card_measures.py)
        cards = {**self.CARDS, "ux": {**self.CARDS["ux"], "site_wide": {}, "scripted": ["Facts", "Value"]}}
        script = self.ux_answers()["measure ux script"]
        areas = [
            *script["areas"],
            *({"area": a, "score": s, "measured": f"{a} m"} for a, s in (("Facts", facts), ("Value", 9))),
        ]
        path = f"/Users/u/.cache/hart/ux-measure/{prefix}-0123456789ab-0123456789.json"
        answers = {"read cards": cards, "measure ux script": {**script, "areas": areas, "path": path}, "write": WRITE}
        return self.run_flow("rescore", answers, ARGS)

    def test_under_ux_5_the_script_scores_both_content_areas_and_no_reviewer_answers(self) -> None:
        out = self.flow_checked(self.scripted_flow())
        labels = [c["label"] for c in out["calls"]]
        self.assertEqual(["read cards", "measure ux script", "write scores"], labels)
        script = self.prompts(out)["measure ux script"]
        self.assertIn("These 4 areas: Nav, Mobile, Facts, Value.", script)
        write = self.prompts(out)["write scores"]
        self.assertIn("leave factory/agent/ux_content_answers.csv as it is", write)
        self.assertNotIn("as the row id,question,<answer>", write)
        got = json.loads(write.split("\n", 2)[2].rsplit("\nReturn", 1)[0])
        self.assertNotIn("questions", got[0])
        self.assertEqual(
            {"Nav": 7.5, "Mobile": 6.5, "Facts": 8.84, "Value": 9}, {a["area"]: a["score"] for a in got[0]["areas"]}
        )

    def test_a_ux6_result_file_is_read_like_a_ux5_one(self) -> None:
        out = self.flow_checked(self.scripted_flow(prefix="ux6"))
        self.assertEqual(["read cards", "measure ux script", "write scores"], [c["label"] for c in out["calls"]])
        self.assertEqual([], out["result"]["missing"])

    def test_a_scripted_area_off_the_half_is_taken_and_one_outside_0_to_10_is_not(self) -> None:
        self.assertEqual([], self.scripted_flow(8.84)["result"]["missing"])
        out = self.scripted_flow(11)
        self.assertEqual(["ux"], out["result"]["missing"])
        self.assertIn("Facts 11 is not a score the script gives", out["result"]["not_measured"]["ux"])

    def flow_checked(self, out: dict[str, Any]) -> dict[str, Any]:
        self.assertEqual([], out["result"]["missing"], out["result"].get("not_measured"))
        return out

    def test_the_script_schema_requires_the_path(self) -> None:
        out = self.flow()
        call = next(c for c in out["calls"] if c["label"] == "measure ux script")
        self.assertIn("path", call["schema"]["required"])


if __name__ == "__main__":
    unittest.main()
