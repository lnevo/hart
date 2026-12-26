from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

root.use("factory/ci")
import green_tree

WORKFLOW = root.REPO_ROOT / ".github/workflows/check.yml"
REPO = "o/r"
TREE = "a" * 40
OTHER = "a" * 39 + "b"
BASE = "c" * 40
RUN_ID = 42
PR_HEAD = "f" * 40
PR_NUMBER = 77


def record(kind: str = "full", **over: object) -> dict:
    skip = "deploy layout" if kind == "gated" else ""
    facts = green_tree.Facts(
        "full" if kind == "gated" else kind,
        skip,
        TREE,
        BASE,
        "d" * 40,
        str(RUN_ID),
        "pull_request",
        "1",
        str(PR_NUMBER),
    )
    return {**green_tree.make_record(facts), **over}


def run(**over: object) -> dict:
    base = {
        "id": RUN_ID,
        "run_attempt": 1,
        "event": "pull_request",
        "head_branch": "agent/claude/x",
        "head_sha": PR_HEAD,
        "path": ".github/workflows/check.yml",
        "status": "completed",
        "conclusion": "success",
        "head_repository": {"full_name": REPO},
        "repository": {"full_name": REPO},
    }
    return {**base, **over}


def artifact(tree: str = TREE, **over: object) -> dict:
    return {"id": 7, "name": green_tree.artifact_name(tree), "expired": False, "workflow_run": {"id": RUN_ID}, **over}


def push(tree: str = TREE, parent: str = BASE, pr_run: int | None = RUN_ID) -> green_tree.Push:
    return green_tree.Push(REPO, tree, parent, pr_run, PR_HEAD, PR_NUMBER)


class RecordKind(unittest.TestCase):
    def test_a_full_run_the_path_gate_cut_is_gated(self) -> None:
        self.assertEqual("full", green_tree.record_kind("full", ""))
        self.assertEqual("gated", green_tree.record_kind("full", "deploy layout"))
        self.assertEqual("docs", green_tree.record_kind("docs", ""))
        self.assertEqual("light", green_tree.record_kind("light", ""))

    def test_the_passed_path_and_a_bad_tree_record_nothing(self) -> None:
        with self.assertRaises(ValueError):
            green_tree.record_kind("passed", "")
        with self.assertRaises(ValueError):
            green_tree.make_record(green_tree.Facts("full", "", "HEAD", BASE, "d", "1", "push", "1", "0"))


class Judge(unittest.TestCase):
    def test_same_tree_on_the_same_base_runs_nothing(self) -> None:
        for kind in ("full", "docs", "light"):
            with self.subTest(kind=kind):
                self.assertIsNone(green_tree.judge(record(kind), run(), artifact(), push()))

    def test_a_tree_one_byte_off_is_not_a_hit(self) -> None:
        self.assertIsNotNone(green_tree.judge(record(), run(), artifact(), push(tree=OTHER)))
        self.assertIsNotNone(green_tree.judge(record(), run(), artifact(OTHER), push(tree=OTHER)))

    def test_another_parent_tree_is_not_a_hit_on_any_path(self) -> None:
        for kind in ("full", "docs", "light", "gated"):
            with self.subTest(kind=kind):
                why = green_tree.judge(record(kind), run(), artifact(), push(parent="e" * 40))
                self.assertIn("parent tree", why or "")

    def test_a_gated_record_never_counts(self) -> None:
        self.assertFalse(hasattr(green_tree, "TRUST_GATED"))
        self.assertIn("never count", green_tree.judge(record("gated"), run(), artifact(), push()) or "")
        main = run(event="push", head_branch="main")
        self.assertIn(
            "never count", green_tree.judge(record("gated", pr_number=0), main, artifact(), push(pr_run=None)) or ""
        )

    def test_a_run_that_did_not_pass_here_never_counts(self) -> None:
        bad = {
            "failed": run(conclusion="failure"),
            "cancelled": run(conclusion="cancelled"),
            "in progress": run(status="in_progress", conclusion=None),
            "fork": run(head_repository={"full_name": "fork/r"}),
            "other workflow": run(path=".github/workflows/nightly.yml"),
            "other repo": run(repository={"full_name": "x/y"}),
        }
        for name, r in bad.items():
            with self.subTest(name):
                self.assertIsNotNone(green_tree.judge(record(), r, artifact(), push()))

    def test_an_unmerged_branchs_run_is_never_trusted(self) -> None:
        other = run(id=RUN_ID + 5, head_sha="1" * 40)
        rec = record(run_id=RUN_ID + 5)
        self.assertIn("neither", green_tree.judge(rec, other, artifact(), push()) or "")
        self.assertIn("neither", green_tree.judge(record(), run(), artifact(), push(pr_run=None)) or "")

    def test_the_merged_run_must_have_run_the_merged_head(self) -> None:
        why = green_tree.judge(record(), run(head_sha="1" * 40), artifact(), push())
        self.assertIn("not the merged pull request's head", why or "")

    def test_a_record_from_another_run_id_is_refused(self) -> None:
        self.assertIsNotNone(green_tree.judge(record(run_id=RUN_ID + 1), run(), artifact(), push()))

    def test_a_record_from_another_attempt_is_refused(self) -> None:
        self.assertIsNone(green_tree.judge(record(), run(run_attempt=1), artifact(), push()))
        why = green_tree.judge(record(), run(run_attempt=2), artifact(), push())
        self.assertIn("attempt", why or "")

    def test_a_record_for_another_pull_request_is_refused(self) -> None:
        self.assertIsNone(green_tree.judge(record(pr_number=PR_NUMBER), run(), artifact(), push()))
        why = green_tree.judge(record(pr_number=PR_NUMBER + 1), run(), artifact(), push())
        self.assertIn("pull request", why or "")

    def test_a_record_without_the_attempt_or_the_pull_request_is_refused(self) -> None:
        for field in ("run_attempt", "pr_number"):
            with self.subTest(field=field):
                old = {k: v for k, v in record().items() if k != field}
                self.assertIsNotNone(green_tree.judge(old, run(), artifact(), push()))

    def test_a_push_run_record_names_no_pull_request(self) -> None:
        main = run(event="push", head_branch="main")
        self.assertIsNone(green_tree.judge(record(pr_number=0), main, artifact(), push(pr_run=None)))
        self.assertIsNotNone(green_tree.judge(record(pr_number=PR_NUMBER), main, artifact(), push(pr_run=None)))

    def test_a_push_run_on_main_is_trusted_and_on_another_branch_is_not(self) -> None:
        main = run(event="push", head_branch="main", head_sha="2" * 40)
        self.assertIsNone(green_tree.judge(record(pr_number=0), main, artifact(), push(pr_run=None)))
        other = run(event="push", head_branch="dev", head_sha="2" * 40)
        self.assertIsNotNone(green_tree.judge(record(pr_number=0), other, artifact(), push(pr_run=None)))

    def test_a_bad_record_never_counts(self) -> None:
        bad = {
            "not json object": ["x"],
            "no record": None,
            "old schema": record(schema=0),
            "tree differs from its name": record(tree=OTHER),
            "another run's record": record(run_id=RUN_ID + 1),
            "unknown kind": {**record(), "kind": "passed"},
        }
        for name, rec in bad.items():
            with self.subTest(name):
                self.assertIsNotNone(green_tree.judge(rec, run(), artifact(), push()))
        self.assertIsNotNone(green_tree.judge(record(), run(), artifact(expired=True), push()))


