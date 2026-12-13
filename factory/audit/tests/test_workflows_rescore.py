"""Saved rescore workflow under node with stub agents (wiki/projects/loose-ends.md, LE-4)."""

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
from test_workflows import FLOWS, HARNESS  # noqa: E402


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Rescore(unittest.TestCase):
    def run_flow(self, name: str, answers: dict, args: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / f"{name}.js"), json.dumps(answers), json.dumps(args)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_rescore_needs_a_real_date(self) -> None:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "rescore.js"), "{}", json.dumps({"categories": ["ux"]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotEqual(0, done.returncode)
        self.assertIn("args.date", done.stderr)

    AREAS = {
        "commit": "c",
        "areas": [{"area": "a", "score": 8, "measured": "m"}],
        "value": 8,
        "not_run": [],
        "held_back": "",
    }
    # why: ax is measured only with its six areas and the memory, skill and guard-split reads (lane AX-L5)
    AX_AREAS = ("Instructions", "Skills and agents", "Memory", "Session start", "Shipping and merging", "Housekeeping")
    AX: dict[str, Any] = {
        **AREAS,
        "areas": [{"area": a, "score": 9, "measured": f"{a} m"} for a in AX_AREAS],
        "value": 9,
        "memory": {
            "files": 2,
            "read": [{"file": f, "verdict": "helps", "example": "e"} for f in ("MEMORY.md", "a.md")],
        },
        "skills": [{"skill": s, "words": 900, "verdict": "helps", "example": "e"} for s in ("x", "y", "z")],
        "guard_split": {"real": 91, "false": 63, "unsorted": 362, "test": 25},
    }
    CARDS: dict[str, Any] = {
        "measures": {"data": ["Run check_data.py."], "ax": ["Run the agent audit."], "ux": []},
        "ax": {
            "memory_dir": "/home/u/.claude/projects/-r/memory",
            "memory_files": ["MEMORY.md", "a.md"],
            "skills": ["x", "y", "z"],
        },
        "ux": {
            "slices": [
                {"n": 1, "name": "hubs", "count": 2, "pages": "about, history", "also": []},
                {"n": 2, "name": "crew", "count": 1, "pages": "crew/ck1", "also": ["the /ai/ pages"]},
            ],
            "areas": ["Nav", "Mobile", "Facts", "Value"],
            "site_wide": {
                "Facts": "Facts: one site-reviewer, site-wide.",
                "Value": "Value: the same pass, per audience.",
            },
            "per_slice": ["With JS off: fetch the live HTML."],
            "questions": ["q1", "q2"],
        },
    }
    QUESTIONS = [{"id": "q1", "answer": "partly", "why": "w"}, {"id": "q2", "answer": "yes", "why": "w"}]
    UX_SHA = "0123456789ab" + "c" * 28
    UX_FILE = "/Users/u/.cache/hart/ux-measure/ux2-0123456789ab-0123456789.json"

    def ux_answers(self, nav: float = 7.5) -> dict:
        def got(scores: dict) -> dict:
            areas = [{"area": k, "score": v, "measured": f"{k} m"} for k, v in scores.items()]
            return {**self.AREAS, "areas": areas, "commit": self.UX_SHA}

        return {
            "read cards": self.CARDS,
            "measure ux script": {
                **got({"Nav": nav, "Mobile": 6.5}),
                "errors": {},
                "unreached": [],
                "path": self.UX_FILE,
            },
            "measure ux content": {**got({"Facts": 9, "Value": 8}), "questions": self.QUESTIONS},
        }

    def test_rescore_measures_each_category_then_writes_once(self) -> None:
        out = self.run_flow(
            "rescore",
            {**self.ux_answers(), "measure ax": self.AX, "write": {"pr": 9, "slips": [], "left": ""}},
            {"categories": ["ux", "ax"], "label": "after x", "date": "2026-12-06"},
        )
        types = {c["label"]: c["agentType"] for c in out["calls"]}
        self.assertEqual("site-reviewer", types["measure ux script"])
        self.assertEqual("site-reviewer", types["measure ux content"])
        self.assertEqual("repo-auditor", types["measure ax"])
        self.assertEqual(9, out["result"]["written"]["pr"])
        self.assertEqual([], out["result"]["missing"])
        self.assertEqual(1, sum(c["label"] == "write scores" for c in out["calls"]))
        self.assertEqual("worktree", next(c["isolation"] for c in out["calls"] if c["label"] == "write scores"))
        self.assertIn("report_card_measures.py --commit origin/main", out["calls"][0]["prompt"])

    def test_rescore_scores_ux_by_the_script_and_judges_only_content(self) -> None:
        cards = {**self.CARDS, "ux": {**self.CARDS["ux"], "areas": ["Nav", "Mobile", "Facts", "Value", "Nav"]}}
        out = self.run_flow(
            "rescore", {**self.ux_answers(), "read cards": cards}, {"categories": ["ux"], "date": "2026-12-06"}
        )
        prompts = {c["label"]: c["prompt"] for c in out["calls"]}
        self.assertEqual(
            ["read cards", "measure ux script", "measure ux content", "write scores"],
            [c["label"] for c in out["calls"]],
        )
        script = prompts["measure ux script"]
        self.assertIn("- m1: make ux-measure COMMIT=origin/main JSON=1", script)
        self.assertIn("never change a score or a measurement, and never score an area yourself", script)
        self.assertIn("These 2 areas: Nav, Mobile.", script)
        self.assertIn('its "errors" names any page, or its "unreached" names any link, put m1 in not_run', script)
        content = prompts["measure ux content"]
        # why: the two judged areas come from one content pass, which names both and their measures (UC-L4 fix-up)
        self.assertIn('Measure the areas "Facts" and "Value"', content)
        self.assertIn("- m1: Facts: one site-reviewer, site-wide.\n- m2: Value: the same pass, per audience.", content)
        self.assertIn("the fixed checklist factory/agent/ux_content.toml", content)
        self.assertIn("Answer every [[question]] of the checklist too, by its id: yes, partly or no", content)
        self.assertIn("each of these 2 ids exactly once and no other: q1, q2.", content)
        write = json.loads(prompts["write scores"].split("\n", 2)[2].rsplit("\nReturn", 1)[0])
        self.assertEqual(1, len(write))
        self.assertEqual([{"id": "q1", "answer": "partly"}, {"id": "q2", "answer": "yes"}], write[0]["questions"])
        self.assertIn(
            "factory/agent/ux_content_answers.csv as the row id,question,<answer>,2026-12-06", prompts["write scores"]
        )
        self.assertEqual(
            {"Nav": 7.5, "Mobile": 6.5, "Facts": 9, "Value": 8}, {a["area"]: a["score"] for a in write[0]["areas"]}
        )
        # why: the card is the mean of the script's Nav 7.5 and Mobile 6.5 and the judged Facts 9 and Value 8
        self.assertEqual(7.8, write[0]["value"])
        self.assertEqual("Nav m", write[0]["areas"][0]["measured"])

    def test_rescore_never_scores_ux_without_its_slices_or_with_a_slice_missing(self) -> None:
        args = {"categories": ["ux"], "date": "2026-12-06"}
        bad_cards = (
            None,
            {"measures": {}, "error": "no slices"},
            {**self.CARDS, "ux": {**self.CARDS["ux"], "slices": []}},
            # why: the question ids come from the checklist through the read step; none, or one twice, is no set to check
            {**self.CARDS, "ux": {k: v for k, v in self.CARDS["ux"].items() if k != "questions"}},
            {**self.CARDS, "ux": {**self.CARDS["ux"], "questions": []}},
            {**self.CARDS, "ux": {**self.CARDS["ux"], "questions": ["q1", "q1"]}},
        )
        for cards in bad_cards:
            with self.subTest(cards=cards):
                out = self.run_flow("rescore", {**self.ux_answers(), "read cards": cards}, args)
                self.assertEqual(["ux"], out["result"]["missing"])
                self.assertFalse(any(c["label"].startswith(("measure", "write")) for c in out["calls"]))
        two = self.ux_answers()
        script = two["measure ux script"]
        for label, answer in (
            ("measure ux script", None),
            ("measure ux script", {**script, "not_run": [{"measure": "m1", "why": "no Chrome"}]}),
            ("measure ux script", {**script, "areas": script["areas"][:1]}),
            ("measure ux script", self.ux_answers(nav=7.3)["measure ux script"]),
            ("measure ux script", self.ux_answers(nav=11)["measure ux script"]),
            # why: the script's errors are checked in code, so an empty not_run cannot pass unmeasured pages
            ("measure ux script", {**script, "errors": {"/crew/": "no load event"}}),
            ("measure ux script", {k: v for k, v in script.items() if k != "errors"}),
            # why: a link not reached is a network failure, not a broken link; the card is not measured
            ("measure ux script", {**script, "unreached": ["https://www.hartrailroad.com/crew/"]}),
            ("measure ux script", {k: v for k, v in script.items() if k != "unreached"}),
            ("measure ux content", {**two["measure ux content"], "commit": "d"}),
            # why: Value to readers is read from the question rows, so a content pass without them is not measured
            ("measure ux content", {k: v for k, v in two["measure ux content"].items() if k != "questions"}),
            ("measure ux content", {**two["measure ux content"], "questions": []}),
            ("measure ux content", {**two["measure ux content"], "questions": [{"id": "q1", "answer": "maybe"}]}),
            # why: the answers must be the checklist's question ids exactly: none missing, none extra, none twice
            ("measure ux content", {**two["measure ux content"], "questions": self.QUESTIONS[:1]}),
            (
                "measure ux content",
                {**two["measure ux content"], "questions": [*self.QUESTIONS, {**self.QUESTIONS[0], "id": "q9"}]},
            ),
            ("measure ux content", {**two["measure ux content"], "questions": [*self.QUESTIONS, self.QUESTIONS[0]]}),
            ("measure ux content", {**two["measure ux content"], "areas": two["measure ux content"]["areas"][:1]}),
        ):
            with self.subTest(label=label, answer=answer):
                out = self.run_flow("rescore", {**two, label: answer}, args)
                self.assertEqual(["ux"], out["result"]["missing"])
                self.assertIsNone(out["result"]["written"])
                self.assertIn("its score stays as it is", out["logs"][0])

    def test_rescore_names_the_questions_left_out_extra_or_twice(self) -> None:
        two = self.ux_answers()
        qs = [{**self.QUESTIONS[0], "id": "q9"}, self.QUESTIONS[0], self.QUESTIONS[0]]
        out = self.run_flow(
            "rescore",
            {**two, "measure ux content": {**two["measure ux content"], "questions": qs}},
            {"categories": ["ux"], "date": "2026-12-06"},
        )
        said = out["result"]["not_measured"]["ux"]
        self.assertIn("answered twice: q1", said)
        self.assertIn("not on the checklist: q9", said)
        self.assertIn("not answered: q2", said)

    def test_rescore_asks_questions_only_of_the_job_flagged_for_them(self) -> None:
        # why: the question check and the merge key on the content job's flag, not on its place in the job list
        out = self.run_flow("rescore", self.ux_answers(), {"categories": ["ux"], "date": "2026-12-06"})
        schemas = {c["label"]: c["schema"] for c in out["calls"]}
        self.assertIn("questions", schemas["measure ux content"]["required"])
        self.assertNotIn("questions", schemas["measure ux script"]["properties"])
        script_only = {**self.CARDS, "ux": {**self.CARDS["ux"], "areas": ["Nav", "Mobile"], "site_wide": {}}}
        out = self.run_flow(
            "rescore", {**self.ux_answers(), "read cards": script_only}, {"categories": ["ux"], "date": "2026-12-06"}
        )
        self.assertEqual(["read cards", "measure ux script", "write scores"], [c["label"] for c in out["calls"]])
        write = json.loads(out["calls"][-1]["prompt"].split("\n", 2)[2].rsplit("\nReturn", 1)[0])
        self.assertNotIn("questions", write[0])

    def test_rescore_counts_an_empty_measure_or_write_as_missing(self) -> None:
        areas = self.AREAS
        args = {"categories": ["data", "ax"], "date": "2026-12-06"}
        cards = {"read cards": self.CARDS}
        for empty in (
            {},
            {**areas, "areas": []},
            {**areas, "value": None},
            {**areas, "not_run": [{"measure": "m1", "why": "no checkout"}]},
            {**areas, "not_run": ["check_data.py: no checkout"]},
            {k: v for k, v in areas.items() if k != "not_run"},
            {**areas, "areas": [{"area": "a", "score": 8, "measured": " "}]},
        ):
            with self.subTest(measure=empty):
                out = self.run_flow("rescore", {**cards, "measure data": areas, "measure ax": empty}, args)
                self.assertEqual(["ax"], out["result"]["missing"])
                self.assertEqual(["data"], [m["id"] for m in out["result"]["measured"]])
                write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
                self.assertIn("Not measured, so not scored: ax (", write)
                self.assertIn("never add a score for it, guessed or carried forward", write)
        out = self.run_flow("rescore", {**cards, "measure": {}}, args)
        self.assertIsNone(out["result"]["written"])
        self.assertFalse(any(c["label"] == "write scores" for c in out["calls"]))
        for written in (None, {}, {"pr": 0, "slips": [], "left": ""}, {"pr": 9, "left": ""}):
            with self.subTest(write=written):
                out = self.run_flow("rescore", {**cards, "measure": areas, "write": written}, args)
                self.assertIsNone(out["result"]["written"])
                self.assertIn("write agent returned nothing", out["logs"][-1])

    def test_rescore_names_the_measures_and_asks_which_did_not_run(self) -> None:
        out = self.run_flow("rescore", {"read cards": self.CARDS}, {"categories": ["data"], "date": "2026-12-06"})
        measure = next(c["prompt"] for c in out["calls"] if c["label"] == "measure data")
        self.assertIn("- m1: Run check_data.py.", measure)
        self.assertIn("goes in not_run as {measure: its id, why}", measure)
        self.assertIn("a check outside the list, a site that refused a request", measure)
        self.assertIn("never carry a last score forward", measure)
        self.assertIn("the agent returned nothing", out["result"]["not_measured"]["data"])

    def test_rescore_not_run_takes_only_the_listed_measure_ids(self) -> None:
        cards = {**self.CARDS, "measures": {**self.CARDS["measures"], "data": ["Run check_data.py.", "Count rows."]}}
        out = self.run_flow(
            "rescore", {**self.ux_answers(), "read cards": cards}, {"categories": ["ux", "data"], "date": "2026-12-06"}
        )
        schemas = {
            c["label"]: c["schema"]["properties"]["not_run"] for c in out["calls"] if c["label"].startswith("measure")
        }
        enum = lambda s: s["items"]["properties"]["measure"]["enum"]  # noqa: E731
        self.assertEqual(["m1", "m2"], enum(schemas["measure data"]))
        self.assertEqual(["m1"], enum(schemas["measure ux script"]))
        self.assertEqual(["m1", "m2"], enum(schemas["measure ux content"]))
        script = next(c["schema"] for c in out["calls"] if c["label"] == "measure ux script")
        self.assertIn("errors", script["required"])
        content = next(c["schema"] for c in out["calls"] if c["label"] == "measure ux content")
        self.assertNotIn("errors", content["properties"])
        self.assertEqual(["measure", "why"], schemas["measure data"]["items"]["required"])

    def test_rescore_names_a_measure_that_did_not_run_by_its_text(self) -> None:
        missed = {**self.AREAS, "not_run": [{"measure": "m1", "why": "no checkout"}]}
        out = self.run_flow(
            "rescore",
            {"read cards": self.CARDS, "measure data": missed},
            {"categories": ["data"], "date": "2026-12-06"},
        )
        self.assertEqual("did not run: m1 (Run check_data.py.): no checkout", out["result"]["not_measured"]["data"])
        self.assertIsNone(out["result"]["written"])

    def test_rescore_ships_on_a_branch_of_its_own(self) -> None:
        out = self.run_flow(
            "rescore",
            {**self.ux_answers(), "measure ax": self.AX, "write": {"pr": 9, "slips": [], "left": ""}},
            {"categories": ["ux", "ax"], "date": "2026-12-06"},
        )
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn("TOPIC=rescore-2026-12-06-ux-ax-0123456. Never merge.", write)
        self.assertNotIn("TOPIC=rescore-2026-12-06.", write)

    def test_rescore_branch_ends_with_the_measured_commit_not_the_clock(self) -> None:
        sha = "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"
        out = self.run_flow(
            "rescore",
            {
                "read cards": self.CARDS,
                "measure data": {**self.AREAS, "commit": sha},
                "write": {"pr": 9, "slips": [], "left": ""},
            },
            {"categories": ["data"], "date": "2026-12-06"},
        )
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn("TOPIC=rescore-2026-12-06-data-1a2b3c4. Never merge.", write)
        self.assertEqual(9, out["result"]["written"]["pr"])

    def test_rescore_counts_up_when_its_branch_already_exists(self) -> None:
        out = self.run_flow(
            "rescore",
            {**self.ux_answers(), "measure ax": self.AX, "write": {"pr": 9, "slips": [], "left": ""}},
            {"categories": ["ux", "ax"], "date": "2026-12-06"},
        )
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn("branch agent/claude/rescore-2026-12-06-ux-ax-0123456 already exists", write)
        self.assertIn("TOPIC=rescore-2026-12-06-ux-ax-0123456-2, then -3", write)
        self.assertIn("never shorten TOPIC or name the branch by hand", write)

    def test_rescore_with_a_broken_ux_section_still_measures_the_others(self) -> None:
        cards = {"measures": {"data": ["Run check_data.py."]}, "ux_error": "Website UX lists no slices"}
        out = self.run_flow(
            "rescore",
            {"read cards": cards, "measure data": self.AREAS, "write": {"pr": 9, "slips": [], "left": ""}},
            {"categories": ["data", "ux"], "date": "2026-12-06"},
        )
        self.assertEqual(["ux"], out["result"]["missing"])
        self.assertEqual(["data"], [m["id"] for m in out["result"]["measured"]])
        self.assertIn("Website UX lists no slices", out["result"]["not_measured"]["ux"])
        self.assertFalse(any(c["label"].startswith("measure ux") for c in out["calls"]))

    def test_rescore_never_measures_a_category_with_no_measures_listed(self) -> None:
        args = {"categories": ["data", "ax", "code"], "date": "2026-12-06"}
        for measures in (
            {"data": ["Run check_data.py."], "code": []},
            {"data": ["Run check_data.py."], "ax": [" "], "code": []},
        ):
            with self.subTest(measures=measures):
                out = self.run_flow(
                    "rescore",
                    {
                        "read cards": {"measures": measures},
                        "measure": self.AREAS,
                        "write": {"pr": 9, "slips": [], "left": ""},
                    },
                    args,
                )
                self.assertEqual(["ax"], out["result"]["missing"])
                # why: code's measure is report_cards_v2.py's card, so the wiki's list does not decide it (LE-4)
                self.assertEqual(["data", "code"], [m["id"] for m in out["result"]["measured"]])
                self.assertNotIn("measure ax", [c["label"] for c in out["calls"]])
        out = self.run_flow("rescore", {"read cards": {"measures": {}}, "measure": self.AREAS}, args)
        self.assertEqual(["data", "ax"], out["result"]["missing"])
        self.assertEqual(["code"], [m["id"] for m in out["result"]["measured"]])

    def test_rescore_records_code_by_v2_and_never_by_hand(self) -> None:
        sha = "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"
        write = {"pr": 9, "slips": [], "left": ""}
        out = self.run_flow(
            "rescore",
            {"read cards": self.CARDS, "measure code": {**self.AREAS, "commit": sha}, "write": write},
            {"categories": ["code"], "label": "after Q's", "date": "2026-12-06"},
        )
        prompts = {c["label"]: c["prompt"] for c in out["calls"]}
        self.assertIn("- m1: python3 factory/agent/report_cards_v2.py measure", prompts["measure code"])
        self.assertIn('the score is the v2 file\'s "code" card exactly (R57)', prompts["measure code"])
        w = prompts["write scores"]
        self.assertIn("python3 factory/agent/report_cards_v2.py record --label 'after Q'\\''s' --card code.", w)
        self.assertIn("except for code, append", w)
        self.assertIn("Never append, edit or type a code value or table in scores.json yourself", w)
        self.assertIn("is not 1a2b3c4d5e6f, name both commits", w)
        self.assertNotIn("--ux-file", w)
        self.assertNotIn("ux_content_answers.csv", w)

    def test_rescore_records_ux_and_code_in_one_call(self) -> None:
        out = self.run_flow(
            "rescore",
            {
                **self.ux_answers(),
                "measure code": {**self.AREAS, "commit": self.UX_SHA},
                "write": {"pr": 9, "slips": [], "left": ""},
            },
            {"categories": ["ux", "code", "data"], "label": "x", "date": "2026-12-06"},
        )
        w = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn(f"record --label 'x' --card ux --card code --ux-file '{self.UX_FILE}'.", w)
        self.assertEqual(1, w.count("report_cards_v2.py record"))
        self.assertIn("except for ux and code, append", w)

    def test_rescore_passes_local_to_ux_measure_only_when_asked(self) -> None:
        for local, want in ((True, True), ("1", True), (None, False), (False, False)):
            with self.subTest(local=local):
                args = {"categories": ["ux"], "date": "2026-12-06", **({} if local is None else {"local": local})}
                out = self.run_flow("rescore", self.ux_answers(), args)
                script = next(c["prompt"] for c in out["calls"] if c["label"] == "measure ux script")
                self.assertEqual(want, "make ux-measure COMMIT=origin/main JSON=1 LOCAL=1" in script)
                self.assertEqual(want, "keeps the run on this Mac" in script)
                self.assertEqual(not want, "sends the run to the Windows box when the Mac is busy" in script)

    def test_rescore_starts_the_pr_body_with_the_lane_line(self) -> None:
        lane = "Lane UF-R of wiki/projects/ux-facts.md"
        answers = {"read cards": self.CARDS, "measure data": self.AREAS, "write": {"pr": 9, "slips": [], "left": ""}}
        out = self.run_flow("rescore", answers, {"categories": ["data"], "date": "2026-12-06", "lane": lane})
        w = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn(
            f'TOPIC=rescore-2026-12-06-data-c. The PR body\'s first line is exactly "{lane}". Never merge.', w
        )
        out = self.run_flow("rescore", answers, {"categories": ["data"], "date": "2026-12-06"})
        self.assertNotIn("first line", next(c["prompt"] for c in out["calls"] if c["label"] == "write scores"))
        bad_args: list[tuple[str, object]] = [
            ("lane", v)
            for v in ("Lane UF-R", "Lane x of wiki/projects/a.md; rm -rf /", "lane UF-R of wiki/projects/ux-facts.md")
        ]
        # why: a LOCAL value the script does not know is refused, not read as false
        bad_args += [("local", v) for v in ("yes", "true", 2)]
        for key, bad in bad_args:
            with self.subTest(**{key: bad}):
                done = subprocess.run(
                    [
                        "node",
                        "-e",
                        HARNESS,
                        str(FLOWS / "rescore.js"),
                        "{}",
                        json.dumps({"categories": ["data"], "date": "2026-12-06", key: bad}),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertNotEqual(0, done.returncode)
                self.assertIn(f"args.{key}", done.stderr)

    def test_rescore_with_the_cards_unread_measures_nothing(self) -> None:
        out = self.run_flow("rescore", {"measure": self.AREAS}, {"categories": ["data", "ax"], "date": "2026-12-06"})
        self.assertEqual(["data", "ax"], out["result"]["missing"])
        self.assertEqual(["read cards"], [c["label"] for c in out["calls"]])


if __name__ == "__main__":
    unittest.main()
