"""rerail W2b-2: main accepts a narrowed pull request run's record only when all of it is proved."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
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
    base = {"id": 100, "head_sha": PARENT, "run_number": 5, "status": "completed", "conclusion": "success"}
    return {**base, "event": "push", "head_branch": "main", "path": green_tree.WORKFLOW, **over}


def shard(i: int = 1, n: int = 3, **over: object) -> dict:
    base = {"name": f"check shard {i}/{n}", "run_id": 100, "head_sha": PARENT}
    return {**base, "status": "completed", "conclusion": "success", **over}


FULL = [shard(1), shard(2), shard(3), {"name": "check"}]
QUICK = [{"name": "docs-light"}, {"name": "check shard ${{ matrix.shard }}/3", "conclusion": "skipped"}]


def whole(key: str, rows: list, total: int | None = None) -> dict:
    return {key: rows, "total_count": len(rows) if total is None else total}


def main_line(*jobs_of: list) -> dict[str, dict]:
    """GitHub's answers for main's commits, the push's parent first, each with the jobs of its one passed run."""
    out: dict[str, dict] = {}
    shas = [PARENT, *(f"{i:040x}" for i in range(1, len(jobs_of) + 1))]
    for i, rows in enumerate(jobs_of):
        sha, run_id = shas[i], 100 + i
        mine = [{**job, "run_id": run_id, "head_sha": sha} for job in rows]
        out[f"runs {sha}"] = whole("workflow_runs", [parent_run(id=run_id, head_sha=sha)])
        out[f"jobs {run_id}"] = whole("jobs", mine)
        out[f"commit {sha}"] = {"sha": sha, "parents": [{"sha": shas[i + 1]}, {"sha": "7" * 40}]}
    return out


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


class Chain(unittest.TestCase):
    def lookup(self, main: dict[str, dict]) -> tuple[dict | None, str]:
        def gh_json(path: str) -> dict:
            if "/artifacts?" in path:
                return {"artifacts": [g.artifact()]}
            if path.endswith(f"/runs/{g.RUN_ID}"):
                return g.run()
            if runs := re.search(r"/check\.yml/runs\?head_sha=(\w+)&event=push&branch=main&", path):
                return main[f"runs {runs[1]}"]
            if of_run := re.search(r"/runs/(\d+)/jobs\?filter=latest&", path):
                return main[f"jobs {of_run[1]}"]
            return main[f"commit {path.rpartition('/commits/')[2]}"]

        with (
            mock.patch.object(green_tree, "gh_json", gh_json),
            mock.patch.object(green_tree, "download", lambda *_: narrowed()),
        ):
            rec, why = green_tree.lookup(push())
        return rec, " ".join(why)

    def refused(self, why: str, main: dict[str, dict]) -> None:
        rec, got = self.lookup(main)
        self.assertIsNone(rec)
        self.assertIn(why, got)

    def with_runs(self, *runs: dict, total: int | None = None) -> dict[str, dict]:
        return {**main_line(FULL), f"runs {PARENT}": whole("workflow_runs", list(runs), total)}

    def with_jobs(self, *rows: dict, total: int | None = None) -> dict[str, dict]:
        return {**main_line(QUICK, FULL), "jobs 100": whole("jobs", list(rows), total)}

    def test_green_runs_back_to_a_full_one_prove_it(self) -> None:
        self.assertIsNotNone(self.lookup(main_line(FULL))[0])
        self.assertIsNotNone(self.lookup(main_line(QUICK, QUICK, FULL))[0])

    def test_a_commit_before_a_quick_run_that_did_not_pass_refuses_it(self) -> None:
        sha = f"{1:040x}"
        for state, runs in {
            "completed/failure": [parent_run(id=101, head_sha=sha, conclusion="failure")],
            "in_progress/None": [parent_run(id=101, head_sha=sha, status="in_progress", conclusion=None)],
            "missing": [],
        }.items():
            with self.subTest(state):
                main = {**main_line(QUICK, FULL), f"runs {sha}": whole("workflow_runs", runs)}
                self.refused(f"{sha} is {state}", main)

    def test_the_walk_ends_after_twenty_commits(self) -> None:
        self.assertIsNotNone(self.lookup(main_line(*[QUICK] * 19, FULL))[0])
        self.refused("no full run on main in the 20 commits", main_line(*[QUICK] * 20, FULL))

    def test_a_parent_run_that_is_not_completed_refuses_it(self) -> None:
        self.refused("is in_progress/success", self.with_runs(parent_run(status="in_progress")))

    def test_the_newest_run_decides_wherever_it_is_listed(self) -> None:
        red, old = parent_run(conclusion="failure"), parent_run(run_number=4)
        self.refused("completed/failure", self.with_runs(old, red))
        self.assertIsNotNone(self.lookup(self.with_runs({**old, "conclusion": "failure"}, parent_run()))[0])

    def test_a_list_that_is_not_whole_refuses_it(self) -> None:
        self.refused("not the whole list of workflow_runs", self.with_runs(parent_run(), total=2))
        self.refused("not the whole list of jobs", self.with_jobs(*QUICK, total=3))
        main = main_line(FULL)
        del main["jobs 100"]["total_count"]
        self.refused("not the whole list of jobs", main)

    def test_a_run_of_another_kind_is_not_mains(self) -> None:
        for other in (
            {"head_sha": "8" * 40},
            {"event": "workflow_dispatch"},
            {"head_branch": "x"},
            {"path": ".github/workflows/x.yml"},
        ):
            with self.subTest(other):
                self.refused("is missing", self.with_runs(parent_run(**other)))

    def test_every_shard_must_have_passed_in_that_run(self) -> None:
        for other in (
            {"head_sha": "8" * 40},
            {"run_id": 99},
            {"status": "in_progress"},
            {"conclusion": "failure"},
        ):
            with self.subTest(other):
                self.refused("is no pass of", self.with_jobs(shard(1), shard(2, **other), shard(3)))
        self.refused("holds the shards", self.with_jobs(shard(1), shard(3)))

    def test_a_commit_that_names_no_first_parent_refuses_it(self) -> None:
        for commit in ({"sha": PARENT, "parents": []}, {"sha": "8" * 40, "parents": [{"sha": f"{1:040x}"}]}):
            with self.subTest(commit):
                self.refused("no first parent", {**main_line(QUICK, FULL), f"commit {PARENT}": commit})


