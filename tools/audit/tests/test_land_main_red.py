from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit/tests")
import land_case  # noqa: E402
from land_case import HEAD, MAIN, MERGE, SLUG, FakeGitHub, land, lander  # noqa: E402

hartlib.root.use("tools/agent")
import land_main_red  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
REVIEWED = "Reviewed: /code-review high, 1 finding, 1 fixed after finding-verifier"


def red(body: str) -> FakeGitHub:
    gh = FakeGitHub(main_conclusion="failure")  # why: the fake's push run of check.yml on main has id 1
    gh.pr["body"] = f"{REVIEWED}\n{body}"
    return gh


class RedMain(unittest.TestCase):
    def assert_refused(self, gh: FakeGitHub, words: str) -> str:
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 1, out)
        self.assertIn("main is red: no merges. Main red: give no go", out)
        self.assertIn(words, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        return out

    def test_no_fixes_line_is_refused_naming_the_run_expected(self) -> None:
        self.assert_refused(red("Fixes the build"), f"says 'Fixes main red: 1' (the push run for {MAIN[:12]}")

    def test_a_line_naming_another_run_is_refused(self) -> None:
        out = self.assert_refused(red("Fixes main red: 2"), "names '2', not the red run: expected 'Fixes main red: 1'")
        self.assertIn("https://example.test/main/1", out)

    def test_a_url_of_another_repository_is_refused(self) -> None:
        self.assert_refused(red("Fixes main red: https://github.com/other/repo/actions/runs/1"), "not the red run")

    def test_one_wrong_line_among_two_is_refused(self) -> None:
        self.assert_refused(red("Fixes main red: 1\nFixes main red: 3"), "not the red run")

    def test_the_line_must_start_the_line(self) -> None:
        self.assert_refused(red("This PR Fixes main red: 1"), "says 'Fixes main red: 1'")

    def test_the_red_run_by_id_lands(self) -> None:
        gh = red("Fixes main red: 1")
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(gh.merge_call(), ["pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD])
        self.assertIn(f"main is red ({MAIN[:12]}, run 1)", out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        self.assertIn("fix-forward PR #12 landed on red main", out)

    def test_the_red_run_by_url_lands(self) -> None:
        gh = red(f"Fixes main red: https://github.com/{SLUG}/actions/runs/1")
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(gh.merge_call())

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
        self.assertIn("fix-forward PR #12 landed on red main", notes[0]["text"])

    def test_a_green_main_ignores_the_line(self) -> None:
        gh = FakeGitHub()
        gh.pr["body"] = f"{REVIEWED}\nFixes main red: 2"
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"main red check: main's push run for {MAIN[:12]} passed", out)
        self.assertNotIn("fix-forward", out)


class NamedRun(unittest.TestCase):
    def test_ids_and_urls(self) -> None:
        self.assertEqual(land_main_red.named_run("123", SLUG), 123)
        self.assertEqual(land_main_red.named_run("`123`", SLUG), 123)
        self.assertEqual(land_main_red.named_run(f"https://github.com/{SLUG}/actions/runs/123/job/9", SLUG), 123)
        self.assertIsNone(land_main_red.named_run("https://github.com/x/y/actions/runs/123", SLUG))
        self.assertIsNone(land_main_red.named_run("#123", SLUG))
        self.assertIsNone(land_main_red.named_run("", SLUG))


if __name__ == "__main__":
    unittest.main()
