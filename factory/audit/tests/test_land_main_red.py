from __future__ import annotations

import contextlib
import io
import json
import multiprocessing
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import HEAD, MAIN, MERGE, SLUG, FakeGitHub, land, lander  # noqa: E402

hartlib.root.use("factory/agent")
import land_main_red  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
REVIEWED = "Reviewed: /code-review high, 1 finding, 1 fixed after finding-verifier"


def record_together(start: Any, run: int, number: int, path: Path) -> None:
    start.wait(30)
    land_main_red.record(run, number, path)


def red(body: str) -> FakeGitHub:
    gh = FakeGitHub(main_conclusion="failure")  # why: the fake's push run of check.yml on main has id 1
    gh.pr["body"] = f"{REVIEWED}\n{body}"
    return gh


class LogFolder(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.uses = Path(tmp.name) / land_main_red.USES
        env = mock.patch.dict(os.environ, {"HART_LAND_LOGS": tmp.name})
        env.start()
        self.addCleanup(env.stop)


class RedMain(LogFolder):
    def assert_refused(self, gh: FakeGitHub, words: str) -> str:
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 1, out)
        self.assertIn("main is red: only a fix-forward PR lands, and ", out)
        self.assertIn("Main red: give no go", out)
        self.assertIn(words, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        return out

    def test_no_fixes_line_is_refused_naming_the_run_expected(self) -> None:
        self.assert_refused(
            red("Fixes the build"),
            "says 'Fixes main red: 1' in its description, the bare run id or the run's URL (the push run for "
            f"{MAIN[:12]}",
        )

    def test_a_line_naming_another_run_is_refused(self) -> None:
        out = self.assert_refused(red("Fixes main red: 2"), "names '2', not the red run; expected 'Fixes main red: 1'")
        self.assertIn("https://example.test/main/1", out)

    def test_a_url_of_another_repository_is_refused(self) -> None:
        self.assert_refused(red("Fixes main red: https://github.com/other/repo/actions/runs/1"), "not the red run")

    def test_one_wrong_line_among_two_is_refused(self) -> None:
        self.assert_refused(red("Fixes main red: 1\nFixes main red: 3"), "not the red run")

    def test_the_line_must_start_the_line(self) -> None:
        self.assert_refused(red("This PR Fixes main red: 1"), "has no 'Fixes main red:' line")

    def test_the_red_run_by_id_lands_and_is_used_up(self) -> None:
        gh = red("Fixes main red: 1")
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(gh.merge_call(), ["pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD])
        self.assertIn(f"main is red ({MAIN[:12]}, run 1); PR #12 fixes it forward", out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        self.assertIn("fix-forward PR #12 armed while main was red (run 1)", out)
        self.assertEqual(json.loads(self.uses.read_text(encoding="utf-8")), {"1": 12})

    def test_the_red_run_by_url_lands(self) -> None:
        gh = red(f"Fixes main red: https://github.com/{SLUG}/actions/runs/1?pr=12")
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(gh.merge_call())

    def test_a_run_used_by_another_pr_is_refused(self) -> None:
        land_main_red.record(1, 11, self.uses)
        self.assert_refused(red("Fixes main red: 1"), "run 1 was already used by #11; wait for main's next push run")

    def test_an_unrelated_pr_cannot_land_using_the_red_run_id(self) -> None:
        land_main_red.record(1, 11, self.uses)  # why: the fix (#11) already used run 1
        self.assert_refused(red("Unrelated work\nFixes main red: 1"), "run 1 was already used by #11")
        self.assert_refused(red("Unrelated work"), "has no 'Fixes main red:' line")

    def test_the_same_pr_may_try_its_run_again(self) -> None:
        land_main_red.record(1, 12, self.uses)
        code, out = land(red("Fixes main red: 1"), watch_main=False)
        self.assertEqual(code, 0, out)

    def test_a_new_red_run_can_be_used(self) -> None:
        land_main_red.record(5, 11, self.uses)
        code, out = land(red("Fixes main red: 1"), watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(self.uses.read_text(encoding="utf-8")), {"1": 12, "5": 11})

    def test_records_made_at_once_keep_every_entry(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        start = ctx.Barrier(12)  # why: all twelve read the record together, so a missing lock loses entries every run
        jobs = [ctx.Process(target=record_together, args=(start, r, 100 + r, self.uses)) for r in range(1, 13)]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(60)
        for job in jobs:
            if job.is_alive():
                job.terminate()
                job.join()
        self.assertEqual([job.exitcode for job in jobs], [0] * 12)
        self.assertEqual(json.loads(self.uses.read_text(encoding="utf-8")), {str(r): 100 + r for r in range(1, 13)})
        self.assertEqual(sorted(p.name for p in self.uses.parent.iterdir()), ["fix_forward.json", "fix_forward.lock"])

    def test_an_unreadable_record_is_refused(self) -> None:
        self.uses.write_text("not json", encoding="utf-8")
        self.assert_refused(red("Fixes main red: 1"), "the red run's earlier use is unknown")

    def test_the_landing_is_a_note_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gh = red("Lane x\nFixes main red: 1")
            with contextlib.redirect_stdout(io.StringIO()):
                code = lander(gh, events=True, events_folder=Path(tmp)).land(12, watch_main=False)
            notes = [
                json.loads(line)
                for f in Path(tmp).glob("*.jsonl")
                for line in f.read_text(encoding="utf-8").splitlines()
                if '"note"' in line
            ]
        self.assertEqual(code, 0)
        self.assertEqual([n["pr"] for n in notes], [12], notes)
        self.assertIn("fix-forward PR #12 armed while main was red (run 1)", notes[0]["text"])

    def test_a_green_main_ignores_the_line(self) -> None:
        gh = FakeGitHub()
        gh.pr["body"] = f"{REVIEWED}\nFixes main red: 2"
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"main red check: main's push run for {MAIN[:12]} passed", out)
        self.assertNotIn("fix-forward", out)
        self.assertFalse(self.uses.exists())


class NamedRun(unittest.TestCase):
    def test_ids_and_urls(self) -> None:
        url = f"https://github.com/{SLUG}/actions/runs/123"
        self.assertEqual(land_main_red.named_run("123", SLUG), 123)
        self.assertEqual(land_main_red.named_run("`123`", SLUG), 123)
        for tail in ("/job/9", "?pr=4", "#summary-1", "/"):
            self.assertEqual(land_main_red.named_run(url + tail, SLUG), 123, tail)
        self.assertIsNone(land_main_red.named_run(url + "x", SLUG))
        self.assertIsNone(land_main_red.named_run("https://github.com/x/y/actions/runs/123", SLUG))
        self.assertIsNone(land_main_red.named_run("#123", SLUG))
        self.assertIsNone(land_main_red.named_run("", SLUG))

    def test_gate_is_a_named_tuple(self) -> None:
        self.assertEqual(land_main_red.Gate._fields, ("slug", "line", "run"))


if __name__ == "__main__":
    unittest.main()