class Selection(unittest.TestCase):
    def needed(self, *lines: str) -> frozenset[str]:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "select.out")
            out.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
            return green_tree.needed_names(out)

    def test_only_a_whole_one_shard_selection_names_checks(self) -> None:
        shards, only, names = "shards=1", "only=^(a|b)$", "names=a\tb"
        self.assertEqual({"a", "b"}, self.needed(shards, "matrix=[1]", only, names))
        for bad in (
            ("shards=3", only, names),
            (only, names),
            (shards, "only=", names),
            (shards, names),
            (shards, only),
            (shards, shards, only, names),
            (shards, only, only, names),
            (shards, only, names, names),
        ):
            with self.subTest(bad):
                self.assertEqual(frozenset(), self.needed(*bad))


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
  "diff -z --no-renames --name-only HEAD^1 HEAD") printf '%s\\0' www/css/ai.css ${ALSO:-} ;;
  *) exit 1 ;;
esac
"""
GH = """#!/bin/bash
case "$*" in
  "run download "*) cp "$RUNNER_TEMP/green-tree.json" "${@: -1}/" ;;
  *"/artifacts?"*) cat "$RUNNER_TEMP/artifacts" ;;
  *"/workflows/check.yml/runs?"*) cat "$RUNNER_TEMP/parent" ;;
  *"/jobs?"*) cat "$RUNNER_TEMP/jobs" ;;
  *) cat "$RUNNER_TEMP/run" ;;
esac
"""
# why: select_checks.py takes 0.3 s and the pushes ask it the same thing; the same arguments and paths get the first answer
PYTHON3 = f"""#!/bin/bash
[ "$1" = factory/ci/select_checks.py ] || exec "{sys.executable}" "$@"
cat > "$RUNNER_TEMP/paths"
kept="$RUNNER_TEMP/kept $({{ echo "$*"; cat "$RUNNER_TEMP/paths"; }} | cksum)"
if [ ! -f "$kept" ]; then
  "{sys.executable}" "$@" < "$RUNNER_TEMP/paths" || exit
  cp "${{@: -1}}" "$kept"
fi
cp "$kept" "${{@: -1}}"
"""


class WorkflowSteps(unittest.TestCase):
    """check.yml's own record step writes the record its own push lookup then reads; git and gh are stand-ins."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for name, text in {"git": GIT, "gh": GH, "python3": PYTHON3}.items():
            (self.tmp / name).write_text(text, encoding="utf-8")
            (self.tmp / name).chmod(0o755)
        for name, data in {
            "artifacts": {"artifacts": [g.artifact()]},
            "parent": whole("workflow_runs", [parent_run()]),
            "jobs": whole("jobs", FULL),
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

    def lookup(self, status: str, also: str = "") -> str:
        env = {"STATUS": status, "ALSO": also, "GITHUB_EVENT_NAME": "push"}
        (self.tmp / "needed.out").unlink(missing_ok=True)
        return self.sh("plan", "kind", **env, PR_RUN=str(g.RUN_ID), PR_HEAD=g.PR_HEAD)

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
        for path in (
            "factory/ci/shards.py",
            ".github/dependabot.yml",
            "factory/check.sh",
            "factory/pipeline/manifest.py",
            "factory/pipeline/checks.toml",
            "factory/audit/test_classes.py",
            "tools/hartlib/src/hartlib/root.py",
        ):
            with self.subTest(path):
                self.assertIn("this push changes the checks", self.lookup("M", path))
        self.write_record(names[1:])
        self.assertIn(f"this push needs: {names[0]}", self.lookup("M"))

    def test_a_run_that_was_not_narrowed_records_as_before(self) -> None:
        rec = self.write_record(["a"], narrow="false")
        self.assertEqual("full", rec["kind"])
        self.assertNotIn("ran", rec)


if __name__ == "__main__":
    unittest.main()
