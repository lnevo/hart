"""Rescore of Agent experience by its own repo-auditor: wiki/projects/ax-uplift.md (AX-L5)."""

from __future__ import annotations

import copy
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


ARGS = {"categories": ["ax"], "date": "2026-12-08"}
WRITE = {"pr": 9, "slips": [], "left": ""}


def changed(path: str, value: Any) -> dict[str, Any]:
    out = copy.deepcopy(test_workflows.Lane.AX)
    *parents, last = path.split(".")
    node = out
    for key in parents:
        node = node[int(key)] if isinstance(node, list) else node[key]
    if value is DROP:
        del node[last]
    elif isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value
    return out


DROP = object()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RescoreAx(unittest.TestCase):
    # why: borrowed, not inherited, so the Lane tests do not run twice
    run_flow = test_workflows.Lane.run_flow
    AX, AX_AREAS, AREAS, CARDS = (
        test_workflows.Lane.AX,
        test_workflows.Lane.AX_AREAS,
        test_workflows.Lane.AREAS,
        test_workflows.Lane.CARDS,
    )

    def flow(self, answer: Any) -> dict[str, Any]:
        return self.run_flow("rescore", {"read cards": self.CARDS, "measure ax": answer, "write": WRITE}, ARGS)

    def test_ax_is_briefed_to_a_repo_auditor_with_its_areas_and_reads(self) -> None:
        out = self.flow(self.AX)
        call = next(c for c in out["calls"] if c["label"] == "measure ax")
        self.assertEqual("repo-auditor", call["agentType"])
        prompt = call["prompt"]
        self.assertIn("You are a separate auditor", prompt)
        self.assertIn("named exactly: " + ", ".join(self.AX_AREAS) + ".", prompt)
        self.assertIn("the ax table in docs/report-cards/scores.json", prompt)
        self.assertIn("- m1: Run the agent audit.", prompt)
        self.assertIn("with the Read tool, MEMORY.md first", prompt)
        self.assertIn("the three largest .claude/skills/*/SKILL.md by wc -w", prompt)
        self.assertIn('from "blocks" in the output of python3 factory/agent/agent_outcomes.py --json', prompt)
        self.assertIn("never carry a last score forward", prompt)
        required = call["schema"]["required"]
        for key in ("memory", "skills", "guard_split", "not_run"):
            self.assertIn(key, required)
        self.assertEqual(["ax"], [m["id"] for m in out["result"]["measured"]])
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn("For ax, its memory, skills and guard_split reads stay out of scores.json", write)

    def test_ax_without_its_reads_is_not_measured(self) -> None:
        cases = {
            "memory": (changed("memory", DROP), "no memory reads"),
            "no files": (changed("memory.files", 0), "no memory reads"),
            "one file unread": (changed("memory.files", 3), "2 memory files read of 3"),
            "no example": (changed("memory.read.0.example", " "), "a memory read with no file"),
            "verdict": (changed("memory.read.0.verdict", "fine"), "a memory read with no file"),
            "same file twice": (changed("memory.read.1.file", "MEMORY.md"), "a memory read with no file"),
            "two skills": (changed("skills", test_workflows.Lane.AX["skills"][:2]), "not three skill reads"),
            "skill words": (changed("skills.0.words", 0), "a skill read with no skill"),
            "same skill": (changed("skills.1.skill", "x"), "a skill read with no skill"),
            "guard split": (changed("guard_split", DROP), "no guard-block real, false, unsorted and test counts"),
            "unsorted": (changed("guard_split.unsorted", None), "no guard-block real, false, unsorted and test counts"),
            "areas": (changed("areas", test_workflows.Lane.AX["areas"][:5]), "areas Instructions"),
            "test count": (changed("guard_split.test", DROP), "no guard-block real, false, unsorted and test counts"),
            "other memory files": (changed("memory.read.1.file", "b.md"), "are not the folder's (MEMORY.md, a.md)"),
            "smaller skills": (changed("skills.2.skill", "w"), "are not the three largest (x, y, z)"),
            "not run": (changed("not_run", [{"measure": "m1", "why": "no memory folder"}]), "did not run: m1"),
        }
        for name, (answer, why) in cases.items():
            with self.subTest(name):
                out = self.flow(answer)
                self.assertEqual(["ax"], out["result"]["missing"])
                self.assertIsNone(out["result"]["written"])
                self.assertIn(why, out["result"]["not_measured"]["ax"])
                self.assertIn("its score stays as it is", out["logs"][0])

    def test_ax_reads_are_checked_against_a_list_the_read_step_made(self) -> None:
        out = self.flow(self.AX)
        read = out["calls"][0]["prompt"]
        self.assertIn("Also return ax: memory_dir", read)
        self.assertIn("three largest .claude/skills/*/SKILL.md by wc -w at origin/main", read)
        audit = next(c["prompt"] for c in out["calls"] if c["label"] == "measure ax")
        self.assertIn("/home/u/.claude/projects/-r/memory with the Read tool", audit)
        self.assertIn(": MEMORY.md, a.md.", audit)
        self.assertIn("by wc -w at the commit, x, y, z, each read whole", audit)
        cards = {**self.CARDS}
        for facts in (None, {**self.CARDS["ax"], "skills": ["x", "y"]}, {**self.CARDS["ax"], "memory_dir": "~/m"}):
            with self.subTest(facts=facts):
                cards["ax"] = facts
                out = self.run_flow("rescore", {"read cards": cards, "measure ax": self.AX}, ARGS)
                self.assertEqual(["ax"], out["result"]["missing"])
                self.assertIn("did not list the memory files", out["result"]["not_measured"]["ax"])
                self.assertNotIn("measure ax", [c["label"] for c in out["calls"]])
        self.assertNotIn(
            "Also return ax", self.run_flow("rescore", {}, {**ARGS, "categories": ["data"]})["calls"][0]["prompt"]
        )

    def test_ax_memory_examples_never_reach_the_write_step(self) -> None:
        secret = {**copy.deepcopy(self.AX)}
        secret["memory"]["read"][1]["example"] = "PRIVATE-FACT-123"
        out = self.flow(secret)
        audit = next(c["prompt"] for c in out["calls"] if c["label"] == "measure ax")
        self.assertIn("never quotes or names such a fact", audit)
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertNotIn("PRIVATE-FACT-123", write)
        self.assertIn('"verdict": "helps"', write)
        self.assertIn("the files by name only", write)

    def test_ax_missing_reads_leave_other_categories_measured(self) -> None:
        args = {"categories": ["data", "ax"], "date": "2026-12-08"}
        answers = {
            "read cards": self.CARDS,
            "measure data": self.AREAS,
            "measure ax": changed("skills", []),
            "write": WRITE,
        }
        out = self.run_flow("rescore", answers, args)
        self.assertEqual(["ax"], out["result"]["missing"])
        self.assertEqual(["data"], [m["id"] for m in out["result"]["measured"]])
        write = next(c["prompt"] for c in out["calls"] if c["label"] == "write scores")
        self.assertIn("Not measured, so not scored: ax (not three skill reads)", write)

    def test_measure_prompts_run_the_v2_script_not_the_removed_proposal(self) -> None:
        # why: lane S1-Fc removed make report-cards and its proposal file; a prompt naming them cannot run
        args = {"categories": ["data", "ax"], "date": "2026-12-08"}
        out = self.run_flow("rescore", {"read cards": self.CARDS}, args)
        for label in ("measure data", "measure ax"):
            prompt = next(c["prompt"] for c in out["calls"] if c["label"] == label)
            self.assertIn("python3 factory/agent/report_cards_v2.py measure", prompt)
            for gone in ("make report-cards", "proposal", "proposed", "judgment notes", "report_cards_rubric.toml"):
                self.assertNotIn(gone, prompt)
        ax = next(c["prompt"] for c in out["calls"] if c["label"] == "measure ax")
        self.assertIn("agent_outcomes.py --json", ax)


if __name__ == "__main__":
    unittest.main()
