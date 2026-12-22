"""make ready's PR body, branch names, staging, merges, refusals and Makefile values (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import subprocess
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
from ready_case import ROOT, R, ReadyCase, sh  # noqa: E402


class PrText(ReadyCase):
    def test_a_missing_body_stops_before_any_commit_or_push(self) -> None:
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "BODY"):
            self.ship(body="")
        self.assertEqual([], self.remote_calls)
        self.assertEqual("", sh("git", "log", "--format=%H", "origin/main..HEAD", cwd=self.wt))

    def test_a_new_pr_with_no_title_or_msg_is_refused_before_any_commit(self) -> None:
        # why: review of PR 3072: the BODY's first line is a commit message only on a push to an open PR
        self.change()
        with self.assertRaisesRegex(R.ReadyError, r'TITLE="..." \(or MSG\) is needed'):
            self.ship(msg="", body="Brief: a line.")
        self.assertEqual("", sh("git", "log", "--format=%H", "origin/main..HEAD", cwd=self.wt))

    def test_a_missing_body_is_fine_when_the_pr_is_open(self) -> None:
        self.gh.made = True
        self.change()
        self.assertEqual(7, self.ship(body="").pr)

    def test_the_body_file_rule(self) -> None:
        inside = self.wt / "body.md"
        inside.write_text("What changed.\n")
        self.assertEqual("What changed.\n", R.read_body_file(self.wt, str(inside)))
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "body.txt").write_text("ok\n")
        self.assertEqual("ok\n", R.read_body_file(self.wt, str(tmp / "body.txt")))
        for path, why in (
            (self.wt / ".env.local", "never a private"),
            (self.wt / "key", "never a private"),
            (Path.home() / ".ssh/id_rsa", "never a private"),
            (self.wt / "missing.md", "cannot read"),
        ):
            with self.subTest(path=path):
                if path.parent == self.wt and path.name != "missing.md":
                    path.write_text("SECRET=1\n")
                with self.assertRaisesRegex(R.ReadyError, why):
                    R.read_body_file(self.wt, str(path))

    def test_a_relative_body_file_in_the_main_checkouts_claude_folder_is_read(self) -> None:
        # why: 12-22: a body file written to the main checkout's .claude/progress/ refused the start from the worktree
        note = self.main / ".claude/progress/body.md"
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("From the main checkout.\n")
        self.assertEqual("From the main checkout.\n", R.read_body_file(self.wt, ".claude/progress/body.md"))
        (self.wt / ".claude/progress").mkdir(parents=True, exist_ok=True)
        (self.wt / ".claude/progress/body.md").write_text("Worktree first.\n")
        self.assertEqual("Worktree first.\n", R.read_body_file(self.wt, ".claude/progress/body.md"))
        with self.assertRaisesRegex(R.ReadyError, "no such file at " + re.escape(f"{self.wt.resolve()}/gone.md or ")):
            R.read_body_file(self.wt, "gone.md")
        outside = Path.home() / "outside-note.md"
        with self.assertRaisesRegex(R.ReadyError, r"outside .* write the text afresh to /tmp/<name>.md"):
            R.read_body_file(self.wt, str(outside))

    def test_of_the_main_checkout_only_its_progress_notes_may_be_a_body_file(self) -> None:
        # why: review of PR 3072: main/.claude also holds other worktrees, and main holds private/; neither is published
        other = self.main / ".claude/worktrees/other/docs/ap/notes.md"
        private = self.main / "private/notes.md"
        for path in (other, private):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("SECRET\n")
        text = sys.modules[R.read_body_file.__module__]
        with (
            mock.patch.object(tempfile, "gettempdir", return_value="/nonexistent"),
            mock.patch.object(text, "TEMP_DIRS", ()),
        ):
            for path in (other, private):
                with self.subTest(path=path), self.assertRaisesRegex(R.ReadyError, "outside") as caught:
                    R.read_body_file(self.wt, str(path))
                self.assertNotIn("cp ", str(caught.exception))


class Branches(ReadyCase):
    def test_branch_renames_an_isolation_worktree_branch(self) -> None:
        sh("git", "branch", "-m", "worktree-agent-abc123", cwd=self.wt)
        self.change()
        shipped = R.ready(self.wt, R.Request(("a.txt",), "fix: a", "", "Body.", "agent/claude/renamed"), self.tools())
        self.assertEqual(7, shipped.pr)
        self.assertEqual("agent/claude/renamed", sh("git", "branch", "--show-current", cwd=self.wt))

    def test_no_branch_renames_to_the_worktree_folder_or_topic(self) -> None:
        sh("git", "branch", "-m", "worktree-agent-abc123", cwd=self.wt)
        self.change()
        self.ship()
        self.assertEqual("agent/claude/topic", sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertIn("agent/claude/topic", sh("git", "ls-remote", "--heads", "origin", cwd=self.wt))
        sh("git", "checkout", "-q", "-b", "worktree-agent-def456", cwd=self.wt)
        self.change("b.txt")
        self.gh.head = "agent/claude/from-topic"
        R.ready(self.wt, R.Request(("b.txt",), "fix: b", "", "Body.", topic="from-topic"), self.tools())
        self.assertEqual("agent/claude/from-topic", sh("git", "branch", "--show-current", cwd=self.wt))


class NoFiles(ReadyCase):
    def test_every_changed_file_is_staged_by_name_and_title_is_the_message(self) -> None:
        self.change()
        (self.wt / "new").mkdir()
        (self.wt / "new/c.txt").write_text("c\n")
        (self.wt / "b.txt").unlink()
        body = self.wt / "pr-body.md"
        body.write_text("Body.")
        req = R.Request((), "", "fix: every file", "Body.", notes=(str(body), ""))
        R.ready(self.wt, req, self.tools())
        shown = sh("git", "show", "--name-status", "--format=%s", "HEAD~1", cwd=self.wt).splitlines()
        self.assertEqual("fix: every file", shown[0])
        self.assertEqual({"M\ta.txt", "D\tb.txt", "A\tnew/c.txt"}, {line for line in shown[1:] if line})
        self.assertFalse(body.exists())

    def test_a_credential_like_name_stops_before_any_commit(self) -> None:
        self.change()
        for name in (".env.local", "deploy.pem", "aws_credentials.txt", "conf/api_token.json"):
            with self.subTest(name=name):
                path = self.wt / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x\n")
                head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
                with self.assertRaisesRegex(R.ReadyError, "look like credentials: " + name.replace(".", r"\.")):
                    R.ready(self.wt, R.Request((), "fix: a", "", "Body."), self.tools())
                self.assertEqual(head, sh("git", "rev-parse", "HEAD", cwd=self.wt))
                path.unlink()

    def test_attribution_trailers_in_msg_are_not_doubled(self) -> None:
        self.change()
        msg = "fix: a\n\nWhy.\n\nCo-Authored-By: Test <t@example.invalid>\nco-authored-by: Other <o@example.invalid>"
        self.ship(msg=msg)
        text = sh("git", "log", "-1", "--format=%B", "HEAD~1", cwd=self.wt)
        self.assertEqual("fix: a\n\nWhy.\n\nCo-Authored-By: Test <t@example.invalid>", text)

    def test_branch_never_renames_another_branch_or_onto_one_that_exists(self) -> None:
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "only an isolation worktree"):
            R.ready(self.wt, R.Request(("a.txt",), "m", "", "B.", "agent/claude/x"), self.tools())
        sh("git", "branch", "-m", "worktree-agent-abc123", cwd=self.wt)
        sh("git", "branch", "agent/claude/taken", "origin/main", cwd=self.main)
        with self.assertRaisesRegex(R.ReadyError, "already exists"):
            R.ready(self.wt, R.Request(("a.txt",), "m", "", "B.", "agent/claude/taken"), self.tools())
        with self.assertRaisesRegex(R.ReadyError, "not agent/claude"):
            R.ready(self.wt, R.Request(("a.txt",), "m", "", "B.", "feature/x"), self.tools())


class BodyFileKept(ReadyCase):
    def ship_with(self, body: Path, **over: Any) -> None:
        self.change()
        req = R.Request(("a.txt",), "fix: a", "", "Body.", notes=(str(body), ""))
        R.ready(self.wt, req, self.tools(**over))

    def test_a_tracked_body_file_stays(self) -> None:
        body = self.wt / "pr-body.md"
        body.write_text("Body.")
        sh("git", "add", "pr-body.md", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "body", cwd=self.wt)
        self.ship_with(body)
        self.assertTrue(body.exists())

    def test_a_body_file_outside_the_worktree_stays(self) -> None:
        body = self.tmp / "scratch-body.md"
        body.write_text("Body.")
        self.ship_with(body)
        self.assertTrue(body.exists())

    def test_a_body_file_stays_when_the_pr_step_fails(self) -> None:
        body = self.wt / "pr-body.md"
        body.write_text("Body.")

        def failing(repo: Path, args: Any) -> subprocess.CompletedProcess[str]:
            if list(args[:2]) == ["pr", "create"]:
                return subprocess.CompletedProcess(args, 1, "", "boom")
            return self.gh(repo, args)

        with self.assertRaisesRegex(R.ReadyError, "gh pr create failed"):
            self.ship_with(body, gh_run=failing)
        self.assertTrue(body.exists())


class Overlap(ReadyCase):
    def said(self) -> tuple[Any, list[str]]:
        out: list[str] = []
        self.change()
        req = R.Request(("a.txt",), "fix: a", "", "What changed.")
        return R.ready(self.wt, req, self.tools(say=out.append)), out

    def test_a_shared_path_is_printed_and_in_the_body(self) -> None:
        other = self.main / ".claude/worktrees/other"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/other", str(other), "origin/main", cwd=self.main)
        (other / "a.txt").write_text("theirs\n")
        self.gh.prs = [
            {"number": 12, "headRefName": "agent/claude/far", "files": [{"path": "a.txt"}]},
            {"number": 7, "headRefName": "agent/claude/topic", "files": [{"path": "a.txt"}]},
        ]
        _, out = self.said()
        want = (
            "Overlap: a.txt also changed in PR #12 (agent/claude/far), worktree agent/claude/other. Nothing to do "
            "now; the one that lands second runs make ready again, which merges main."
        )
        self.assertIn(want, out)
        self.assertIn("## Overlap\n\n- a.txt also changed in PR #12 (agent/claude/far), worktree", self.gh.bodies[0])
        self.assertNotIn("PR #7", self.gh.bodies[0])

    def test_no_shared_path_prints_and_adds_nothing(self) -> None:
        self.gh.prs = [{"number": 12, "headRefName": "agent/claude/far", "files": [{"path": "b.txt"}]}]
        _, out = self.said()
        self.assertFalse([line for line in out if line.startswith("Overlap")])
        self.assertNotIn("## Overlap", self.gh.bodies[0])

    def test_gh_failing_is_one_line_and_ready_goes_on(self) -> None:
        self.gh.prs = None
        shipped, out = self.said()
        self.assertEqual(7, shipped.pr)
        self.assertEqual(
            ["Overlap: open PRs not read (gh pr list: gh: could not reach GitHub); worktrees only"],
            [line for line in out if line.startswith("Overlap")],
        )
        self.assertNotIn("## Overlap", self.gh.bodies[0])

    def test_gh_pr_list_runs_only_in_its_one_form(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "gh pr list only as"):
            self.tools().gh(self.wt, ["pr", "list", "--state", "all"])

    def test_reruns_with_no_body_leave_an_open_prs_description_alone(self) -> None:
        other = self.main / ".claude/worktrees/other"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/other", str(other), "origin/main", cwd=self.main)
        (other / "a.txt").write_text("theirs\n")
        self.said()
        first, lane_edit = self.gh.description, list(self.gh.edits)
        self.assertIn("## Overlap", first)
        for text in ("again\n", "and again\n"):
            out: list[str] = []
            self.change(text=text)
            shipped = R.ready(self.wt, R.Request(("a.txt",), "fix: a"), self.tools(say=out.append))
            self.assertFalse(shipped.body_updated)
            self.assertTrue([line for line in out if line.startswith("Overlap: a.txt")])
        self.assertEqual(lane_edit, self.gh.edits)
        self.assertEqual(first, self.gh.description)


class Merges(ReadyCase):
    def test_main_changing_a_touched_file_is_merged_in(self) -> None:
        self.main_commit("a.txt", "".join(f"{i}\n" for i in ["one", *range(2, 9)]))
        self.change("a.txt", "".join(f"{i}\n" for i in [*range(1, 8), "eight"]))
        self.ship()
        parents = sh("git", "log", "-1", "--format=%P", "HEAD~1", cwd=self.wt).split()
        self.assertEqual(2, len(parents), "HEAD~1 is the merge of origin/main")
        self.assertEqual(sh("git", "rev-parse", "origin/main", cwd=self.wt), parents[1])
        self.assertEqual(
            "gen.txt",
            sh("git", "show", "--name-only", "--format=", "HEAD", cwd=self.wt),
            "the regeneration runs after the merge and is committed on top",
        )

    def test_main_changing_only_another_file_is_not_merged(self) -> None:
        base = sh("git", "rev-parse", "origin/main", cwd=self.wt)
        self.main_commit("b.txt", "b2\n")
        self.change()
        out: list[str] = []
        logged: list[str] = []
        bases: list[str] = []
        self.ship(say=out.append, detail=logged.append, golden=lambda repo, at, say: bases.append(at))
        merges = sh("git", "log", "--merges", "--format=%H", "origin/main..HEAD", cwd=self.wt).split()
        self.assertEqual([], merges, "D1214-636a: no shared file, no merge")
        self.assertIn("main moved, no shared file, no merge", out, "on screen, not only in the log (detail)")
        self.assertEqual("b\n", (self.wt / "b.txt").read_text())
        self.assertEqual([base], bases, "the golden compare runs against the branch's own merge base")

    def test_a_conflict_aborts_the_merge_and_stops(self) -> None:
        self.main_commit("a.txt", "theirs\n")
        self.change("a.txt", "mine\n")
        with self.assertRaisesRegex(R.ReadyError, "conflicts in: a.txt"):
            self.ship()
        self.assertFalse((Path(sh("git", "rev-parse", "--git-dir", cwd=self.wt)) / "MERGE_HEAD").exists())
        got = [
            json.loads(x)
            for f in (self.tmp / "events" / "friction").glob("*.jsonl")
            for x in f.read_text().splitlines()
        ]
        self.assertEqual([(e["kind"], e["sub"], e["tool"], e["ref"]) for e in got],
                         [("friction", "conflict", "ready", "origin/main")])  # fmt: skip
        self.assertIn("conflicts in: a.txt", got[0]["text"])


class Refuses(ReadyCase):
    def test_the_main_checkout(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "main checkout"):
            R.ready(self.main, R.Request(("a.txt",), "m"), self.tools())

    def test_a_branch_not_agent_claude(self) -> None:
        sh("git", "checkout", "-q", "-b", "feature/x", cwd=self.wt)
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "not agent/claude"):
            self.ship()

    def test_a_subfolder_and_a_worktree_elsewhere(self) -> None:
        (self.wt / "sub").mkdir()
        with self.assertRaisesRegex(R.ReadyError, "subfolder"):
            R.ready(self.wt / "sub", R.Request((), "m"), self.tools())
        other = self.tmp / "elsewhere"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/other", str(other), cwd=self.main)
        with self.assertRaisesRegex(R.ReadyError, "not an agent worktree"):
            R.ready(other, R.Request((), "m"), self.tools())

    def test_files_that_are_never_committed_by_name(self) -> None:
        (self.wt / ".env.local").write_text("X=1\n")
        (self.wt / "tools/cats/src-repo").mkdir(parents=True)
        (self.wt / "tools/cats/src-repo/x.java").write_text("x\n")
        (self.wt / "dir").mkdir()
        (self.wt / "dir/f.txt").write_text("f\n")
        for path, why in (
            (".env.local", "private file"),
            ("tools/cats/src-repo/x.java", "private file"),
            ("dir", "directory"),
            ("b.txt", "no change"),
            ("../x", "outside"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(R.ReadyError, why):
                self.ship((path,))
        self.assertEqual("", sh("git", "diff", "--cached", "--name-only", cwd=self.wt))

    def test_a_staged_file_not_named(self) -> None:
        (self.wt / "b.txt").write_text("staged\n")
        sh("git", "add", "b.txt", cwd=self.wt)
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "already staged but not in FILES: b.txt"):
            self.ship()

    def test_no_attribution_lines(self) -> None:
        self.attribution.unlink()
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "no attribution lines"):
            self.ship()

    def test_the_private_name_in_the_text(self) -> None:
        self.change()
        with mock.patch.object(R, "private_name_check", lambda repo: lambda text: "NAME" in text):
            with self.assertRaisesRegex(R.ReadyError, "private name"):
                self.ship(msg="fix: NAME")
            with self.assertRaisesRegex(R.ReadyError, "private name"):
                self.ship(body="about NAME")
        self.assertFalse(any(c[:2] == ["pr", "create"] for c in self.gh.calls))

    def test_gh_beyond_view_and_create(self) -> None:
        tools = self.tools()
        for args in (["pr", "merge", "7"], ["pr", "close", "7"], ["api", "-X", "PUT", "x"], ["pr", "comment", "7"]):
            with self.subTest(args=args), self.assertRaisesRegex(R.ReadyError, "does not run gh"):
                tools.gh(self.wt, args)
        self.assertEqual([], self.gh.calls)

    def test_a_push_to_main(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "main"):
            R.push(self.wt, "main")
        self.assertEqual(
            sh("git", "rev-parse", "origin/main", cwd=self.main),
            sh("git", "ls-remote", "origin", "refs/heads/main", cwd=self.main).split()[0],
        )


MULTI_LINE_MSG = "fix(x): a 'b' \\n kept, \\\\ two\nsecond line $(shell echo X) $$HOME\n\nafter a blank line"


class MakefileValues(unittest.TestCase):
    """The ready target passes MSG, BODY and the rest through one recipe line, newlines included."""

    def setUp(self) -> None:
        logs = tempfile.TemporaryDirectory()
        self.addCleanup(logs.cleanup)
        env = mock.patch.dict(
            "os.environ", {"HART_QUIET_LOGS": logs.name, "HART_EVENTS_DIR": "off"}
        )  # why: R.main logs each run; a test run must not reach the real event log (Process events chart)
        env.start()
        self.addCleanup(env.stop)

    def test_unescape(self) -> None:
        self.assertEqual(R.unescape(r"a\nb \\n c\\\\ d\'"), "a\nb \\n c\\\\ d\\'")
        self.assertEqual(R.unescape(r"C:\temp\ end\\"), r"C:\temp\ end" + "\\")
        self.assertEqual(R.unescape("plain text"), "plain text")

    def test_make_passes_a_multi_line_msg_and_body(self) -> None:
        if shutil.which("make") is None:
            self.skipTest("no make")
        values = {
            "FILES": "a.py b.md",
            "MSG": MULTI_LINE_MSG,
            "BODY": "body\n\n- two `id` $(id)",
            "TITLE": "t 'q'",
            "BRANCH": "agent/claude/t",
            "MSG_FILE": "",
            "BODY_FILE": "",
            "TOPIC": "my-topic",
        }
        dry = subprocess.run(
            ["make", "-s", "-n", "-C", str(ROOT), "ready", "PY=python3", *(f"{k}={v}" for k, v in values.items())],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("python3 factory/agent/ready.py --escaped ", dry)
        # The recipe from ready.py on, with printf in place of ready.py: one NUL-ended line per argument.
        line = dry[dry.index("python3 factory/agent/ready.py") :].replace(
            "python3 factory/agent/ready.py", "printf '%s\\0'", 1
        )
        out = subprocess.run(["/bin/sh", "-c", line], capture_output=True, text=True, check=True).stdout
        args = out.split("\0")[:-1]
        got = {
            args[i].removeprefix("--").replace("-", "_"): R.unescape(args[i + 1]) for i in range(1, len(args) - 1, 2)
        }
        self.assertEqual(got, {k.lower(): v for k, v in values.items()})

    def test_replace_body_reaches_the_request(self) -> None:
        if shutil.which("make") is None:
            self.skipTest("no make")
        for value, flag in (("1", True), ("", False)):
            with self.subTest(value=value):
                dry = subprocess.run(
                    ["make", "-s", "-n", "-C", str(ROOT), "ready", f"REPLACE_BODY={value}"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertEqual(flag, "--replace-body" in dry)
        seen: list[Any] = []

        def fake_ready(_repo: Path, request: Any, *_: Any) -> Any:
            seen.append(request)
            raise R.ReadyError("stop here")

        with mock.patch.object(R, "ready", fake_ready), contextlib.redirect_stderr(io.StringIO()):
            R.main(["--body", "b", "--replace-body"])
            R.main(["--body", "b"])
        self.assertEqual([True, False], [r.replace_body for r in seen])

    def test_main_reads_the_escaped_form(self) -> None:
        seen: list[Any] = []

        def fake_ready(_repo: Path, request: Any, *_: Any) -> Any:
            seen.append(request)
            raise R.ReadyError("stop here")

        with mock.patch.object(R, "ready", fake_ready), contextlib.redirect_stderr(io.StringIO()):
            code = R.main(["--escaped", "--files", "a.py", "--msg", r"line one\nline two \\n", "--body", r"b\n\nc"])
        self.assertEqual(code, 1)
        self.assertEqual(seen[0].msg, "line one\nline two \\n")
        self.assertEqual(seen[0].body, "b\n\nc")
        with mock.patch.object(R, "ready", fake_ready), contextlib.redirect_stderr(io.StringIO()):
            R.main(["--msg", r"kept\n as typed"])
        self.assertEqual(seen[1].msg, r"kept\n as typed")


if __name__ == "__main__":
    unittest.main()
