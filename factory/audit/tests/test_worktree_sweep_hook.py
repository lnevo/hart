""".claude/hooks/worktree_sweep.py: the sweep's lines become one summary line in the
session context and go in full to a log; a sweep that fails, cannot start or runs out of time is one line too, and
the memory folder check gives at most one warning line. A fake factory/ship.py stands in for the sweep."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, UTC
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from repo_template import load_module  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOOK = load_module("worktree_sweep_hook_test", ROOT / ".claude/hooks/worktree_sweep.py")


def run_start(case: unittest.TestCase, cwd: str, source: str, **said: list[str]) -> list[str]:
    event = {"hook_event_name": "SessionStart", "source": source, "cwd": cwd, "session_id": "s1"}
    names = ("main_checkout_line", "session_line", "clock_line", "memory_line")
    # why: a session start trims the block log, and must not trim the real one
    env = {"CLAUDE_PROJECT_DIR": cwd, "HART_BLOCK_LOG": "/nonexistent/blocks.jsonl"}
    out = io.StringIO()
    with (
        mock.patch.dict(os.environ, env),
        mock.patch.object(HOOK, "start_sweep", return_value=[]),
        mock.patch.object(HOOK, "start_orient", return_value=None),
        mock.patch.multiple(HOOK, **{n: mock.Mock(return_value=said.get(n, [])) for n in names}),
        mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
        mock.patch.object(sys, "stdout", out),
    ):
        case.assertEqual(HOOK.main(), 0)
        HOOK.session_line.assert_called_once_with(cwd, event)
    return json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].splitlines()


class MainAfterABashCall(unittest.TestCase):
    """After a Bash call the hook never sweeps; the sweep runs at session start."""

    def run_main(self, command: str) -> tuple[mock.MagicMock, str]:
        event = {"hook_event_name": "PostToolUse", "tool_input": {"command": command}, "cwd": "/nowhere"}
        out = io.StringIO()
        with (
            mock.patch.object(HOOK, "start_sweep", return_value=[]) as sweep,
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(HOOK.main(), 0)
        return sweep, out.getvalue()

    def test_a_merge_does_not_sweep_or_print(self) -> None:
        sweep, out = self.run_main("cd x && gh pr merge --squash 12")
        sweep.assert_not_called()
        self.assertEqual(out, "")


class SweepLines(unittest.TestCase):
    def project(self, body: str) -> str:
        """A project folder whose sweep script runs ``body``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "factory/ship.py"
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        return tmp.name

    def test_removed_kept_and_waiting_lines_are_kept_and_noise_dropped(self) -> None:
        project = self.project('print("removed a"); print("noise"); print("kept b"); print("waiting c")')
        self.assertEqual(HOOK.sweep_lines(project, project), HOOK.Lines(["removed a", "kept b", "waiting c"], []))

    def test_a_failure_is_one_line_with_its_last_error(self) -> None:
        project = self.project('print("removed a"); sys.stderr.write("Traceback\\nOSError: disk full\\n"); sys.exit(1)')
        self.assertEqual(
            HOOK.sweep_lines(project, project),
            HOOK.Lines(["removed a"], ["Worktree sweep failed: OSError: disk full; run make housekeeping"]),
        )

    def test_a_timeout_is_one_line(self) -> None:
        project = self.project("time.sleep(5)")
        with mock.patch.object(HOOK, "TIMEOUT", 0.2):
            lines = HOOK.sweep_lines(project, project)
        self.assertEqual(
            lines, HOOK.Lines([], ["Worktree sweep took over 0.2 s and was stopped; run make housekeeping"])
        )

    def test_a_checkout_without_the_script_has_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(HOOK.sweep_lines(tmp, tmp), HOOK.Lines([], []))

    def test_the_sweep_is_factory_ship_sweep_run_in_the_sessions_folder(self) -> None:
        project = self.project('import os; print("removed " + " ".join(sys.argv[1:]) + " in " + os.getcwd())')
        with tempfile.TemporaryDirectory() as there:
            (lines,) = HOOK.sweep_lines(project, there).details
            self.assertEqual(lines, f"removed sweep --budget {HOOK.BUDGET} in {os.path.realpath(there)}")
            self.assertEqual(HOOK.WORKTREES_SCRIPT, "factory/ship.py")
            gone = os.path.join(there, "gone")  # a session folder that no longer exists: the project's folder runs it
            (lines,) = HOOK.sweep_lines(project, gone).details
            self.assertTrue(lines.endswith(f" in {os.path.realpath(project)}"))


