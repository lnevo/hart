"""The report cards' PR gate (R59, floors by owner D1213-1e89): wiki/projects/report-card-ratchet.md, lane RC-L2."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit", "factory/audit/tests")

from repo_template import RepoTemplate  # noqa: E402
import report_cards_gate as gate  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SHIPPED_FLOOR_TAG = gate.FLOOR_TAG  # why: read before setUp sets it to None
# why: broken_md_links is a tree measure; merges is a window one, which the gate fills from the kept file
RUBRIC = (
    '[project."Knowledge"]\nbroken_md_links = [[0, 10], [10, 0]]\n'
    "[project.Workflow]\nmerges = [[0, 0], [100, 10]]\n"
    "[code.Size]\nfiles_over_1000_lines = [[0, 10], [10, 0]]\n"
)
FLOOR_RUBRIC = (
    '[project."Knowledge"]\nbroken_md_links = [[0, 10], [10, 0]]\n'
    "[project.Pages]\nstale_project_pages = [[0, 10], [10, 0]]\n"
    "[code.Size]\nfiles_over_1000_lines = [[0, 10], [10, 0]]\n"
)
PROV = {"commit": "aaaaaaaaaaaa", "measures": "bbbbbbbbbbbb", "rubric": "cccccccccccc"}
BASELINE = "aaaaaaaaaaaa/bbbbbbbbbbbb/cccccccccccc"
HEADER = "date,card,measures_fell,baseline,verdict,reason\n"
ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def kept(merges: float) -> dict[str, Any]:
    return {
        "commit": "a" * 40,
        "window": None,
        "measures": {"tree": {"broken_md_links": 0, "files_over_1000_lines": 0}, "window": {"merges": merges},
                     "machine": {}},
    }  # fmt: skip


class Repo:
    def __init__(self, folder: Path, init: bool = True) -> None:
        self.dir = folder
        if init:
            self.git("init", "-q", "-b", "main")

    def git(self, *args: str, env: Mapping[str, str] | None = None) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.dir, check=True, capture_output=True, text=True, env=dict(env or ENV)
        ).stdout.strip()

    def write(self, rel: str, text: str) -> None:
        (self.dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / rel).write_text(text, encoding="utf-8")

    def commit(self, msg: str, when: int | None = None) -> str:
        self.git("add", "-A")
        env = {**ENV, **({"GIT_COMMITTER_DATE": f"{when} +0000", "GIT_AUTHOR_DATE": f"{when} +0000"} if when else {})}
        self.git("commit", "-q", "-m", msg, env=env)
        return self.git("rev-parse", "HEAD")


class Gate(unittest.TestCase):
    template: RepoTemplate
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @classmethod
    def build(cls, folder: Path) -> None:
        repo = Repo(folder)
        point = {"date": "2026-12-08", "value": 9.0, "label": "start", "method": "v2", "provenance": PROV}
        scores = {"categories": [{"id": "project", "scores": [point]}, {"id": "code", "scores": [point]}]}
        repo.write(gate.RUBRIC, RUBRIC)
        repo.write(gate.SCORES, json.dumps(scores))
        repo.write(gate.DROPS, HEADER)
        repo.write(f"{gate.MEASURES}/aaaaaaaaaaaa-bbbbbbbbbbbb.json", json.dumps(kept(40)))
        cls.base = repo.commit("base")
        repo.git("update-ref", "refs/remotes/origin/main", cls.base)

    def setUp(self) -> None:
        self.repo = Repo(self.template.fresh(), init=False)
        self.measures: dict[str, dict[str, float]] = {self.base: {"broken_md_links": 2, "files_over_1000_lines": 1}}
        # why: these repos have no clean baseline tag, so the base is the floor unless a test sets FLOOR_TAG
        patch = mock.patch.object(gate, "FLOOR_TAG", None)
        patch.start()
        self.addCleanup(patch.stop)

    def measurer(self, root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
        return dict(self.measures[commit])

    def head(self, measures: dict[str, float], drops: str = "", msg: str = "head") -> str:
        self.repo.write("change.txt", msg)
        if drops:
            self.repo.write(gate.DROPS, HEADER + drops)
        sha = self.repo.commit(msg)
        self.measures[sha] = measures
        return sha

    def run_gate(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main(list(argv), root=self.repo.dir, measurer=self.measurer)
        return code, out.getvalue()

    def test_a_fall_under_the_floor_is_refused_naming_card_area_measures_and_the_way_on(self) -> None:
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn(
            "project fell 6.000 -> 4.500 (floor 6.0); areas under their floor: Knowledge 5.000 < 8.0; "
            "measures that fell: broken_md_links",
            out,
        )
        self.assertIn(".claude/skills/advisor", out)
        self.assertRegex(out, rf"\d{{4}}-\d\d-\d\d,project,broken_md_links,{BASELINE},accept,")
        self.assertNotIn("code fell", out)
        self.assertTrue(out.rstrip().endswith("REFUSED"))

    def test_an_accept_row_the_pr_adds_lets_the_drop_pass(self) -> None:
        row = f"2026-12-09,project,broken_md_links,{BASELINE},accept,the advisor accepted it\n"
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1}, drops=row)
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("accepted by drops.csv", out)

    def test_an_accept_row_already_on_main_does_not_pass_a_new_drop(self) -> None:
        row = f"2026-12-01,project,broken_md_links,{BASELINE},accept,an older drop\n"
        self.repo.write(gate.DROPS, HEADER + row)
        self.base = self.repo.commit("row on main")
        self.measures[self.base] = {"broken_md_links": 2, "files_over_1000_lines": 1}
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1})
        code, out = self.run_gate("--base", self.base)
        self.assertEqual(1, code, out)
        self.assertIn("passes only the PR that adds it", out)

    def test_an_accept_row_must_name_every_measure_that_fell(self) -> None:
        row = f"2026-12-09,project,stale_project_pages,{BASELINE},accept,another measure\n"
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1}, drops=row)
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn("does not name broken_md_links", out)

    def test_a_reject_row_refuses_the_change(self) -> None:
        row = f"2026-12-09,project,broken_md_links,{BASELINE},reject,not worth it\n"
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1}, drops=row)
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn("rejects this drop", out)

    def test_equal_cards_pass(self) -> None:
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("project 6.000 -> 6.000", out)

    def test_a_rise_passes(self) -> None:
        self.head({"broken_md_links": 0, "files_over_1000_lines": 0})
        self.assertEqual(0, self.run_gate()[0])

    def test_a_drift_only_measure_change_does_not_block(self) -> None:
        # why: the kept file's window measure is filled on both sides, so a worse kept value moves both alike
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})
        self.repo.write(f"{gate.MEASURES}/aaaaaaaaaaaa-bbbbbbbbbbbb.json", json.dumps(kept(1)))
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1}, msg="worse window measure kept")
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("project 4.050 -> 4.050", out)

    def test_a_rescale_for_a_new_rubric_passes_with_no_accept_row_and_keeps_the_floor_at_a_plus(self) -> None:
        # why: D1213-d0cd A: the head adds a weighted area that scores lower and scales the series; both sides are
        # why: scored by the head's rubric with the new area's measure filled alike, so nothing falls
        self.measures[self.base] = {"broken_md_links": 0, "files_over_1000_lines": 0}
        new_rubric = RUBRIC + "[project.Seams]\nseams = [[0, 10], [10, 0]]\n[options.weights.project]\nSeams = 0.2\n"
        self.repo.write(gate.RUBRIC, new_rubric)
        held = {**kept(100), "commit": "d" * 40}
        held["measures"]["machine"] = {"seams": 2.5}  # why: Seams 7.5; (10 + 10 + 0.2 * 7.5) / 2.2 = 9.773
        self.repo.write(f"{gate.MEASURES}/dddddddddddd-eeeeeeeeeeee.json", json.dumps(held))
        scaled = {"date": "2026-12-08", "value": 9.773, "label": "start", "method": "v2", "provenance": PROV,
                  "scaled": {"factor": 9.773 / 10, "from": 10.0, "rubric": "ffffffffffff"}}  # fmt: skip
        new = {"date": "2026-12-13", "value": 9.773, "label": "new areas", "method": "v2",
               "provenance": {"commit": "dddddddddddd", "measures": "eeeeeeeeeeee", "rubric": "ffffffffffff"}}  # fmt: skip
        cats = [{"id": "project", "scores": [scaled, new]}, {"id": "code", "scores": [scaled]}]
        self.repo.write(gate.SCORES, json.dumps({"categories": cats}))
        self.head({"broken_md_links": 0, "files_over_1000_lines": 0}, msg="new rubric, series rescaled")
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("project 9.773 -> 9.773", out)
        self.assertNotIn("accept", out)
        self.assertGreaterEqual(gate.floor(9.773), 9.6)

    def test_a_floor_lift_passes_the_rubric_change_and_a_later_product_drop_is_still_refused(self) -> None:
        # why: R64: the rubric records the card at its A+ floor with a lift; the gate adds it on both sides, so the
        # why: rubric change passes, and a code change that then lowers the card is a real drop under that floor
        self.measures[self.base] = {"broken_md_links": 0, "files_over_1000_lines": 0}
        lifted = RUBRIC + "[project.Seams]\nseams = [[0, 10], [10, 0]]\n[options.lift]\nproject = 1.267\n"
        self.repo.write(gate.RUBRIC, lifted)
        held = {**kept(100), "commit": "d" * 40}
        held["measures"]["machine"] = {"seams": 5}  # why: (10 + 10 + 5) / 3 = 8.333, lifted to 9.6
        self.repo.write(f"{gate.MEASURES}/dddddddddddd-eeeeeeeeeeee.json", json.dumps(held))
        new = {"date": "2026-12-14", "value": 9.6, "label": "new areas", "method": "v2",
               "provenance": {"commit": "dddddddddddd", "measures": "eeeeeeeeeeee", "rubric": "ffffffffffff"}}  # fmt: skip
        cats = [{"id": "project", "scores": [new]}, {"id": "code", "scores": [new]}]
        self.repo.write(gate.SCORES, json.dumps({"categories": cats}))
        changed = self.head({"broken_md_links": 0, "files_over_1000_lines": 0}, msg="new rubric at its floor")
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("project 9.600 -> 9.600", out)
        self.head({"broken_md_links": 1, "files_over_1000_lines": 0}, msg="a code change")
        code, out = self.run_gate("--base", changed)
        self.assertEqual(1, code, out)
        self.assertIn("project fell 9.600 -> 9.267 (floor 9.6)", out)

    def test_a_measure_the_head_lost_is_refused(self) -> None:
        self.head({"files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn("measured on the floor side, not on head", out)
        self.assertIn("broken_md_links", out)

    def test_a_gate_that_cannot_read_its_inputs_refuses(self) -> None:
        self.repo.write(gate.SCORES, "{not json")
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(2, code, out)
        self.assertIn("could not run", out)

    def test_a_side_that_times_out_cannot_run_and_is_no_refusal(self) -> None:
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})

        def slow(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
            raise subprocess.TimeoutExpired(["python3", "factory/repo/check_data.py"], 600)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main([], root=self.repo.dir, measurer=slow)
        self.assertEqual(2, code, out.getvalue())
        self.assertIn("could not run, so it refuses: TimeoutExpired", out.getvalue())

    def test_a_measure_error_cannot_run(self) -> None:
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})

        def no_ruff(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
            raise gate.cc.MeasureError("no ruff at the pinned version")

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(2, gate.main([], root=self.repo.dir, measurer=no_ruff))

    def main_moved(self, row: str) -> str:
        # why: main gains a drop through a merged PR (#77) since the branch's base; the head is built on top of it
        self.repo.git("checkout", "-q", "-b", "other")
        self.repo.write("other.txt", "main's change")
        if row:
            self.repo.write(gate.DROPS, HEADER + row)
        self.repo.commit("main's drop")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "Merge pull request #77 from lnevo/other", "other")
        tip = self.repo.git("rev-parse", "HEAD")
        self.repo.git("update-ref", "refs/remotes/origin/main", tip)
        self.measures[tip] = {"broken_md_links": 5, "files_over_1000_lines": 1}
        return tip

    def test_a_drop_main_let_through_does_not_fail_the_pr(self) -> None:
        tip = self.main_moved(f"2026-12-09,project,broken_md_links,{BASELINE},accept,main's own drop\n")
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1})
        code, out = self.run_gate("--base", self.base)
        self.assertEqual(0, code, out)
        self.assertIn(f"project fell 6.000 -> 4.500 (already on main: PR #77 ({tip[:12]}), before this PR)", out)
        self.assertIn("main's gate let it through", out)
        self.assertNotIn("this PR:", out)

    def test_a_drop_main_did_not_let_through_is_refused_and_named_as_main(self) -> None:
        tip = self.main_moved("")
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1})
        code, out = self.run_gate("--base", self.base)
        self.assertEqual(1, code, out)
        self.assertIn(f"whose drop: already on main: between {self.base[:12]} and {tip[:12]}, before this PR", out)
        self.assertIn("main's gate did not let it through", out)

    def test_the_prs_own_drop_on_top_of_main_is_named_as_this_pr(self) -> None:
        tip = self.main_moved(f"2026-12-09,project,broken_md_links,{BASELINE},accept,main's own drop\n")
        self.head({"broken_md_links": 5, "files_over_1000_lines": 3})
        code, out = self.run_gate("--base", self.base)
        self.assertEqual(1, code, out)
        self.assertIn("code fell 9.000 -> 7.000 (floor 9.0); areas under their floor: Size 7.000 < 9.0", out)
        self.assertIn(f"whose drop: this PR: its own change on top of main {tip[:12]}", out)
        self.assertIn("(already on main: PR #77", out)

    def test_a_drop_against_mains_tip_is_named_as_this_pr(self) -> None:
        self.head({"broken_md_links": 5, "files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn(f"whose drop: this PR: the base {self.base[:12]} is main's tip", out)
        self.assertNotIn("already on main", out)

    def floors(self, base: dict[str, float]) -> None:
        # why: Knowledge and Pages are tree areas the test sets on each side; the kept merges fill Workflow alike
        self.repo.write(gate.RUBRIC, FLOOR_RUBRIC)
        self.base = self.repo.commit("floor rubric")
        self.repo.git("update-ref", "refs/remotes/origin/main", self.base)
        self.measures[self.base] = base

    def test_a_dip_inside_its_letter_band_passes_with_no_verdict(self) -> None:
        # why: Knowledge 9.5 (A) to 9.4 and the card 9.25 (A-) to 9.2 stay in their letters, so no drops.csv row
        self.floors({"broken_md_links": 0.5, "stale_project_pages": 1})
        self.head({"broken_md_links": 0.6, "stale_project_pages": 1})
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        self.assertIn("project 9.250 -> 9.200", out)
        self.assertNotIn("fell", out)

    def test_an_area_under_its_floor_is_refused_while_the_card_rises(self) -> None:
        self.floors({"broken_md_links": 0.5, "stale_project_pages": 1})
        self.head({"broken_md_links": 0.8, "stale_project_pages": 0.5})
        code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn("project fell 9.250 -> 9.350 (floor 9.0); areas under their floor: Knowledge 9.200 < 9.3", out)
        self.assertIn("measures that fell: broken_md_links", out)

    def test_the_floor_commit_sets_the_letters_not_the_base(self) -> None:
        # why: once the clean baseline is tagged (FLOOR_TAG), its letters are the floors, whatever main holds
        self.floors({"broken_md_links": 0, "stale_project_pages": 0})
        tag = self.base
        self.repo.write("main.txt", "main moved")
        self.base = self.repo.commit("main moved")
        self.repo.git("update-ref", "refs/remotes/origin/main", self.base)
        self.measures[self.base] = {"broken_md_links": 0.8, "stale_project_pages": 0}
        self.head({"broken_md_links": 0.8, "stale_project_pages": 0})
        self.assertEqual(0, self.run_gate()[0])
        code, out = self.run_gate("--floor", tag)
        self.assertEqual(1, code, out)
        self.assertIn("Knowledge 9.200 < 9.6", out)
        with mock.patch.object(gate, "FLOOR_TAG", tag):
            self.assertEqual(1, self.run_gate()[0])

    def test_the_shipped_floor_tag_is_read_as_an_annotated_tag(self) -> None:
        # why: FLOOR_TAG names the clean baseline tag (owner D1214-fb2a); an annotated tag peels to its commit
        self.floors({"broken_md_links": 0, "stale_project_pages": 0})
        name = "clean-baseline-20261214"
        self.repo.git("tag", "-a", name, "-m", "clean baseline", self.base)
        self.repo.write("main.txt", "main moved")
        self.base = self.repo.commit("main moved")
        self.repo.git("update-ref", "refs/remotes/origin/main", self.base)
        self.measures[self.base] = {"broken_md_links": 0.8, "stale_project_pages": 0}
        self.head({"broken_md_links": 0.8, "stale_project_pages": 0})
        self.assertEqual(0, self.run_gate()[0])
        with mock.patch.object(gate, "FLOOR_TAG", name):
            code, out = self.run_gate()
        self.assertEqual(1, code, out)
        self.assertIn("Knowledge 9.200 < 9.6", out)
        self.assertEqual(name, SHIPPED_FLOOR_TAG)

    def test_the_cache_line_comes_before_the_verdict(self) -> None:
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})
        code, out = self.run_gate()
        self.assertEqual(0, code, out)
        lines = out.splitlines()
        cache = re.compile(r"report cards gate: cache (hit|miss), \d+ blobs measured \(\d+ read from the cache\)")
        at = [i for i, line in enumerate(lines) if cache.fullmatch(line)]
        verdict = [i for i, line in enumerate(lines) if line.startswith("report cards gate (floor ")]
        self.assertEqual((1, 1), (len(at), len(verdict)), out)
        self.assertLess(at[0], verdict[0])
        self.assertEqual("report cards gate: passed", lines[-1])

    def test_warm_measures_the_floor_and_head_once_each_and_gives_no_verdict(self) -> None:
        # why: check.yml's push run fills the per-file cache with --warm; a drop on head is no refusal there
        head = self.head({"broken_md_links": 9, "files_over_1000_lines": 9})
        seen: list[str] = []

        def measurer(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
            seen.append(commit)
            return self.measurer(root, commit, rubric, clock)

        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "HART_REPORT_CARDS_CACHE"}
        with (
            contextlib.redirect_stdout(out),
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(gate.cc, "prune", return_value=0) as prune,
        ):
            code = gate.main(["--warm", "--base", "HEAD", "--floor", self.base], root=self.repo.dir, measurer=measurer)
        prune.assert_not_called()  # why: without CI's own cache folder named, a Mac's ~/.cache is never pruned
        self.assertEqual(0, code, out.getvalue())
        self.assertEqual(sorted([self.base, head]), sorted(seen))
        self.assertIn("warmed", out.getvalue())
        self.assertNotIn("REFUSED", out.getvalue())
        seen.clear()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.dict(os.environ, {"HART_REPORT_CARDS_CACHE": str(self.repo.dir / "rc")}),
            mock.patch.object(gate.cc, "prune", return_value=3) as prune,
        ):
            gate.main(["--warm", "--base", "HEAD", "--floor", head], root=self.repo.dir, measurer=measurer)
        self.assertEqual([head], seen)
        prune.assert_called_once_with()

    def test_warm_that_cannot_measure_exits_2(self) -> None:
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})

        def broken(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
            raise gate.GateError("no ruff")

        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            mock.patch.dict(os.environ, {"HART_REPORT_CARDS_CACHE": str(self.repo.dir / "rc")}),
            mock.patch.object(gate.cc, "prune") as prune,
        ):
            code = gate.main(["--warm", "--base", "HEAD"], root=self.repo.dir, measurer=broken)
        self.assertEqual(2, code, out.getvalue())
        prune.assert_not_called()  # why: a failed measure keeps the restored cache whole

    def test_a_floor_tag_missing_from_the_clone_refuses_with_exit_2(self) -> None:
        # why: a CI checkout without tags cannot read the floor, so the gate fails closed
        self.head({"broken_md_links": 2, "files_over_1000_lines": 1})
        with mock.patch.object(gate, "FLOOR_TAG", "no-such-tag"):
            code, out = self.run_gate()
        self.assertEqual(2, code, out)
        self.assertIn("could not run", out)

    def test_with_a_tagged_floor_a_dip_under_mains_letter_but_not_the_floor_passes(self) -> None:
        # why: tag Knowledge 9.5 (floor 9.3); main raised it to 10 (floor 9.6); the head's 9.5 is under main's letter only
        self.floors({"broken_md_links": 0.5, "stale_project_pages": 0})
        tag = self.base
        self.repo.write("main.txt", "main moved")
        self.base = self.repo.commit("main moved")
        self.repo.git("update-ref", "refs/remotes/origin/main", self.base)
        self.measures[self.base] = {"broken_md_links": 0.5, "stale_project_pages": 0}
        tip = self.main_moved("")
        self.measures[tip] = {"broken_md_links": 0, "stale_project_pages": 0}
        self.head({"broken_md_links": 0.5, "stale_project_pages": 0})
        code, out = self.run_gate("--base", self.base)
        self.assertEqual(1, code, out)
        self.assertIn(f"whose drop: this PR: its own change on top of main {tip[:12]}", out)
        code, out = self.run_gate("--base", self.base, "--floor", tag)
        self.assertEqual(0, code, out)
        self.assertNotIn("fell", out)

    def test_a_score_under_the_lowest_cutoff_has_a_floor_of_zero(self) -> None:
        self.assertEqual(0.0, gate.floor(5.9))
        self.assertEqual(9.6, gate.floor(9.6))
        self.assertEqual(9.3, gate.floor(9.599))

    def agree(self, measures: dict[str, float]) -> int:
        # why: an agent's local run takes no arguments, check.yml's job --ci; one change, one verdict
        self.head(measures)
        ready_code, ready_out = self.run_gate()
        ci_code, ci_out = self.run_gate("--ci")
        self.assertEqual(ready_code, ci_code)
        timeless = lambda text: re.sub(r", \d+ s\)", ")", text)  # noqa: E731
        self.assertEqual(timeless(ready_out), timeless(ci_out))
        return ready_code

    def test_ci_and_make_ready_refuse_the_same_drop(self) -> None:
        self.assertEqual(1, self.agree({"broken_md_links": 5, "files_over_1000_lines": 1}))

    def test_ci_and_make_ready_pass_the_same_change(self) -> None:
        self.assertEqual(0, self.agree({"broken_md_links": 2, "files_over_1000_lines": 1}))


class OneClock(unittest.TestCase):
    def test_stale_pages_are_aged_by_the_clock_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            repo.write("wiki/projects/old.md", "x")
            start = 1_700_000_000
            repo.commit("page", when=start)
            self.assertEqual(0, m2.stale_project_pages(repo.dir, clock=start + 13 * 86400))
            self.assertEqual(1, m2.stale_project_pages(repo.dir, clock=start + 15 * 86400))

    def test_both_sides_get_head_commit_time(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            point = {"date": "2026-12-08", "value": 9.0, "method": "v2", "provenance": PROV}
            repo.write(gate.RUBRIC, RUBRIC)
            repo.write(gate.SCORES, json.dumps({"categories": [{"id": "project", "scores": [point]}]}))
            repo.write(gate.DROPS, HEADER)
            repo.write(f"{gate.MEASURES}/aaaaaaaaaaaa-bbbbbbbbbbbb.json", json.dumps(kept(40)))
            base = repo.commit("base", when=1_700_000_000)
            repo.write("x.txt", "x")
            head = repo.commit("head", when=1_700_100_000)
            clocks = []

            def measurer(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
                clocks.append(clock)
                return {"broken_md_links": 0}

            gate.gate(repo.dir, base, head, measurer)
            self.assertEqual([1_700_100_000, 1_700_100_000], clocks)

    def test_tree_measures_without_live_never_read_the_hosts(self) -> None:
        with mock.patch.object(m2, "drift", side_effect=AssertionError("drift read a host")):
            got = m2.data(ROOT, live=False)
        self.assertNotIn("drift_clean_share", got)


class MeasureSide(unittest.TestCase):
    def test_every_side_is_measured_with_the_ruff_root_checkout(self) -> None:
        # why: #2767 bumped ruff: the base side pinned 0.17.6, CI installed 0.17.7, and the gate refused to run
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            repo.write("requirements.txt", "ruff==0.17.6\n")
            base = repo.commit("base")
            repo.write("requirements.txt", "ruff==0.17.7\n")
            head = repo.commit("head")
            got: list[tuple[Path, Path | None]] = []

            def tree_measures(
                tree: Path, commit: str, rubric: Mapping[str, Any], opts: gate.v2.TreeOptions
            ) -> dict[str, float]:
                got.append((tree, opts.ruff_root))
                return {}

            with mock.patch.object(gate.v2, "tree_measures", tree_measures):
                for commit in (base, head):
                    gate.measure_side(repo.dir, commit, {}, 0)
        self.assertEqual(2, len(got))
        for tree, ruff_root in got:
            self.assertEqual(repo.dir, ruff_root)
            self.assertNotEqual(tree, ruff_root)


class Checkout(unittest.TestCase):
    def test_the_temporary_worktree_is_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            repo.write("a.txt", "a")
            sha = repo.commit("a")
            with gate.checkout(repo.dir, sha) as tree:
                self.assertEqual("a", (tree / "a.txt").read_text(encoding="utf-8"))
            self.assertFalse(tree.exists())
            self.assertEqual(1, len(repo.git("worktree", "list").splitlines()))


if __name__ == "__main__":
    unittest.main()
