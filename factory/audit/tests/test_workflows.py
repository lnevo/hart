"""Saved workflows, run under node with stub agents (wiki/projects/process-reset.md, P-L31)."""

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

ROOT = hartlib.root.REPO_ROOT
FLOWS = ROOT / ".claude/workflows"

HARNESS = r"""
const fs = require('fs')
const [file, answersJson, argsJson] = process.argv.slice(1)
const answers = JSON.parse(answersJson)
const calls = []
const agent = async (prompt, opts) => {
  calls.push({ label: opts.label, agentType: opts.agentType || '', effort: opts.effort || '', model: opts.model || '', isolation: opts.isolation || '', schema: opts.schema || null, prompt })
  const key = Object.keys(answers).find((k) => opts.label.startsWith(k))
  // a list answers the label's calls in turn, in the order they start
  return key === undefined ? null : Array.isArray(answers[key]) ? answers[key].shift() : answers[key]
}
const pipeline = (items, ...stages) => Promise.all(items.map(async (item, i) => {
  let r = item
  for (const [n, s] of stages.entries()) { r = await (n === 0 ? s(item, item, i) : s(r, item, i)) }
  return r
}))
const parallel = (thunks) => Promise.all(thunks.map((t) => t().catch(() => null)))
const logs = []
const src = fs.readFileSync(file, 'utf8').replace('export const meta', 'const meta')
// the workflow runtime throws on argless new Date(), Date.now() and Math.random() (they break resume); so does this harness
class RunDate extends Date {
  constructor(...a) { if (!a.length) throw new Error('argless new Date() throws in a workflow'); super(...a) }
  static now() { throw new Error('Date.now() throws in a workflow') }
}
const RunMath = Object.assign(Object.create(Math), { random: () => { throw new Error('Math.random() throws in a workflow') } })
const run = new Function('agent', 'pipeline', 'parallel', 'log', 'phase', 'args', 'Date', 'Math', 'return (async () => {' + src + '})()')
run(agent, pipeline, parallel, (m) => logs.push(m), () => {}, JSON.parse(argsJson), RunDate, RunMath)
  .then((result) => console.log(JSON.stringify({ result, calls, logs })))
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Lane(unittest.TestCase):
    def run_flow(self, name: str, answers: dict, args: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / f"{name}.js"), json.dumps(answers), json.dumps(args)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    LANE = {"id": "P-L99", "title": "t", "brief": "Do it.", "agentType": "tool-fixer"}

    def built(self, files: list[str]) -> dict:
        return {"pr": 5, "head": "a" * 40, "files": files, "summary": "s", "left": ""}

    def test_a_low_risk_lane_gets_a_low_review_and_nits_are_dropped(self) -> None:
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["wiki/projects/x.md"]),
                "review": {"findings": [{"file": "a", "severity": "nit", "summary": "n", "scenario": "s"}]},
            },
            {"project": "wiki/projects/x.md", "lanes": [self.LANE]},
        )
        review = next(c for c in out["calls"] if c["label"].startswith("review"))
        self.assertEqual("low", review["effort"])
        self.assertEqual("sonnet", review["model"])
        self.assertFalse(any(c["label"].startswith(("verify", "fix")) for c in out["calls"]))
        self.assertEqual(
            [{"lane": "P-L99", "pr": 5, "ready": True}],
            [{k: r[k] for k in ("lane", "pr", "ready")} for r in out["result"]],
        )
        self.assertIn("make land PR=5", out["logs"][-1])
        self.assertIn("make close-project PROJECT=x in a worktree", out["logs"][-1])

    def test_with_no_project_the_lanes_are_unowned_in_every_command(self) -> None:
        one_off = {"id": "U-7", "title": "t", "brief": "Review it.", "agentType": "tool-fixer"}
        built = self.run_flow(
            "lane",
            {"build": self.built(["README.md"]), "review": {"findings": [], "head": "a" * 40}},
            {"lanes": [one_off]},
        )
        build = built["calls"][0]["prompt"]
        self.assertIn('The PR body starts "Lane U-7 of unowned"', build)
        reviewed = self.run_flow(
            "lane",
            {"review": {"findings": [], "head": "a" * 40}},
            {"lanes": [{**one_off, "pr": 7, "head": "a" * 40, "files": ["x"]}]},
        )
        prompts = build + "".join(c["prompt"] for c in reviewed["calls"])
        self.assertIn("make note PROJECT=unowned LANE=U-7 ETA=+", prompts)
        self.assertNotIn("the project page", prompts)
        self.assertNotRegex(prompts, r"PROJECT=(?!unowned\b)")
        self.assertTrue(reviewed["result"][0]["ready"])
        logs = "\n".join(reviewed["logs"])
        self.assertIn("make land PR=7", logs)
        self.assertNotIn("close-project", logs)

    def test_a_risky_lane_fixes_on_the_same_pr_and_is_reviewed_again(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["factory/agent/x.py"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                "fix": {**self.built(["factory/agent/x.py"]), "head": "b" * 40},
                "re-review": {"findings": [], "head": "b" * 40},
            },
            {"lanes": [self.LANE]},
        )
        labels = [c["label"] for c in out["calls"]]
        self.assertEqual(["build P-L99", "review P-L99", "verify P-L99", "fix P-L99", "re-review P-L99"], labels)
        self.assertEqual("high", out["calls"][1]["effort"])
        self.assertEqual("finding-verifier", out["calls"][2]["agentType"])
        self.assertEqual(
            {"review P-L99": "", "verify P-L99": "opus", "re-review P-L99": ""},
            {c["label"]: c["model"] for c in out["calls"] if c["label"].startswith(("review", "verify", "re-review"))},
        )
        editing = {c["label"]: c["isolation"] for c in out["calls"] if c["label"].startswith(("build", "fix"))}
        self.assertEqual({"build P-L99": "worktree", "fix P-L99": "worktree"}, editing)
        fix = out["calls"][3]["prompt"]
        self.assertIn("make wt TOPIC=p-l99-fix (no PROJECT)", fix)
        self.assertIn("cd <main checkout>/.claude/worktrees/p-l99-fix &&", fix)
        self.assertIn("make sync-main PR=5", fix)
        self.assertIn("make ready PR=5", fix)
        self.assertIn("make ready PR=5 keeps your branch as it is and pushes to PR #5's head branch", fix)
        self.assertNotIn("renames", fix)
        for prompt in (fix, out["calls"][0]["prompt"]):
            self.assertIn("Do not edit wiki/projects/*.md", prompt)
            self.assertIn("the lead updates the lane's row when it lands the PR", prompt)
        self.assertTrue(out["result"][0]["ready"])
        self.assertEqual(1, out["result"][0]["fixed"])

    def test_a_build_works_in_the_harness_worktree_and_makes_one_only_from_the_main_checkout(self) -> None:
        out = self.run_flow("lane", {}, {"lanes": [self.LANE]})
        build = out["calls"][0]["prompt"]
        self.assertIn("work in place there and do not run make wt", build)
        self.assertIn("make ready renames the worktree-wf_ branch to agent/claude/p-l99", build)
        self.assertIn("Only when you start in the main checkout, which is read-only, run make wt TOPIC=p-l99", build)
        self.assertIn("cd <main checkout>/.claude/worktrees/p-l99 &&", build)
        self.assertIn("TOPIC=p-l99. Never merge.", build)
        self.assertIn("Put nothing in front of make ready", build)
        self.assertIn("make ready takes the session from your environment", build)

    def test_the_first_note_logs_the_lane_description_safe_in_double_quotes(self) -> None:
        cases = (
            ({**self.LANE, "title": 'Portal "lane" `data` $HOME \\ check'}, 'WHAT="Portal lane data HOME check"'),
            ({**self.LANE, "title": "", "brief": "Fix the  thing.\nThen more."}, 'WHAT="Fix the thing."'),
            ({**self.LANE, "what": "Given line.", "title": "t"}, 'WHAT="Given line."'),
        )
        for lane, what in cases:
            with self.subTest(what=what):
                build = self.run_flow("lane", {}, {"project": "wiki/projects/x.md", "lanes": [lane]})["calls"][0]
                self.assertIn(f'TEXT="build started" {what} (the lane', build["prompt"])

    def test_the_launch_note_comes_first_so_the_worktree_is_never_an_unowned_lane(self) -> None:
        # why: lane HK-L5: U-wf_82e26a54-a79-1 was HK-L1's worktree; its build agent read the brief and posted no note
        build = self.run_flow("lane", {}, {"project": "wiki/projects/x.md", "lanes": [self.LANE]})["calls"][0]
        first = build["prompt"].splitlines()[0]
        self.assertTrue(first.startswith("Before anything else, in the folder you start in, run make note PROJECT=x"))
        self.assertIn(f"LANE={self.LANE['id']} ETA=+50m", first)
        self.assertEqual(build["prompt"].count('TEXT="build started"'), 1, "one note, not a second in the standing")

    def test_a_lane_with_no_description_is_not_built(self) -> None:
        lane = {**self.LANE, "title": "", "brief": "  "}
        out = self.run_flow("lane", {"build": self.built(["x"])}, {"project": "wiki/projects/x.md", "lanes": [lane]})
        self.assertEqual([], out["calls"])
        (got,) = out["result"]
        self.assertEqual((got["ready"], got["pr"]), (False, None))
        self.assertIn("P-L99 has no description", got["stop"])

    def test_the_progress_note_stays_in_the_worktree(self) -> None:
        build = self.run_flow("lane", {}, {"lanes": [self.LANE]})["calls"][0]["prompt"]
        self.assertIn("make orient lists it under your worktree", build)
        self.assertIn("Do not copy it yourself.", build)

    def test_each_round_posts_the_lane_eta_as_minutes_from_now(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["factory/agent/x.py"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                "fix": {**self.built(["factory/agent/x.py"]), "head": "b" * 40},
                "re-review": {"findings": [], "head": "b" * 40},
            },
            {"project": "wiki/projects/process-reset.md", "lanes": [self.LANE]},
        )
        prompts = {c["label"]: c["prompt"] for c in out["calls"]}
        note = 'make note PROJECT=process-reset LANE=P-L99 ETA=+{}m TEXT="{}"'
        self.assertIn(note.format(50, "build started"), prompts["build P-L99"])
        self.assertNotIn("Do not run make note", prompts["build P-L99"])
        self.assertIn(note.format(50, "review done, fix round next"), prompts["review P-L99"])
        self.assertIn(note.format(15, "review done, waits on check"), prompts["review P-L99"])
        self.assertIn("BODY_FILE=<file> ETA=+50m", prompts["fix P-L99"])
        low = self.run_flow(
            "lane",
            {
                "build": self.built(["wiki/x.md"]),
                "review": {"findings": [{**finding, "file": "wiki/x.md"}]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.md:3"},
                "fix": {**self.built(["wiki/x.md"]), "head": "b" * 40},
            },
            {"project": "wiki/projects/process-reset.md", "lanes": [self.LANE]},
        )
        fix = next(c["prompt"] for c in low["calls"] if c["label"].startswith("fix"))
        self.assertIn("BODY_FILE=<file> ETA=+15m", fix)

    def test_a_fix_on_another_pr_or_a_build_without_one_stops_the_lane(self) -> None:
        finding = {"file": "Makefile", "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["Makefile"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "PLAUSIBLE", "evidence": "e"},
                "fix": {**self.built(["Makefile"]), "pr": 6},
            },
            {"lanes": [self.LANE]},
        )
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("did not update PR #5", out["result"][0]["stop"])
        out = self.run_flow("lane", {}, {"lanes": [self.LANE]})
        self.assertIn("no PR found for lane P-L99", out["result"][0]["stop"])

    def test_a_build_with_no_result_is_found_on_github_and_reviewed(self) -> None:
        for empty in (None, {"pr": 5, "head": "", "files": [], "summary": "", "left": ""}):
            with self.subTest(empty=empty):
                out = self.run_flow(
                    "lane",
                    {
                        "build": empty,
                        "find PR": self.built(["wiki/x.md"]),
                        "review": {"findings": [], "head": "a" * 40},
                    },
                    {"lanes": [self.LANE]},
                )
                labels = [c["label"] for c in out["calls"]]
                self.assertEqual(["build P-L99", "find PR P-L99", "review P-L99"], labels)
                find = out["calls"][1]
                self.assertEqual(("", ""), (find["isolation"], find["agentType"]))
                self.assertIn('"Lane P-L99 of" in:body', find["prompt"])
                self.assertIn("--head agent/claude/p-l99", find["prompt"])
                self.assertTrue(out["result"][0]["ready"])
                self.assertEqual("a" * 40, out["result"][0]["head"])
                self.assertIn("build agent returned no result", out["result"][0]["left"])

    def test_a_build_with_no_result_and_no_pr_on_github_stops(self) -> None:
        for found in (None, {"pr": 0, "head": "", "files": [], "summary": "", "left": "none"}):
            with self.subTest(found=found):
                out = self.run_flow("lane", {"find PR": found}, {"lanes": [self.LANE]})
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn("no PR found for lane P-L99", out["result"][0]["stop"])
                self.assertFalse(any(c["label"].startswith("review") for c in out["calls"]))

    OLD = "a" * 40
    NEW = "b" * 40

    def fix_round(
        self, read: dict | None, files: tuple[str, ...] = ("factory/agent/x.py",), again: dict | None = None
    ) -> dict:
        finding = {"file": files[0], "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        return self.run_flow(
            "lane",
            {
                "build": {**self.built(list(files)), "head": self.OLD},
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                "read PR": read,
                "re-review": again if again is not None else {"findings": [], "head": self.NEW},
            },
            {"lanes": [self.LANE]},
        )

    def test_a_fix_with_no_result_reads_the_new_head_and_is_reviewed_again(self) -> None:
        out = self.fix_round({**self.built(["factory/agent/x.py"]), "head": self.NEW})
        labels = [c["label"] for c in out["calls"]]
        steps = ["build", "review", "verify", "fix", "read PR", "re-review"]
        self.assertEqual([f"{s} P-L99" for s in steps], labels)
        self.assertIn("gh pr view 5", out["calls"][4]["prompt"])
        self.assertEqual("", out["calls"][4]["isolation"])
        self.assertIn("Check that each of these verified findings is fixed", out["calls"][5]["prompt"])
        self.assertIn("1. bad (factory/agent/x.py:3)", out["calls"][5]["prompt"])
        self.assertTrue(out["result"][0]["ready"])
        self.assertEqual(self.NEW, out["result"][0]["head"])
        self.assertIn("fix agent returned no result", out["result"][0]["left"])

    def test_a_low_risk_fix_with_no_result_still_gets_the_second_review(self) -> None:
        read = {**self.built(["wiki/x.md"]), "head": self.NEW}
        out = self.fix_round(read, files=("wiki/x.md",))
        labels = [c["label"] for c in out["calls"]]
        self.assertEqual([f"{s} P-L99" for s in ["build", "review", "verify", "fix", "read PR", "re-review"]], labels)
        self.assertIn("1. bad (wiki/x.md:3)", out["calls"][5]["prompt"])
        self.assertTrue(out["result"][0]["ready"])
        left = {"file": "wiki/x.md", "severity": "important", "summary": "still bad", "scenario": "s"}
        out = self.fix_round(read, files=("wiki/x.md",), again={"findings": [left]})
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("second review: 1 important findings", out["result"][0]["stop"])

    def test_a_low_risk_fix_with_its_own_result_skips_the_second_review(self) -> None:
        finding = {"file": "wiki/x.md", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["wiki/x.md"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.md:3"},
                "fix": {**self.built(["wiki/x.md"]), "head": self.NEW},
            },
            {"lanes": [self.LANE]},
        )
        self.assertFalse(any(c["label"].startswith("re-review") for c in out["calls"]))
        self.assertTrue(out["result"][0]["ready"])

    def test_a_fix_with_no_result_and_no_new_head_stops(self) -> None:
        for read, words in (
            ({**self.built(["factory/agent/x.py"]), "head": self.OLD}, "head did not move"),
            ({**self.built(["factory/agent/x.py"]), "head": self.OLD.upper()}, "head did not move"),
            ({**self.built(["factory/agent/x.py"]), "head": self.OLD[:7]}, "head did not move"),
            ({**self.built(["factory/agent/x.py"]), "head": "not-a-sha"}, "head did not move"),
            ({**self.built(["factory/agent/x.py"]), "pr": 6, "head": self.NEW}, "could not be read"),
            (None, "could not be read"),
        ):
            with self.subTest(read=read and read["head"], words=words):
                out = self.fix_round(read)
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn(words, out["result"][0]["stop"])
                self.assertFalse(any(c["label"].startswith("re-review") for c in out["calls"]))

    def test_a_short_or_missing_build_head_never_counts_as_a_fix(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        prebuilt = {**self.LANE, "pr": 5, "files": ["factory/agent/x.py"]}
        cases = (
            (self.OLD[:7], self.LANE, self.OLD, "head did not move"),
            (self.OLD[:12].upper(), self.LANE, self.OLD, "head did not move"),
            (None, prebuilt, self.NEW, "head could not be read"),
        )
        for built, lane, now, words in cases:
            with self.subTest(built=built):
                out = self.run_flow(
                    "lane",
                    {
                        "build": {**self.built(["factory/agent/x.py"]), "head": built},
                        "review": {"findings": [finding]},
                        "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                        "read PR": {**self.built(["factory/agent/x.py"]), "head": now},
                    },
                    {"lanes": [lane]},
                )
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn(words, out["result"][0]["stop"])

    def test_every_editing_prompt_asks_for_the_full_head(self) -> None:
        out = self.fix_round(None)
        for call in out["calls"]:
            if call["label"].startswith(("build", "fix")):
                self.assertIn("the full 40-character headRefOid", call["prompt"])

    def test_a_failed_review_or_verifier_stops_the_lane(self) -> None:
        out = self.run_flow("lane", {"build": self.built(["wiki/x.md"])}, {"lanes": [self.LANE]})
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("review: none returned", out["result"][0]["stop"])
        finding = {"file": "a", "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane", {"build": self.built(["wiki/x.md"]), "review": {"findings": [finding]}}, {"lanes": [self.LANE]}
        )
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("not verified", out["result"][0]["stop"])

    EMPTY_REVIEWS: tuple[object, ...] = (
        None,
        {},
        {"findings": None},
        {"findings": "none"},
        {"result": []},
        {"findings": [None]},
    )

    def test_a_review_with_no_findings_list_stops_the_lane(self) -> None:
        for files in (["wiki/x.md"], ["factory/agent/x.py"]):
            for empty in self.EMPTY_REVIEWS:
                with self.subTest(files=files, review=empty):
                    out = self.run_flow("lane", {"build": self.built(files), "review": empty}, {"lanes": [self.LANE]})
                    lane = out["result"][0]
                    self.assertFalse(lane["ready"])
                    self.assertEqual("review: none returned (no findings list)", lane["stop"])
                    self.assertNotIn("reviewed", lane)
                    self.assertFalse(any(c["label"].startswith(("verify", "fix")) for c in out["calls"]))
                    self.assertEqual([], out["logs"])

    def test_a_second_review_with_no_findings_list_stops_the_lane(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        for empty in self.EMPTY_REVIEWS:
            with self.subTest(again=empty):
                answers: dict[str, object] = {
                    "build": self.built(["factory/agent/x.py"]),
                    "review": {"findings": [finding]},
                    "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                    "fix": {**self.built(["factory/agent/x.py"]), "head": self.NEW},
                }
                if empty is not None:
                    answers["re-review"] = empty
                out = self.run_flow("lane", answers, {"lanes": [self.LANE]})
                self.assertIn("re-review P-L99", [c["label"] for c in out["calls"]])
                self.assertFalse(out["result"][0]["ready"])
                self.assertEqual("second review: none returned (no findings list)", out["result"][0]["stop"])

    def test_a_verifier_with_no_verdict_stops_the_lane(self) -> None:
        finding = {"file": "a", "severity": "important", "summary": "bad", "scenario": "s"}
        for verdict in ({}, {"verdict": "MAYBE", "evidence": "e"}, {"evidence": "e"}):
            with self.subTest(verdict=verdict):
                out = self.run_flow(
                    "lane",
                    {"build": self.built(["wiki/x.md"]), "review": {"findings": [finding]}, "verify": verdict},
                    {"lanes": [self.LANE]},
                )
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn("not verified", out["result"][0]["stop"])

    def test_a_prebuilt_pr_without_files_gets_the_deep_review(self) -> None:
        out = self.run_flow("lane", {"review": {"findings": [], "head": "a" * 40}}, {"lanes": [{**self.LANE, "pr": 5}]})
        self.assertEqual("high", out["calls"][0]["effort"])
        self.assertEqual("", out["calls"][0]["model"])
        self.assertTrue(out["result"][0]["ready"])

    def test_a_low_risk_verify_runs_on_the_sonnet_model_of_its_agent_file(self) -> None:
        finding = {"file": "a", "line": 1, "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["wiki/x.md"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "WRONG", "evidence": "a:1"},
            },
            {"lanes": [self.LANE]},
        )
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))
        self.assertEqual("", verify["model"])
        front = (ROOT / ".claude/agents/finding-verifier.md").read_text().split("---")[1]
        self.assertIn("\nmodel: sonnet\n", front)

    # why: the rescore fixtures stay here; test_workflows_rescore*.py borrow them from Lane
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


if __name__ == "__main__":
    unittest.main()
