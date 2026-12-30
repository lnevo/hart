"""Saved workflows, run under node with stub agents (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
import node_host  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
FLOWS = ROOT / ".claude/workflows"
READ_ONLY_AGENTS = (
    "advisor",
    "archive-researcher",
    "finding-verifier",
    "panel-tracer",
    "pr-reviewer",
    "repo-auditor",
    "site-reviewer",
    "voice-reviewer",
)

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


class LaneCase(unittest.TestCase):
    def run_flow(self, name: str, answers: dict, args: dict) -> dict:
        done = node_host.run(HARNESS, str(FLOWS / f"{name}.js"), json.dumps(answers), json.dumps(args))
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def run_lane(self, answers: dict, lane: dict) -> dict:
        return self.run_flow("lane", answers, {"lanes": [lane]})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Lane(LaneCase):
    LANE = {"id": "P-L99", "title": "t", "brief": "Do it.", "agentType": "tool-fixer"}

    def built(self, files: list[str]) -> dict:
        risky = any(not f.endswith(".md") for f in files)
        return {"pr": 5, "head": "a" * 40, "files": files, "risky": risky, "summary": "s", "left": ""}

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
        self.assertIn("then fix these verified findings", fix)
        for prompt in (fix, out["calls"][0]["prompt"]):
            self.assertIn("Do not edit wiki/projects/*.md", prompt)
            self.assertIn("the lead updates the lane's row when it lands the PR", prompt)
        self.assertTrue(out["result"][0]["ready"])
        self.assertEqual(1, out["result"][0]["fixed"])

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

    def test_the_read_only_agents_have_no_edit_or_write_tool(self) -> None:
        for name in READ_ONLY_AGENTS:
            with self.subTest(agent=name):
                front = (ROOT / f".claude/agents/{name}.md").read_text(encoding="utf-8").split("---")[1]
                rows = dict(line.split(": ", 1) for line in front.splitlines() if ": " in line)
                self.assertLessEqual({"Edit", "Write"}, set(rows.get("disallowedTools", "").split(", ")))


if __name__ == "__main__":
    unittest.main()
