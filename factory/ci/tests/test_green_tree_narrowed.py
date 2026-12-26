"""rerail W2b-2: main accepts a narrowed pull request run's record only when all of it is proved."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import test_green_tree as g
from test_check_yml_caches import jobs
from test_check_yml_plan import step
from test_green_tree import green_tree

ROOT = g.root.REPO_ROOT
RAN = ("public-text", "repo-guide", "unit-portal tiny")
PARENT = "9" * 40


def narrowed(**over: object) -> dict:
    facts = green_tree.Facts(
        "narrowed", "", g.TREE, g.BASE, "d" * 40, str(g.RUN_ID), "pull_request", "1", str(g.PR_NUMBER), RAN
    )
    return {**green_tree.make_record(facts), **over}


def push(needed: tuple[str, ...] = RAN, **over: object) -> green_tree.Push:
    return g.push()._replace(needed=frozenset(needed), parent_sha=PARENT, **over)


def parent_run(**over: object) -> dict:
    return {"head_sha": PARENT, "run_number": 5, "status": "completed", "conclusion": "success", **over}


class Judge(unittest.TestCase):
    def judge(self, rec: object, run: dict | None = None, to: green_tree.Push | None = None) -> str:
        to = to or push()
        return green_tree.judge(rec, run or g.run(), g.artifact(to.tree), to) or ""

    def test_a_proved_narrowed_run_is_accepted(self) -> None:
        self.assertEqual("", self.judge(narrowed()))
        self.assertEqual("", self.judge(narrowed(), to=push(RAN[:2])), "more ran than main needs")

    def test_each_unproved_fact_refuses_it(self) -> None:
        cases = {
            "names tree": self.judge(narrowed(), to=push(tree=g.OTHER)),
            "parent tree": self.judge(narrowed(), to=push(parent_tree="e" * 40)),
            "names pull request": self.judge(narrowed(pr_number=g.PR_NUMBER + 1)),
            "not the merged pull request's head": self.judge(narrowed(), g.run(head_sha="1" * 40)),
            "is of attempt 1, the run is on attempt 2": self.judge(narrowed(), g.run(run_attempt=2)),
            "completed/failure": self.judge(narrowed(), g.run(conclusion="failure")),
            "is neither the merged pull request's run": self.judge(narrowed(), to=push(pr_run=g.RUN_ID + 1)),
        }
        for why, got in cases.items():
            with self.subTest(why):
                self.assertIn(why, got)

    def test_a_record_without_a_whole_list_is_refused(self) -> None:
        no_list = {k: v for k, v in narrowed().items() if k != "ran"}
        for rec in (no_list, *(narrowed(ran=bad) for bad in (None, [], " ".join(RAN), [*RAN, 1], [*RAN, ""]))):
            with self.subTest(ran=rec.get("ran")):
                self.assertIn("no list", self.judge(rec))

    def test_a_list_that_lacks_one_needed_check_is_refused_by_name(self) -> None:
        self.assertIn("this push needs: repo-guide", self.judge(narrowed(ran=[RAN[0], RAN[2]])))

    def test_a_failed_selection_or_one_that_needs_everything_is_refused(self) -> None:
        self.assertIn("selection failed or needs every check", self.judge(narrowed(), to=push(())))

    def test_only_a_pull_request_run_can_be_narrowed(self) -> None:
        main = g.run(event="push", head_branch="main")
        self.assertIn("from a push run", self.judge(narrowed(pr_number=0), main))

    def test_a_full_record_needs_no_selection(self) -> None:
        self.assertEqual("", self.judge(g.record(), to=push(())))


class Parent(unittest.TestCase):
    def lookup(self, runs: object) -> tuple[dict | None, list[str]]:
        def gh_json(path: str) -> dict:
            if "/artifacts?" in path:
                return {"artifacts": [g.artifact()]}
            if "/workflows/check.yml/runs?" in path:
                self.assertIn(f"head_sha={PARENT}&event=push&branch=main", path)
                if isinstance(runs, Exception):
                    raise runs
                return {"workflow_runs": runs}
            return g.run()

        with (
            mock.patch.object(green_tree, "gh_json", gh_json),
            mock.patch.object(green_tree, "download", lambda *_: narrowed()),
        ):
            return green_tree.lookup(push())

    def test_the_parents_newest_push_run_must_have_passed(self) -> None:
        old = parent_run(run_number=4)
        self.assertIsNotNone(self.lookup([parent_run(), parent_run(run_number=4, conclusion="failure")])[0])
        bad = {
            "red": [parent_run(conclusion="failure"), old],
            "still running": [parent_run(status="in_progress", conclusion=None), old],
            "missing": [],
            "of another commit": [parent_run(head_sha="8" * 40)],
            "odd": [{"head_sha": PARENT}],
            "not read": green_tree.LookupFailed("HTTP 502"),
        }
        for name, runs in bad.items():
            with self.subTest(name):
                rec, why = self.lookup(runs)
                self.assertIsNone(rec)
                self.assertTrue(why)


class Record(unittest.TestCase):
    def test_only_a_narrowed_record_lists_what_ran(self) -> None:
        self.assertEqual(sorted(RAN), narrowed()["ran"])
        self.assertNotIn("ran", g.record())
        facts = green_tree.Facts("full", "", g.TREE, g.BASE, "d", "1", "push", "1", "0")
        for bad in (facts._replace(ran=RAN), facts._replace(path_kind="narrowed")):
            with self.subTest(kind=bad.path_kind), self.assertRaises(ValueError):
                green_tree.make_record(bad)

    def test_a_result_that_is_not_a_pass_records_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            results = Path(d, "r.tsv")
            for bad in ("a\tpassed\nb\tfailed\n", "a\n", "\tpassed\n", "a\tpassed\n\n"):
                with self.subTest(bad), self.assertRaises(ValueError):
                    results.write_text(bad, encoding="utf-8")
                    green_tree.passed_names(results)


GIT = """#!/bin/bash
case "$*" in
  "rev-parse HEAD^{tree}") echo "$TREE" ;;
  "rev-parse HEAD^1^{tree}") echo "$BASE" ;;
  "rev-parse HEAD^1") echo "$PARENT" ;;
  "rev-parse HEAD") echo "$TREE" ;;
  "diff -z --name-status HEAD^1 HEAD") [ -n "$STATUS" ] || exit 1; printf '%s\\0www/css/ai.css\\0' "$STATUS" ;;
  "diff -z --no-renames --name-only HEAD^1 HEAD") printf 'factory/check.sh\\0' ;;
  *) exit 1 ;;
