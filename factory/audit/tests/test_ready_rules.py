"""make ready's refusals, branch names, staging, body files, merges, overlaps and Makefile values, in process."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory/agent")
import ready_overlap  # noqa: E402
from ready_case import BRANCH, ROOT, R, ReadyCase, ToolsCase, sh  # noqa: E402


class BeforeAnyCommit(ReadyCase):
    def test_a_refused_text_or_missing_attribution_commits_and_pushes_nothing(self) -> None:
        self.change()
        before = self.head()
        with mock.patch.object(R, "private_name_check", lambda _repo: lambda text: "NAME" in text):
            for want, req in (
                ("BODY", {"msg": "fix: a"}),
                (r'TITLE="..." \(or MSG\) is needed', {"msg": "", "body": "Brief: a line."}),
                ("private name", {"msg": "fix: NAME", "body": "b"}),
                ("private name", {"msg": "fix: a", "title": "NAME", "body": "b"}),
                ("private name", {"msg": "fix: a", "body": "about NAME"}),
            ):
                with self.subTest(req=req), self.assertRaisesRegex(R.ReadyError, want):
                    R.ready(self.wt, R.Request(("a.txt",), **req), self.tools())
        self.attribution.unlink()
        with self.assertRaisesRegex(R.ReadyError, "no attribution lines"):
            self.ship()
        self.assertEqual((before, ""), (self.head(), self.on_origin()))
        self.assertEqual([], self.gh.bodies)


class Place(ReadyCase):
    def test_only_the_top_of_an_agent_worktree_ships(self) -> None:
        (self.wt / "sub").mkdir()
        other = self.tmp / "elsewhere"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/other", str(other), cwd=self.main)
        for folder, want in (
            (self.main, "main checkout"),
            (self.wt / "sub", "subfolder"),
            (other, "not an agent worktree"),
        ):
            with self.subTest(want=want), self.assertRaisesRegex(R.ReadyError, want):
                R.check_place(folder)
        sh("git", "checkout", "-q", "-b", "feature/x", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, "not agent/claude"):
            R.check_place(self.wt)

    def test_main_is_never_pushed(self) -> None:
        self.commit()
        with self.assertRaisesRegex(R.ReadyError, "main"):
            R.push(self.wt, "main")
        self.assertEqual(self.head("origin/main"), self.on_origin("main"))

    def test_an_isolation_branch_takes_the_branch_topic_or_folder_name(self) -> None:
        for old, asked, want in (
            ("worktree-agent-abc123", {}, BRANCH),
            ("worktree-wf_cf3e19c3-266-2", {"topic": "from-topic"}, "agent/claude/from-topic"),
            ("worktree-agent-def456", {"rename_to": "agent/claude/renamed"}, "agent/claude/renamed"),
        ):
            with self.subTest(old=old):
                sh("git", "branch", "-m", old, cwd=self.wt)
                self.assertEqual(want, R.check_place(self.wt, **asked))
                self.assertEqual(want, sh("git", "branch", "--show-current", cwd=self.wt))

    def test_no_other_branch_is_renamed_nor_one_onto_a_branch_that_exists(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "only an isolation worktree"):
            R.check_place(self.wt, "agent/claude/x")
        sh("git", "branch", "-m", "worktree-agent-abc123", cwd=self.wt)
        sh("git", "branch", "agent/claude/taken", "origin/main", cwd=self.main)
        for name, want in (("agent/claude/taken", "already exists"), ("feature/x", "not agent/claude")):
            with self.subTest(name=name), self.assertRaisesRegex(R.ReadyError, want):
                R.check_place(self.wt, name)


class Staging(ReadyCase):
    def stage(self, *files: str) -> None:
        R.stage_and_commit(self.wt, R.Request(files, "fix: a"), R.read_attribution(self.wt))

    def test_with_no_files_every_changed_file_but_the_notes_is_named(self) -> None:
        self.change()
        self.change("new/c.txt")
        (self.wt / "b.txt").unlink()
        self.change("pr-body.md")
        self.assertEqual(["a.txt", "b.txt", "new/c.txt"], R.changed_files(self.wt, (str(self.wt / "pr-body.md"), "")))

    def test_with_no_files_a_credential_like_name_stops_the_run(self) -> None:
        self.change()
        for name in (".env.local", "deploy.pem", "aws_credentials.txt", "conf/api_token.json"):
            with self.subTest(name=name):
                self.change(name)
                with self.assertRaisesRegex(R.ReadyError, "look like credentials: " + name.replace(".", r"\.")):
                    R.ready(self.wt, R.Request((), "fix: a", "", "Body."), self.tools())
                (self.wt / name).unlink()
        self.assertEqual(self.head("origin/main"), self.head())

    def test_a_private_outside_folder_or_unchanged_path_is_never_staged(self) -> None:
        for name in (".env.local", "tools/cats/src-repo/x.java", "dir/f.txt"):
            self.change(name)
        for path, why in (
            (".env.local", "private file"),
            ("tools/cats/src-repo/x.java", "private file"),
            ("dir", "directory"),
            ("b.txt", "no change"),
            ("../x", "outside"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(R.ReadyError, why):
                self.stage(path)
        self.assertEqual("", sh("git", "diff", "--cached", "--name-only", cwd=self.wt))

    def test_a_staged_file_not_named_stops_the_commit(self) -> None:
        self.change("b.txt")
        sh("git", "add", "b.txt", cwd=self.wt)
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "already staged but not in FILES: b.txt"):
            self.stage("a.txt")

    def test_a_move_a_deletion_and_an_odd_name_are_committed_as_named(self) -> None:
        odd = "Screenshot 12.52.19\u202fAM.txt"
        self.change(odd)
        sh("git", "mv", "b.txt", "c.txt", cwd=self.wt)  # why: the old name is gone from the worktree and the index
        (self.wt / "a.txt").unlink()
        self.stage("b.txt", "c.txt", "a.txt", odd)
        changed = R.git_paths(self.wt, "diff", "--no-renames", "--name-only", "HEAD~1", "HEAD")
        self.assertEqual({"a.txt", "b.txt", "c.txt", odd}, set(changed))
        self.assertEqual("", sh("git", "status", "--porcelain", cwd=self.wt))


class BodyFile(ReadyCase):
    def test_a_private_or_missing_file_is_never_a_body(self) -> None:
        self.change("body.md", "What changed.\n")
        self.assertEqual("What changed.\n", R.read_body_file(self.wt, "body.md"))
        self.change(".env.local", "SECRET=1\n")
        for path, why in (
            (self.wt / ".env.local", "never a private"),
            (Path.home() / ".ssh/id_rsa", "never a private"),
            (self.wt / "missing.md", "cannot read"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(R.ReadyError, why):
                R.read_body_file(self.wt, str(path))

    def test_of_the_main_checkout_only_its_progress_notes_may_be_a_body_file(self) -> None:
        # why: review of PR 3072: main/.claude also holds other worktrees, and main holds private/; neither is published
        note = self.main / ".claude/progress/body.md"
        other, private = self.main / ".claude/worktrees/other/docs/ap/notes.md", self.main / "private/notes.md"
        for path in (note, other, private):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("From the main checkout.\n")
        self.assertEqual("From the main checkout.\n", R.read_body_file(self.wt, ".claude/progress/body.md"))
        text = sys.modules[R.read_body_file.__module__]
        with (
            mock.patch.object(tempfile, "gettempdir", return_value="/nonexistent"),
            mock.patch.object(text, "TEMP_DIRS", ()),
        ):
            for path in (other, private):
                with self.subTest(path=path), self.assertRaisesRegex(R.ReadyError, "outside"):
                    R.read_body_file(self.wt, str(path))

    def test_only_an_untracked_body_file_in_the_worktree_is_removed(self) -> None:
        self.change("body.md")
        outside = self.tmp / "body.md"
        outside.write_text("Body.")
        for path, tracked, stays in ((outside, False, True), (self.wt / "body.md", True, True),
                                     (self.wt / "body.md", False, False)):  # fmt: skip
            with self.subTest(path=path, tracked=tracked):
                R.drop_body_file(self.wt, str(path), lambda _file, tracked=tracked: tracked)
                self.assertEqual(stays, path.exists())


class Overlap(ReadyCase):
    def test_a_path_another_pr_or_worktree_changes_is_named(self) -> None:
        other = self.main / ".claude/worktrees/other"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/other", str(other), "origin/main", cwd=self.main)
        (other / "a.txt").write_text("theirs\n")
        self.gh.prs = [
            {"number": 12, "headRefName": "agent/claude/far", "files": [{"path": "a.txt"}, {"path": "b.txt"}]},
            {"number": 7, "headRefName": BRANCH, "files": [{"path": "a.txt"}]},
        ]

        def gh(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
            return self.gh(self.wt, args)

        (found,), notes = R.overlap_lines(self.wt, {"a.txt"}, BRANCH, gh, self.main)
        self.assertIn("a.txt also changed in PR #12 (agent/claude/far), worktree agent/claude/other", found)
        self.assertEqual([], notes)
        self.gh.prs = None
        (found,), notes = R.overlap_lines(self.wt, {"a.txt"}, BRANCH, gh, self.main)
        self.assertNotIn("PR #12", found)
        self.assertEqual(1, len(notes), "GitHub away is one line, never a stop")
        self.assertEqual("", ready_overlap.body_section([]))


class Merges(ReadyCase):
    def test_main_changing_a_touched_file_is_merged_in(self) -> None:
        self.main_commit("a.txt", "".join(f"{i}\n" for i in ["one", *range(2, 9)]))
        self.commit("a.txt", "".join(f"{i}\n" for i in [*range(1, 8), "eight"]))
        self.assertTrue(R.merge_main_if_needed(self.wt, lambda _text: None))
        self.assertEqual(self.head("origin/main"), self.head("HEAD^2"))
        self.assertEqual("one 2 3 4 5 6 7 eight", " ".join((self.wt / "a.txt").read_text().split()))

    def test_main_changing_only_another_file_is_not_merged(self) -> None:
        self.main_commit("b.txt", "b2\n")
        mine = self.commit()
        self.assertFalse(R.merge_main_if_needed(self.wt, lambda _text: None))
        self.assertEqual(mine, self.head(), "D1214-636a: no shared file, no merge")

    def test_a_conflict_aborts_the_merge_stops_and_leaves_a_friction_event(self) -> None:
        self.main_commit("a.txt", "theirs\n")
        mine = self.commit("a.txt", "mine\n")
        with self.assertRaisesRegex(R.ReadyError, "conflicts in: a.txt"):
            R.merge_main_if_needed(self.wt, lambda _text: None)
        self.assertEqual((mine, ""), (self.head(), sh("git", "status", "--porcelain", cwd=self.wt)))
        logs = (self.tmp / "events" / "friction").glob("*.jsonl")
        (event,) = [json.loads(line) for log in logs for line in log.read_text().splitlines()]
        self.assertEqual(("conflict", "ready", "origin/main"), (event["sub"], event["tool"], event["ref"]))


class Steps(ToolsCase):
    def test_a_step_gets_no_make_variables_and_shows_its_output_only_when_asked(self) -> None:
        # why: BG=1's MAKEFLAGS would reach the make calls of the tests a step runs
        code = "import os; print([k for k in ('MAKEFLAGS', 'BG', 'FORCE_PUSH_RED') if k in os.environ])"
        said: list[str] = []
        with mock.patch.dict(os.environ, {"MAKEFLAGS": " -- BG=1", "BG": "1", "FORCE_PUSH_RED": "1"}):
            for show in (True, False):
                step = R.Step("env", (sys.executable, "-c", code), show_output=show)
                R.run_steps(self.wt, [step], set(), said.append, lambda _text: None)
        self.assertEqual(["[]"], said)


MULTI_LINE_MSG = "fix(x): a 'b' \\n kept, \\\\ two\nsecond line $(shell echo X) $$HOME\n\nafter a blank line"


@unittest.skipIf(shutil.which("make") is None, "no make")
class MakefileValues(ToolsCase):
    def request(self, **values: str) -> Any:
        dry = subprocess.run(
            ["make", "-s", "-n", "-C", str(ROOT), "ready", "PY=python3", *(f"{k}={v}" for k, v in values.items())],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        script = "python3 factory/agent/ready.py"
        # why: the recipe from ready.py on, with printf in place of ready.py: one NUL-ended line per argument
        line = dry[dry.index(script) :].replace(script, "printf '%s\\0'", 1)
        out = subprocess.run(["/bin/sh", "-c", line], capture_output=True, text=True, check=True).stdout
        with (
            mock.patch.object(R, "ready", side_effect=R.ReadyError("stop here")) as ready,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(1, R.main(out.split("\0")[:-1]))
        return ready.call_args.args[1]

    def test_make_passes_every_value_through_newlines_included(self) -> None:
        text = {"MSG": MULTI_LINE_MSG, "BODY": "body\n\n- two `id` $(id)", "TITLE": "t 'q'", "TOPIC": "my-topic"}
        got = self.request(**text, FILES="a.py b.md", ETA="+35m", REPLACE_BODY="1", NEW_PR="1", REMOTE="1", PR="7")
        self.assertEqual(tuple(text.values()), (got.msg, got.body, got.title, got.topic))
        self.assertEqual((("a.py", "b.md"), "+35m", 7), (got.files, got.eta, got.pr))
        self.assertEqual((True, True, True), (got.replace_body, got.new_pr, got.remote))
        bare = self.request(BODY="b")
        self.assertEqual((False, False, False, 0), (bare.replace_body, bare.new_pr, bare.remote, bare.pr))


if __name__ == "__main__":
    unittest.main()
