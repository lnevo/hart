"""Saved workflows, run under node with stub agents (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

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
  calls.push({ label: opts.label, agentType: opts.agentType || '', effort: opts.effort || '', isolation: opts.isolation || '', prompt })
  const key = Object.keys(answers).find((k) => opts.label.startsWith(k))
  return key === undefined ? null : answers[key]
}
const pipeline = (items, ...stages) => Promise.all(items.map(async (item, i) => {
  let r = item
  for (const [n, s] of stages.entries()) { r = await (n === 0 ? s(item, item, i) : s(r, item, i)) }
  return r
}))
const parallel = (thunks) => Promise.all(thunks.map((t) => t().catch(() => null)))
const logs = []
const src = fs.readFileSync(file, 'utf8').replace('export const meta', 'const meta')
const run = new Function('agent', 'pipeline', 'parallel', 'log', 'phase', 'args', 'return (async () => {' + src + '})()')
run(agent, pipeline, parallel, (m) => logs.push(m), () => {}, JSON.parse(argsJson))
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
    LINE = "Reviewed: high review in the lane workflow, {n} finding(s), {fixed} fixed after finding-verifier, 0 left unfixed"

    def built(self, files: list[str]) -> dict:
        return {"pr": 5, "head": "abc", "files": files, "summary": "s", "left": ""}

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
        self.assertFalse(any(c["label"].startswith(("verify", "fix", "stamp")) for c in out["calls"]))
        self.assertEqual(
            [{"lane": "P-L99", "pr": 5, "ready": True}],
            [{k: r[k] for k in ("lane", "pr", "ready")} for r in out["result"]],
        )
        self.assertIn("make land PR=5", out["logs"][-1])

    def test_a_risky_lane_fixes_on_the_same_pr_and_is_reviewed_again(self) -> None:
        finding = {"file": "tools/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["tools/agent/x.py"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
                "fix": self.built(["tools/agent/x.py"]),
                "re-review": {"findings": []},
                "stamp": {"pr": 5, "line": self.LINE.format(n=1, fixed=1)},
            },
            {"lanes": [self.LANE]},
        )
        labels = [c["label"] for c in out["calls"]]
        self.assertEqual(
            ["build P-L99", "review P-L99", "verify P-L99", "fix P-L99", "re-review P-L99", "stamp P-L99"], labels
        )
        self.assertEqual("high", out["calls"][1]["effort"])
        self.assertEqual("finding-verifier", out["calls"][2]["agentType"])
        editing = {c["label"]: c["isolation"] for c in out["calls"] if c["label"].startswith(("build", "fix"))}
        self.assertEqual({"build P-L99": "worktree", "fix P-L99": "worktree"}, editing)
        fix = out["calls"][3]["prompt"]
        self.assertIn(".claude/worktrees/p-l99-fix/", fix)
        self.assertIn("make wt TOPIC=p-l99-fix (no PROJECT)", fix)
        self.assertIn("make sync-main PR=5", fix)
        self.assertIn("make ready PR=5", fix)
        self.assertTrue(out["result"][0]["ready"])
        self.assertEqual(1, out["result"][0]["fixed"])
        stamp = out["calls"][5]
        self.assertEqual("tool-fixer", stamp["agentType"])
        self.assertIn(f"make reviewed PR=5 TEXT='{self.LINE.format(n=1, fixed=1)}'", stamp["prompt"])
        self.assertLess(stamp["prompt"].index("p-l99-fix"), stamp["prompt"].index(".claude/worktrees/p-l99,"))
        self.assertEqual(self.LINE.format(n=1, fixed=1), out["result"][0]["reviewed"])
        self.assertTrue(out["result"][0]["stamped"])

    def test_a_stamp_that_did_not_write_the_line_stops_the_lane(self) -> None:
        for stamp in (
            None,
            {"pr": 5, "line": "make reviewed: refused: x"},
            {"pr": 6, "line": self.LINE.format(n=0, fixed=0)},
        ):
            answers = {"build": self.built(["tools/agent/x.py"]), "review": {"findings": []}}
            out = self.run_flow("lane", {**answers, **({"stamp": stamp} if stamp else {})}, {"lanes": [self.LANE]})
            self.assertFalse(out["result"][0]["ready"])
            self.assertEqual("Reviewed: line not written on PR #5", out["result"][0]["stop"])

    def test_a_stopped_lane_gets_no_stamp(self) -> None:
        finding = {"file": "tools/agent/x.py", "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane",
            {
                "build": self.built(["tools/agent/x.py"]),
                "review": {"findings": [finding]},
                "verify": {"verdict": "CONFIRMED", "evidence": "e"},
                "fix": self.built(["tools/agent/x.py"]),
                "re-review": {"findings": [finding]},
            },
            {"lanes": [{**self.LANE, "checkout": "/x/wt"}]},
        )
        self.assertFalse(out["result"][0]["ready"])
        self.assertFalse(any(c["label"].startswith("stamp") for c in out["calls"]))

    def test_a_build_names_its_worktree_and_makes_it_when_missing(self) -> None:
        out = self.run_flow("lane", {}, {"lanes": [self.LANE]})
        build = out["calls"][0]["prompt"]
        self.assertIn(".claude/worktrees/p-l99/", build)
        self.assertIn("make wt TOPIC=p-l99 (no PROJECT)", build)
        self.assertIn("cd <main checkout>/.claude/worktrees/p-l99 &&", build)
        self.assertIn("TOPIC=p-l99. Never merge.", build)
        self.assertIn("Put nothing in front of make ready", build)
        self.assertNotIn("Do not run make wt", build)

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
        self.assertEqual("build returned no PR", out["result"][0]["stop"])

    def test_a_failed_review_or_verifier_stops_the_lane(self) -> None:
        out = self.run_flow("lane", {"build": self.built(["wiki/x.md"])}, {"lanes": [self.LANE]})
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("review agent returned nothing", out["result"][0]["stop"])
        finding = {"file": "a", "severity": "important", "summary": "bad", "scenario": "s"}
        out = self.run_flow(
            "lane", {"build": self.built(["wiki/x.md"]), "review": {"findings": [finding]}}, {"lanes": [self.LANE]}
        )
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("not verified", out["result"][0]["stop"])

    def test_a_prebuilt_pr_without_files_gets_the_deep_review(self) -> None:
        out = self.run_flow(
            "lane",
            {"review": {"findings": []}, "stamp": {"pr": 5, "line": self.LINE.format(n=0, fixed=0)}},
            {"lanes": [{**self.LANE, "pr": 5, "checkout": "/x/wt"}]},
        )
        self.assertEqual("high", out["calls"][0]["effort"])
        self.assertTrue(out["result"][0]["ready"])
        stamp = out["calls"][1]["prompt"]
        self.assertIn("Makefile has a reviewed: target", stamp)
        self.assertLess(stamp.index("/x/wt"), stamp.index(".claude/worktrees/p-l99"))
        self.assertNotIn("p-l99-fix", stamp)

    def test_rescore_needs_a_real_date(self) -> None:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "rescore.js"), "{}", json.dumps({"categories": ["ux"]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotEqual(0, done.returncode)
        self.assertIn("args.date", done.stderr)

    def test_rescore_measures_each_category_then_writes_once(self) -> None:
        areas = {"commit": "c", "areas": [{"area": "a", "score": 8, "measured": "m"}], "value": 8, "held_back": ""}
        out = self.run_flow(
            "rescore",
            {"measure": areas, "write": {"pr": 9, "slips": [], "left": ""}},
            {"categories": ["ux", "ax"], "label": "after x", "date": "2026-12-06"},
        )
        types = {c["label"]: c["agentType"] for c in out["calls"]}
        self.assertEqual("site-reviewer", types["measure ux"])
        self.assertEqual("repo-auditor", types["measure ax"])
        self.assertEqual(9, out["result"]["written"]["pr"])
        self.assertEqual(1, sum(c["label"] == "write scores" for c in out["calls"]))
        self.assertEqual("worktree", next(c["isolation"] for c in out["calls"] if c["label"] == "write scores"))


if __name__ == "__main__":
    unittest.main()
