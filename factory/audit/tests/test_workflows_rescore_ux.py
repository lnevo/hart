"""The rescore UX step, make ux-measure then record by file: wiki/projects/process-followups.md."""

from __future__ import annotations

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
# why: the modules, not their classes, are imported, so unittest does not run their tests here too
import test_workflows  # noqa: E402
import test_workflows_rescore as rescore  # noqa: E402

ARGS = {"categories": ["ux"], "label": "after x", "date": "2026-12-11", "commit": "abc1234"}
UX_RUN, UX_FILE, UX_SHA, WRITE = rescore.UX_RUN, rescore.UX_FILE, rescore.UX_SHA, rescore.WRITE


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RescoreUx(unittest.TestCase):
    # why: borrowed, not inherited, so the Lane tests do not run twice
    run_flow = test_workflows.Lane.run_flow

    def flow(self, script: dict[str, Any] | None = None, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.run_flow("rescore", {"measure ux script": UX_RUN if script is None else script, "write": WRITE},
                             args or ARGS)  # fmt: skip

    def prompts(self, out: dict[str, Any]) -> dict[str, str]:
        return {c["label"]: c["prompt"] for c in out["calls"]}

    def not_measured(self, out: dict[str, Any], said: str) -> None:
        self.assertEqual(["ux"], out["result"]["missing"])
        self.assertIn(said, out["result"]["not_measured"]["ux"])
        self.assertNotIn("write scores", [c["label"] for c in out["calls"]])

    def test_the_script_step_runs_make_ux_measure_and_never_make_remote(self) -> None:
        script = self.prompts(self.flow())["measure ux script"]
        self.assertIn("Run make ux-measure COMMIT=abc1234 JSON=1 in the main checkout", script)
        self.assertIn("Never run it through make remote", script)
        self.assertNotIn('make remote CMD="', script)
        self.assertIn("Return that path as path", script)
        # why: R65: the agent runs the measure and copies it; it scores nothing
        self.assertIn("You score nothing", script)
        self.assertNotIn("areas", self.flow()["calls"][0]["schema"]["properties"])

    def test_the_script_step_is_the_only_measure_agent_and_no_content_pass_runs(self) -> None:
        out = self.flow(args={**ARGS, "categories": ["ux", "ax", "data"]})
        self.assertEqual(["measure ux script", "write scores"], [c["label"] for c in out["calls"]])
        self.assertEqual("site-reviewer", out["calls"][0]["agentType"])
        self.assertNotIn("ux_content_answers.csv", self.prompts(out)["write scores"])

    def test_the_write_step_records_ux_by_script_from_the_measured_file(self) -> None:
        out = self.flow()
        write = self.prompts(out)["write scores"]
        # why: the command names the measured file itself, so the write agent has no path to fill in (LE-4)
        self.assertIn(f"record --label 'after x' --card ux --ux-file '{UX_FILE}' --result", write)
        self.assertIn(f"each card's commit: ux {UX_SHA}.", write)
        self.assertIn("drop its --card ux (and --ux-file for ux) from the command", write)
        # why: the agent's notes reach the wiki only, never a score
        self.assertIn(
            'for the wiki sections only (never a value, an area or a table): {"ux":"contrast_incomplete 12"}', write
        )
        self.assertEqual(9, out["result"]["written"]["pr"])

    def test_a_run_with_no_result_file_on_the_mac_is_not_measured(self) -> None:
        for path in (
            None,
            "",
            "/Users/u/.cache/hart/ux-measure/ux2-run-2026-12-09.json",
            "ux2-0123456789ab-0123456789.json",
        ):
            with self.subTest(path=path):
                answer = {k: v for k, v in UX_RUN.items() if k != "path"} if path is None else {**UX_RUN, "path": path}
                self.not_measured(self.flow(answer), "no result file in this Mac's ux-measure cache")

    def test_a_file_from_any_cache_folder_or_ux_rubric_is_taken(self) -> None:
        for path in ("/tmp/elsewhere/ux2-0123456789ab-0123456789.json",
                     "/Users/u/.cache/hart/ux-measure/ux3-0123456789ab-0123456789.json"):  # fmt: skip
            with self.subTest(path=path):
                self.assertEqual([], self.flow({**UX_RUN, "path": path})["result"]["missing"])

    def test_a_file_of_another_commit_is_not_measured(self) -> None:
        # why: the 9 December file has another commit in its name; a rescore of today's commit must not score it
        path = "/Users/u/.cache/hart/ux-measure/ux2-8d33d114d9d1-748e42b172.json"
        self.not_measured(
            self.flow({**UX_RUN, "path": path}), f"is a run of 8d33d114d9d1, not of the measured commit {UX_SHA}"
        )

    def test_a_page_or_link_not_measured_or_a_measure_not_run_leaves_ux_unrecorded(self) -> None:
        for answer, said in (
            (None, "the agent returned nothing"),
            ({**UX_RUN, "not_run": [{"measure": "m1", "why": "no Chrome"}]}, "did not run: m1"),
            ({k: v for k, v in UX_RUN.items() if k != "not_run"}, "did not say whether the measure ran"),
            ({**UX_RUN, "errors": {"/crew/": "no load event"}}, "not measured: /crew/ (no load event)"),
            ({k: v for k, v in UX_RUN.items() if k != "errors"}, 'did not return the script\'s "errors"'),
            ({**UX_RUN, "unreached": ["https://www.hartrailroad.com/crew/"]}, "links not reached"),
            ({k: v for k, v in UX_RUN.items() if k != "unreached"}, 'did not return the script\'s "unreached"'),
        ):
            with self.subTest(said=said):
                out = self.run_flow("rescore", {"measure ux script": answer, "write": WRITE}, ARGS)
                self.not_measured(out, said)

    def test_rescore_passes_local_to_ux_measure_only_when_asked(self) -> None:
        for local, want in ((True, True), ("1", True), (None, False), (False, False)):
            with self.subTest(local=local):
                args = {**ARGS, **({} if local is None else {"onMac": local})}
                script = self.prompts(self.flow(args=args))["measure ux script"]
                self.assertEqual(want, "make ux-measure COMMIT=abc1234 JSON=1 LOCAL=1" in script)
                self.assertEqual(want, "keeps the run on this Mac" in script)
                self.assertEqual(not want, "sends the run to the Windows box when the Mac is busy" in script)

    def test_a_run_with_no_measured_commit_is_not_measured(self) -> None:
        self.not_measured(self.flow({**UX_RUN, "commit": ""}), "did not return the measured commit")

    def test_ux_and_the_other_cards_are_recorded_in_one_call(self) -> None:
        write = self.prompts(self.flow(args={**ARGS, "categories": ["code", "ux"]}))["write scores"]
        self.assertIn(f"record --label 'after x' --card code --card ux --ux-file '{UX_FILE}' --result", write)
        self.assertIn(f"code the full SHA of git rev-parse abc1234, ux {UX_SHA}.", write)
        self.assertIn("drop its --card <id> (and --ux-file for ux)", write)

    def test_the_script_schema_requires_the_path(self) -> None:
        call = next(c for c in self.flow()["calls"] if c["label"] == "measure ux script")
        self.assertIn("path", call["schema"]["required"])


if __name__ == "__main__":
    unittest.main()