esac
"""
GH = """#!/bin/bash
case "$*" in
  "run download "*) cp "$RUNNER_TEMP/green-tree.json" "${@: -1}/" ;;
  *"/artifacts?"*) cat "$RUNNER_TEMP/artifacts" ;;
  *"/workflows/check.yml/runs?"*) cat "$RUNNER_TEMP/parent" ;;
  *) cat "$RUNNER_TEMP/run" ;;
esac
"""


class WorkflowSteps(unittest.TestCase):
    """check.yml's own record step writes the record its own push lookup then reads; git and gh are stand-ins."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for name, text in {"git": GIT, "gh": GH, "python3": f'#!/bin/bash\nexec "{sys.executable}" "$@"\n'}.items():
            (self.tmp / name).write_text(text, encoding="utf-8")
            (self.tmp / name).chmod(0o755)
        for name, data in {
            "artifacts": {"artifacts": [g.artifact()]},
            "parent": {"workflow_runs": [parent_run()]},
            "run": g.run(),
        }.items():
            (self.tmp / name).write_text(json.dumps(data), encoding="utf-8")

    def sh(self, job: str, name: str, **env: str) -> str:
        script = textwrap.dedent(step(jobs()[job], name).split("        run: |\n", 1)[1])
        base = {"PATH": f"{self.tmp}:/usr/bin:/bin", "HOME": os.environ.get("HOME", ""), "RUNNER_TEMP": str(self.tmp)}
        base |= {"GITHUB_OUTPUT": str(self.tmp / "out"), "GITHUB_REPOSITORY": g.REPO, "PR_NUMBER": str(g.PR_NUMBER)}
        base |= {"TREE": g.TREE, "BASE": g.BASE, "PARENT": PARENT, "GITHUB_RUN_ID": str(g.RUN_ID)}
        cmd = ["bash", "-e", "-c", script]
        done = subprocess.run(cmd, cwd=ROOT, env=base | env, capture_output=True, text=True, check=False)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout + done.stderr

    def write_record(self, names: list[str], narrow: str = "true") -> dict:
        (self.tmp / "check-results.tsv").write_text("".join(f"{n}\tpassed\n" for n in names), encoding="utf-8")
        env = {"KIND": "full", "NARROWED": narrow, "GITHUB_EVENT_NAME": "pull_request", "GITHUB_RUN_ATTEMPT": "1"}
        self.sh("check", "green", **env)
        return json.loads((self.tmp / "green-tree.json").read_text(encoding="utf-8"))

    def lookup(self, status: str) -> str:
        return self.sh("plan", "kind", STATUS=status, GITHUB_EVENT_NAME="push", PR_RUN=str(g.RUN_ID), PR_HEAD=g.PR_HEAD)

    def selected(self) -> list[str]:
        import select_checks

        out = self.tmp / "select.out"
        with mock.patch("sys.stdin", io.StringIO("M\0www/css/ai.css\0")), contextlib.redirect_stdout(io.StringIO()):
            select_checks.main(["-z", "--name-status", "--ci", "--github-output", str(out)])
        return sorted(green_tree.needed_names(out))

    def test_the_push_takes_the_passed_path_only_on_a_whole_proof(self) -> None:
        names = self.selected()
        self.assertGreater(len(names), 10)
        self.assertEqual(("narrowed", names), (lambda r: (r["kind"], r["ran"]))(self.write_record(names)))
        self.assertIn("take the passed path", self.lookup("M"))
        self.assertIn("take the full path", self.lookup("A"), "an added file needs everything")
        self.assertIn("take the full path", self.lookup(""), "the diff failed")
        self.assertIn("take the full path", self.lookup("X"), "the selection errors")
        self.write_record(names[1:])
        self.assertIn(f"this push needs: {names[0]}", self.lookup("M"))

    def test_a_run_that_was_not_narrowed_records_as_before(self) -> None:
        rec = self.write_record(["a"], narrow="false")
        self.assertEqual("full", rec["kind"])
        self.assertNotIn("ran", rec)


if __name__ == "__main__":
    unittest.main()