class DetachedSweep(unittest.TestCase):
    """Session start does not wait for the sweep: it shows the last finished one and starts the next, one at a time."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project, self.cwd = self.root / "project", self.root / "cwd"
        (self.project / "factory").mkdir(parents=True)
        self.cwd.mkdir()

    def ship(self, body: str) -> None:
        text = f"import os, sys, time\nfrom pathlib import Path\nroot = Path({str(self.root)!r})\n{body}\n"
        (self.project / "factory/ship.py").write_text(text, encoding="utf-8")

    def wait(self, ready) -> None:
        end = time.monotonic() + 20
        while not ready():
            self.assertLess(time.monotonic(), end, "the detached sweep did not get there")
            time.sleep(0.05)

    @contextlib.contextmanager
    def popen(self, **kw):
        # why: the hook's git call goes through Popen too
        with (
            mock.patch.object(HOOK, "main_folder", return_value=self.project),
            mock.patch.object(HOOK.subprocess, "Popen", **kw) as popen,
        ):
            yield popen

    def locked(self) -> bool:
        with HOOK.one_sweep(self.project / HOOK.RUNNING) as held:
            return held is None

    def test_the_start_does_not_wait_and_the_next_one_shows_what_the_sweep_did(self) -> None:
        self.ship(
            "while not (root / 'go').exists(): time.sleep(0.05)\n"
            "print('removed a; saved'); print('kept ' + os.getcwd() + ': changes')"
        )
        self.assertEqual(HOOK.last_sweep(str(self.project)), [])
        self.assertEqual(HOOK.start_sweep(str(self.project), str(self.cwd)), [])
        self.assertEqual(HOOK.last_sweep(str(self.project)), [])
        (self.root / "go").touch()
        self.wait((self.project / HOOK.LAST).exists)
        (line,) = HOOK.last_sweep(str(self.project))
        self.assertRegex(
            line, r"^Last finished \d{4}-\d\d-\d\d \d\d:\d\d: Worktree sweep: removed 1, kept 1 \(1 need a"
        )
        self.assertIn(f"kept {self.cwd}: changes", (self.project / HOOK.LOG).read_text(encoding="utf-8"))

    def test_the_detached_run_sits_in_the_project_so_the_sweep_finds_it_in_use(self) -> None:
        self.ship("")
        with self.popen() as popen:
            self.assertEqual(HOOK.start_sweep(str(self.project), str(self.cwd)), [])
        (argv,), kw = popen.call_args
        self.assertEqual(argv[2:], ["sweep", str(self.project), str(self.cwd)])
        self.assertEqual((kw["cwd"], kw["start_new_session"]), (str(self.project), True))
        self.assertEqual({kw[k] for k in ("stdin", "stdout", "stderr")}, {subprocess.DEVNULL})

    def test_a_second_sweep_does_not_run_beside_the_first(self) -> None:
        self.ship("(root / 'ran').touch()")
        with HOOK.one_sweep(self.project / HOOK.RUNNING):
            self.assertEqual(HOOK.run_sweep(str(self.project), str(self.cwd)), 0)
        self.assertFalse((self.root / "ran").exists() or (self.project / HOOK.LAST).exists())
        HOOK.run_sweep(str(self.project), str(self.cwd))
        self.assertTrue((self.root / "ran").exists() and (self.project / HOOK.LAST).exists())

    def test_a_sweep_that_outlives_its_killed_run_still_shuts_the_next_one_out(self) -> None:
        self.ship("(root / 'pid').write_text(str(os.getpid()) + '.'); time.sleep(60)")
        argv = [sys.executable, HOOK.__file__, "sweep", str(self.project), str(self.cwd)]
        with subprocess.Popen(argv) as run:
            pid_file = self.root / "pid"
            self.wait(lambda: pid_file.exists() and pid_file.read_text().endswith("."))
            run.kill()
        self.assertTrue(self.locked())
        os.kill(int(pid_file.read_text()[:-1]), 9)
        self.wait(lambda: not self.locked())

    def test_a_quiet_sweep_clears_the_last_lines_and_a_failure_is_shown(self) -> None:
        self.ship("sys.exit('disk full')")
        HOOK.run_sweep(str(self.project), str(self.cwd))
        self.assertRegex(HOOK.last_sweep(str(self.project))[0], "Worktree sweep failed: disk full; run make housekeep")
        self.ship("print('removed a')")
        HOOK.run_sweep(str(self.project), str(self.cwd))
        self.assertEqual(HOOK.last_sweep(str(self.project)), [])
        with mock.patch.object(HOOK, "sweep_lines", side_effect=RuntimeError("boom")):
            HOOK.run_sweep(str(self.project), str(self.cwd))
        self.assertRegex(HOOK.last_sweep(str(self.project))[0], "Worktree sweep failed: RuntimeError: boom")
        for bad in (b"", b"\xff\n"):
            (self.project / HOOK.LAST).write_bytes(bad)
            self.assertRegex(HOOK.last_sweep(str(self.project))[0], "^Last worktree sweep: .* not read")

    def test_a_worktree_reads_and_writes_the_main_checkouts_files(self) -> None:
        self.ship("print('kept x: changes')")
        git = ["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "factory"], check=True)
        subprocess.run([*git, "commit", "-qm", "x"], check=True)
        tree = str(self.root / "wt")
        subprocess.run([*git, "worktree", "add", "-q", "-b", "x", tree], check=True)
        HOOK.run_sweep(tree, tree)
        self.assertTrue((self.project / HOOK.LAST).exists())
        self.assertEqual(HOOK.last_sweep(tree), HOOK.last_sweep(str(self.project)))
        self.assertEqual(len(HOOK.last_sweep(tree)), 1)

    def test_files_the_detached_run_cannot_write_are_one_line_at_session_start(self) -> None:
        self.ship("")
        for name in (HOOK.RUNNING, f"{HOOK.LAST}.part"):
            with self.subTest(name), self.popen() as popen:
                (self.project / name).mkdir(parents=True)
                (line,) = HOOK.start_sweep(str(self.project), str(self.cwd))
                self.assertRegex(line, r"^Worktree sweep did not start \(.*\); run make housekeeping$")
                popen.assert_not_called()
                (self.project / name).rmdir()

    def test_a_checkout_without_the_script_or_a_failed_start_is_no_error(self) -> None:
        self.assertEqual(HOOK.start_sweep(str(self.project), str(self.cwd)), [])
        self.ship("")
        with self.popen(side_effect=OSError("no python")):
            (line,) = HOOK.start_sweep(str(self.project), str(self.cwd))
        self.assertEqual(line, "Worktree sweep did not start (no python); run make housekeeping")


class Report(unittest.TestCase):
    """The sweep lines become one summary line that names only the worktrees needing a look."""

    def log(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name) / "logs" / "sweep.log"

    def test_one_line_names_only_what_needs_a_look_and_the_log_has_every_line(self) -> None:
        swept = HOOK.Lines(
            [
                "removed /w/a (agent/claude/a, PR merged)",
                "kept /w/b (agent/claude/b): merged, but has uncommitted or untracked changes",
                "waiting /w/c (agent/claude/c): locked",
                "kept /w/d: git worktree remove refused: busy",
            ],
            [],
        )
        log = self.log()
        lines = HOOK.report(swept, log)
        self.assertEqual(
            lines,
            [f"Worktree sweep: removed 1, kept 3 (2 need a look: b, d); details: {log}"],
        )
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[1:], swept.details)

    def test_problems_follow_the_summary_and_stand_alone_when_nothing_else_was_said(self) -> None:
        problem = "Worktree sweep failed: exit 3; run make housekeeping"
        self.assertEqual(HOOK.report(HOOK.Lines([], [problem]), self.log()), [problem])
        lines = HOOK.report(HOOK.Lines(["left 2 merged worktree(s) for the next sweep"], [problem]), self.log())
        self.assertEqual(len(lines), 2)
        self.assertIn("some left for the next sweep", lines[0])
        self.assertEqual(lines[1], problem)

    def test_a_quiet_run_says_nothing(self) -> None:
        self.assertEqual(HOOK.report(HOOK.Lines([], []), self.log()), [])

    def test_a_run_that_kept_nothing_goes_to_the_log_only(self) -> None:
        log = self.log()
        swept = HOOK.Lines(["removed /w/a (agent/claude/a, PR merged)"], [])
        self.assertEqual(HOOK.report(swept, log), [])
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[1:], swept.details)
        (line,) = HOOK.report(HOOK.Lines(["waiting /w/c (agent/claude/c): locked"], []), log)
        self.assertIn("removed 0, kept 1", line)

    def test_a_removed_line_that_says_more_shows_the_summary(self) -> None:
        for more in (
            "removed a; unpushed commits saved as refs/rescue/a",
            "removed /w/a (agent/claude/a, PR merged; its changes are saved to refs/rescue/a and /p/a.patch)",
            "removed a; branch agent/claude/a kept: it moved to 0123456789ab",
        ):
            with self.subTest(more):
                log = self.log()
                (line,) = HOOK.report(HOOK.Lines(["removed b", more], []), log)
                self.assertTrue(line.endswith(f"removed 2, kept 0; details: {log}"), line)

    def test_a_log_that_was_not_written_shows_the_summary(self) -> None:
        log = self.log()
        log.mkdir(parents=True)
        (line,) = HOOK.report(HOOK.Lines(["removed a"], []), log)
        self.assertIn("removed 1, kept 0; details not saved (", line)


class Memory(unittest.TestCase):
    """The memory check reads a temporary folder only, never the real one."""

    def folder(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, text in files.items():
            Path(tmp.name, name).write_text(text, encoding="utf-8")
        return Path(tmp.name)

    def test_a_tidy_folder_and_a_missing_one_say_nothing(self) -> None:
        tidy = self.folder({"MEMORY.md": "- [A](a.md) — x\n", "a.md": "see [[a]]\n"})
        self.assertEqual(HOOK.memory_line(tidy), [])
        self.assertEqual(HOOK.memory_line(tidy / "gone"), [])

    def test_every_problem_is_in_one_line(self) -> None:
        files = {f"m{i}.md": "" for i in range(41)}
        files["m0.md"] = "[[nowhere]]"
        files["MEMORY.md"] = "".join(f"- [M](m{i}.md)\n" for i in range(40)) + "- [Gone](gone.md)\n"
        lines = HOOK.memory_line(self.folder(files))
        self.assertEqual(
            lines,
            [
                "Memory: 41 files (cap 40), 1 dangling link(s) [[nowhere]], 1 MEMORY.md entry with "
                "no file: gone.md, 1 file(s) not in MEMORY.md: m40.md; move rulings into the skill "
                "or wiki they govern."
            ],
        )

    def test_the_folder_follows_the_main_checkout_and_the_env_var_overrides_it(self) -> None:
        with mock.patch.dict(os.environ, {HOOK.MEMORY_ENV: "/elsewhere/memory"}):
            self.assertEqual(HOOK.memory_folder("/any"), Path("/elsewhere/memory"))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {HOOK.MEMORY_ENV: ""}):
            real = Path(tmp).resolve()
            slug = str(real).replace("/", "-").replace(".", "-").replace("_", "-")
            want = Path.home() / ".claude" / "projects" / slug / "memory"
            self.assertEqual(HOOK.memory_folder(tmp), want)
            for err in (subprocess.TimeoutExpired("git", 5), FileNotFoundError("git")):
                with mock.patch.object(subprocess, "run", side_effect=err):
                    self.assertEqual(HOOK.memory_folder(tmp), want)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            Path(tmp, "inside").mkdir()
            self.assertEqual(HOOK.memory_folder(f"{tmp}/inside"), want)


class MainCheckoutLine(unittest.TestCase):
    def test_the_main_checkout_gets_one_line_and_a_worktree_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.realpath(os.path.join(tmp, "main"))
            os.makedirs(os.path.join(main, "factory", "agent"))
            Path(main, "factory", "ship.py").write_text("", encoding="utf-8")
            git = ["git", "-C", main, "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
            subprocess.run(["git", "init", "-q", "-b", "main", main], check=True)
            subprocess.run([*git, "add", "factory"], check=True)
            subprocess.run([*git, "commit", "-qm", "x"], check=True)
            tree = os.path.join(tmp, "wt")
            subprocess.run([*git, "worktree", "add", "-q", "-b", "agent/claude/x", tree], check=True)
            self.assertEqual(
                HOOK.main_checkout_line(main), ["The main checkout is read-only: start work with make wt TOPIC=<topic>"]
            )
            self.assertEqual(HOOK.main_checkout_line(tree), [])
            self.assertEqual(HOOK.main_checkout_line(tmp), [])


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class LanesAtSessionStart(unittest.TestCase):
    def project(self, body: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / HOOK.LANES_SCRIPT
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        return tmp.name

    def lines(self, body: str) -> list[str]:
        started = HOOK.start_lanes(self.project(body))
        assert started is not None
        return list(HOOK.lanes_lines(*started))

    def test_the_status_lines_pass_through(self) -> None:
        body = 'assert sys.argv[1:] == ["status", "--short"]; print("Lanes (x):"); print("  warning: y")'
        self.assertEqual(self.lines(body), ["Lanes (x):", "  warning: y"])

    def test_a_failure_and_a_timeout_are_one_line(self) -> None:
        self.assertEqual(
            self.lines('sys.stderr.write("lanes: boom\\n"); sys.exit(2)'),
            ["Lanes not read: lanes: boom; run make orient"],
        )
        with mock.patch.object(HOOK, "LANES_TIMEOUT", 0.2):
            self.assertEqual(self.lines("time.sleep(5)"), ["Lanes took over 0.2 s and were stopped; run make orient"])

    def test_a_timeout_also_stops_the_child_lanes_started(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            body = (
                "import subprocess\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
                "time.sleep(30)"
            )
            with mock.patch.object(HOOK, "LANES_TIMEOUT", 1.5):
                self.assertEqual(self.lines(body), ["Lanes took over 1.5 s and were stopped; run make orient"])
            pid = int(pid_file.read_text(encoding="utf-8"))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and alive(pid):
                time.sleep(0.05)
            self.assertFalse(alive(pid), "the grandchild outlived the timeout")

    def test_a_checkout_without_the_script_starts_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(HOOK.start_lanes(tmp))
            self.assertIsNone(HOOK.start_unlanded(tmp))

    def test_the_unlanded_pr_sweep_lines_pass_through_and_a_timeout_is_one_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / HOOK.UNLANDED_SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text(
                "import sys, time\nassert sys.argv[1] == 'sweep'\n"
                "if '--gh-timeout' not in sys.argv: time.sleep(5)\nprint('Unlanded PRs (x):')\nprint('  #7 a')\n"
            )
            started = HOOK.start_unlanded(tmp)
            assert started is not None
            self.assertEqual(["Unlanded PRs (x):", "  #7 a"], HOOK.unlanded_lines(*started))
            script.write_text("import time\ntime.sleep(5)\n")
            with mock.patch.object(HOOK, "UNLANDED_TIMEOUT", 0.2):
                started = HOOK.start_unlanded(tmp)
                assert started is not None
                self.assertEqual(
                    ["Unlanded PRs took over 0.2 s and were stopped; run make orient"], HOOK.unlanded_lines(*started)
                )

    def test_a_start_after_a_compaction_shows_the_lanes(self) -> None:
        project = self.project('print("Lanes (from the job records):"); print("  p: P-L1 open #5")')
        context = run_start(self, project, "compact")
        self.assertEqual(context, ["Lanes (from the job records):", "  p: P-L1 open #5"])


class SessionLineAtStart(unittest.TestCase):
    def test_the_owner_inbox_is_first_and_a_broken_one_never_stops_the_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / HOOK.OWED_SCRIPT
            script.parent.mkdir(parents=True)
            for body, want in (('return ["Owner tickets"]', ["Owner tickets"]), ("raise ValueError", [])):
                script.write_text(f"def bulletin_lines():\n    {body}\n")
                got = run_start(self, tmp, "startup", session_line=["This session"], clock_line=["Now"])
                self.assertEqual(got, [*want, "This session", "Now"])

    def test_the_line_comes_from_the_projects_script_with_the_hooks_session_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / HOOK.SESSION_SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text(
                "def line(sid, project):\n    return f'This session: fresh [{sid[:8]}] in {project.name}'\n"
            )
            got = HOOK.session_line(tmp, {"session_id": "fb6f41a5-2131"})
            self.assertEqual(got, [f"This session: fresh [fb6f41a5] in {Path(tmp).name}"])
            script.write_text("raise RuntimeError('bad registry')\n")
            got = HOOK.session_line(tmp, {})
            self.assertEqual(len(got), 1)
            self.assertIn("This session: name not read (RuntimeError: bad registry); ListAgents", got[0])
            script.unlink()
            self.assertEqual(HOOK.session_line(tmp, {}), [])

    def test_the_session_line_is_first_at_session_start(self) -> None:
        context = run_start(
            self,
            "/nowhere",
            "clear",
            main_checkout_line=["The main checkout is read-only"],
            session_line=["This session: fresh [s1], no project"],
            clock_line=["Now: Mon 2026-12-14 02:07 EST"],
        )
        self.assertEqual(
            context,
            ["This session: fresh [s1], no project", "Now: Mon 2026-12-14 02:07 EST", "The main checkout is read-only"],
        )

    def test_the_clock_line_is_the_one_eta_nudge_prints_every_turn(self) -> None:
        got = HOOK.clock_line()
        self.assertEqual(len(got), 1)
        self.assertRegex(got[0], r"^Now: [A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+$")

    def test_every_prompt_gets_the_clock_line_alone(self) -> None:
        done = subprocess.run(
            [sys.executable, str(ROOT / ".claude/hooks/eta_nudge.py")],
            input='{"prompt": "x"}',
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertRegex(done.stdout, r"\ANow: [A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+\n\Z")
        at = datetime(2026, 12, 14, 7, 7, tzinfo=UTC)
        nudge = load_module("eta_nudge_clock_test", ROOT / ".claude/hooks/eta_nudge.py")
        self.addCleanup(time.tzset)  # why: runs after patch.dict puts TZ back, so later tests see the real zone
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):
            time.tzset()
            self.assertEqual("Now: Mon 2026-12-14 02:07 EST", nudge.clock_line(at))


if __name__ == "__main__":
    unittest.main()