class Lookup(unittest.TestCase):
    def lookup(self, listing: object, runs: dict, files: dict, extra: tuple[str, ...] = ()) -> tuple[int, str, str]:
        def gh_json(path: str) -> dict:
            if isinstance(listing, Exception):
                raise listing
            if "/artifacts?" in path:
                return {"artifacts": listing}
            return runs[int(path.rsplit("/", 1)[1])]

        def download(_repo: str, run_id: int, _name: str) -> object:
            got = files[run_id]
            if isinstance(got, Exception):
                raise got
            return got

        out, err = io.StringIO(), io.StringIO()
        argv = ["lookup", "--repo", REPO, "--tree", TREE, "--parent-tree", BASE, "--pr-run", str(RUN_ID)]
        argv += ["--pr-head", PR_HEAD, "--pr-number", str(PR_NUMBER), *extra]
        with (
            mock.patch.object(green_tree, "gh_json", gh_json),
            mock.patch.object(green_tree, "download", download),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = green_tree.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_recorded_tree_prints_passed(self) -> None:
        code, out, _ = self.lookup([artifact()], {RUN_ID: run()}, {RUN_ID: record()})
        self.assertEqual(0, code)
        self.assertTrue(out.startswith("passed: run 42 "), out)

    def test_an_api_error_or_no_record_prints_nothing_and_exits_0(self) -> None:
        for listing in (green_tree.LookupFailed("HTTP 502"), []):
            with self.subTest(listing=listing):
                code, out, err = self.lookup(listing, {}, {})
                self.assertEqual((0, ""), (code, out))
                self.assertTrue(err)

    def test_a_bad_newer_record_falls_back_to_a_good_older_one(self) -> None:
        newer = artifact(id=9, workflow_run={"id": 43})
        runs = {43: run(id=43, event="push", head_branch="main"), RUN_ID: run()}
        files = {43: green_tree.LookupFailed("no such artifact"), RUN_ID: record()}
        _, out, err = self.lookup([artifact(), newer], runs, files)
        self.assertTrue(out.startswith("passed: run 42 "), (out, err))
        self.assertIn("artifact 9", err)

    def test_a_failed_runs_record_is_not_downloaded(self) -> None:
        _, out, err = self.lookup([artifact()], {RUN_ID: run(conclusion="failure")}, {})
        self.assertEqual("", out)
        self.assertIn("failure", err)

    def test_a_gated_record_prints_nothing_and_the_old_flag_is_gone(self) -> None:
        listing, runs, files = [artifact()], {RUN_ID: run()}, {RUN_ID: record("gated")}
        code, out, err = self.lookup(listing, runs, files)
        self.assertEqual((0, ""), (code, out))
        self.assertIn("gated records never count", err)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.lookup(listing, runs, files, ("--trust-gated",))


class Record(unittest.TestCase):
    def test_record_writes_the_json_and_the_artifact_name(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            out, gh_out = Path(d) / "g.json", Path(d) / "gh"
            argv = [
                "record",
                "--kind",
                "full",
                "--skip",
                "layout deploy",
                "--run-id",
                "42",
                "--event",
                "push",
                "--run-attempt",
                "2",
            ]
            argv += ["--out", str(out), "--tree", TREE, "--base-tree", BASE, "--head-sha", "d" * 40]
            argv += ["--github-output", str(gh_out), "--pr-number", "77"]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, green_tree.main(argv))
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(("gated", ["deploy", "layout"], 42), (rec["kind"], rec["skipped"], rec["run_id"]))
            self.assertEqual((2, 77), (rec["run_attempt"], rec["pr_number"]))
            self.assertEqual(f"name=green-tree-v1-{TREE}\n", gh_out.read_text(encoding="utf-8"))
            self.assertIn("never count", green_tree.judge(rec, run(run_attempt=2), artifact(), push()) or "")

    def test_record_reads_the_trees_from_git(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            git = ["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(["git", "init", "-q", d], check=True)
            for n in ("1", "2"):
                (Path(d) / "f").write_text(n, encoding="utf-8")
                subprocess.run([*git, "add", "f"], check=True)
                subprocess.run([*git, "commit", "-qm", n], check=True)
            trees = [
                subprocess.check_output([*git[:3], "rev-parse", r], text=True).strip()
                for r in ("HEAD^{tree}", "HEAD^1^{tree}")
            ]
            with mock.patch.object(
                green_tree, "git", lambda *a: subprocess.check_output([*git[:3], *a], text=True).strip()
            ):
                out = Path(d) / "g.json"
                with contextlib.redirect_stdout(io.StringIO()):
                    green_tree.main(
                        [
                            "record",
                            "--kind",
                            "docs",
                            "--run-id",
                            "1",
                            "--run-attempt",
                            "1",
                            "--event",
                            "push",
                            "--out",
                            str(out),
                        ]
                    )
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(trees, [rec["tree"], rec["base_tree"]])


def job(name: str) -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    m = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", text, re.M | re.S)
    assert m is not None, name
    return m.group(1)


class Workflow(unittest.TestCase):
    def test_only_the_check_job_records_and_only_after_its_verdict(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(1, text.count("python3 factory/ci/green_tree.py record"))
        self.assertEqual(1, text.count("path: ${{ runner.temp }}/green-tree.json"))
        check = job("check")
        verdict = check.index("- name: The guards and every shard passed")
        step = check.index("- name: Record this tree as passed")
        self.assertLess(verdict, step)
        cond = re.search(r"Record this tree as passed\n.*?\n        if: (.*)\n", check).group(1)
        self.assertTrue(cond.startswith("success() && env.KIND != 'passed' && "), cond)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", cond)
        # why: a gated run records nothing (D1222-f722); the upload step follows the record step's outcome
        self.assertIn("(env.KIND != 'full' || needs.plan.outputs.gate_skip == '')", cond)
        self.assertIn("name: ${{ steps.green.outputs.name }}", check)

    def test_the_record_and_the_lookup_get_the_attempt_and_the_pull_request_number(self) -> None:
        self.assertIn('--run-attempt "$GITHUB_RUN_ATTEMPT" --pr-number "${PR_NUMBER:-0}"', job("check"))
        self.assertIn("PR_NUMBER: ${{ github.event.pull_request.number }}", job("check"))
        self.assertIn('echo "number=$number" >> "$GITHUB_OUTPUT"', job("plan"))
        self.assertIn('--pr-number "${PR_NUMBER:-}"', job("plan"))

    def test_only_a_passed_line_takes_the_passed_path_and_only_on_a_push(self) -> None:
        plan = job("plan")
        self.assertIn('if [ "$GITHUB_EVENT_NAME" = push ]; then', plan)
        self.assertIn("green_tree.py lookup", plan)
        self.assertIn('passed:*) line="$hit" ;;', plan)

    def test_the_passed_path_runs_no_check_job(self) -> None:
        self.assertIn("if: needs.plan.outputs.kind != 'passed'", job("guards"))
        self.assertIn("needs.plan.outputs.kind == 'full' }}", job("shard"))
        self.assertIn("if: needs.plan.outputs.kind == 'docs'\n", job("docs-light"))

    def test_the_cache_jobs_skip_when_their_keys_exist(self) -> None:
        self.assertIn("needs.plan.outputs.schematic_hit != 'true'", job("schematic-warm"))
        self.assertIn("needs.plan.outputs.pyenv_hit != 'true'", job("pyenv-warm"))
        self.assertIn("lookup-only: true", job("plan"))


if __name__ == "__main__":
    unittest.main()
