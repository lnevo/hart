""".claude/hooks/worktree_sweep.py: the sweep's and the progress prune's lines become one summary line in the
session context and go in full to a log; a sweep that fails, cannot start or runs out of time is one line too, and
the memory folder check gives at most one warning line. Fake factory/agent/ scripts stand in for the sweep and the
prune. is_merge decides whether a Bash call was a merge."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _load(name: str, path: Path) -> ModuleType:
    """The module at `path`, loaded by path under `name`."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


os.environ["HART_BULLETINS"] = "/nonexistent/bulletins.toml"  # why: the desk's real board must not reach these tests
HOOK = _load("worktree_sweep_hook_test", ROOT / ".claude/hooks/worktree_sweep.py")


class IsMerge(unittest.TestCase):
    """Only gh as the command word with pr merge as its arguments counts, not the words inside an argument."""

    def test_a_real_merge_matches(self) -> None:
        for command in (
            "gh pr merge 12",
            "cd x && gh pr merge --squash 12",
            "git fetch; gh pr merge 3",
            "ls\ngh pr merge 4",
            "GH_REPO=a/b gh pr merge 5 | tee log",
            "(gh pr merge 6)",
            "/opt/homebrew/bin/gh pr merge 7",
            "echo a#b && gh pr merge 5",
            "cd x # note\ngh pr merge 5",
            "gh -R lnevo/hart pr merge 1404 --squash",
            "gh --repo x pr merge 1",
            "gh --repo=x pr merge 1",
            "env gh pr merge 1",
            "command gh pr merge 1",
            "env A=1 gh pr merge 1",
        ):
            with self.subTest(command=command):
                self.assertTrue(HOOK.is_merge(command))

    def test_the_words_inside_an_argument_do_not_match(self) -> None:
        for command in (
            'grep "gh pr merge" log',
            "echo 'gh pr merge'",
            "cd x && grep -n 'a; gh pr merge' f",
            "gh pr view 12",
            "gh pr",
            "gh -R x pr view 1",
            "cd x # gh pr merge 5",
            "python3 -c 'print(1)\ngh pr merge 1'",
            "",
        ):
            with self.subTest(command=command):
                self.assertFalse(HOOK.is_merge(command))

    def test_unbalanced_quotes_fall_back_to_the_pattern(self) -> None:
        self.assertTrue(HOOK.is_merge("gh pr merge 12 --body 'it's"))
        self.assertFalse(HOOK.is_merge("echo 'gh pr merge"))


class MainAfterABashCall(unittest.TestCase):
    """After a Bash call the hook sweeps only when the command was a merge."""

    def run_main(self, command: str) -> tuple[mock.MagicMock, str]:
        event = {"hook_event_name": "PostToolUse", "tool_input": {"command": command}, "cwd": "/nowhere"}
        out = io.StringIO()
        with (
            mock.patch.object(HOOK, "sweep_lines", return_value=HOOK.Lines([], [])) as sweep,
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(HOOK.main(), 0)
        return sweep, out.getvalue()

    def test_a_merge_sweeps(self) -> None:
        sweep, _ = self.run_main("cd x && gh pr merge --squash 12")
        sweep.assert_called_once()

    def test_a_quoted_pattern_does_not_sweep_or_print(self) -> None:
        sweep, out = self.run_main('grep "gh pr merge" log')
        sweep.assert_not_called()
        self.assertEqual(out, "")


class SweepLines(unittest.TestCase):
    def project(self, body: str) -> str:
        """A project folder whose sweep script runs ``body``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "factory/agent/worktrees.py"
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        return tmp.name

    def test_removed_kept_and_waiting_lines_are_kept_and_noise_dropped(self) -> None:
        project = self.project('print("removed a"); print("noise"); print("kept b"); print("waiting c")')
        self.assertEqual(HOOK.sweep_lines(project, project), HOOK.Lines(["removed a", "kept b", "waiting c"], []))

    def test_nothing_to_say_is_no_line(self) -> None:
        project = self.project("pass")
        self.assertEqual(HOOK.sweep_lines(project, project), HOOK.Lines([], []))

    def test_a_failure_is_one_line_with_its_last_error(self) -> None:
        project = self.project('print("removed a"); sys.stderr.write("Traceback\\nOSError: disk full\\n"); sys.exit(1)')
        self.assertEqual(
            HOOK.sweep_lines(project, project),
            HOOK.Lines(["removed a"], ["Worktree sweep failed: OSError: disk full; run make housekeeping"]),
        )

    def test_a_silent_failure_names_the_exit_code(self) -> None:
        project = self.project("sys.exit(3)")
        self.assertEqual(
            HOOK.sweep_lines(project, project), HOOK.Lines([], ["Worktree sweep failed: exit 3; run make housekeeping"])
        )

    def test_a_timeout_is_one_line(self) -> None:
        project = self.project("time.sleep(5)")
        with mock.patch.object(HOOK, "TIMEOUT", 0.5):
            lines = HOOK.sweep_lines(project, project)
        self.assertEqual(
            lines, HOOK.Lines([], ["Worktree sweep took over 0.5 s and was stopped; run make housekeeping"])
        )

    def test_a_checkout_without_the_script_has_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(HOOK.sweep_lines(tmp, tmp), HOOK.Lines([], []))

    def test_a_checkout_from_before_the_factory_move_still_sweeps(self) -> None:
        # why: W5 moved worktrees.py from tools/agent to factory/agent; an older checkout still has it at tools/agent
        project = self.project('print("removed a")')
        Path(project, "factory").rename(Path(project, "tools"))
        self.assertEqual(HOOK.sweep_lines(project, project), HOOK.Lines(["removed a"], []))
        Path(project, "tools/agent/progress_prune.py").write_text("", encoding="utf-8")
        self.assertEqual(HOOK.agent_script(project, HOOK.PRUNE_SCRIPT), Path(project, "tools/agent/progress_prune.py"))


class Report(unittest.TestCase):
    """The sweep and prune lines become one summary line that names only the worktrees needing a look."""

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
        pruned = HOOK.Lines(["archived /p/x.md to /p/archive/2026-11-25"], [])
        log = self.log()
        lines = HOOK.report(swept, pruned, log)
        self.assertEqual(
            lines,
            [f"Worktree sweep: removed 1, kept 3 (2 need a look: b, d); progress files archived 1; details: {log}"],
        )
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[1:], swept.details + pruned.details)

    def test_problems_follow_the_summary_and_stand_alone_when_nothing_else_was_said(self) -> None:
        problem = "Worktree sweep failed: exit 3; run make housekeeping"
        self.assertEqual(HOOK.report(HOOK.Lines([], [problem]), HOOK.Lines([], []), self.log()), [problem])
        lines = HOOK.report(
            HOOK.Lines(["left 2 merged worktree(s) for the next sweep"], [problem]), HOOK.Lines([], []), self.log()
        )
        self.assertEqual(len(lines), 2)
        self.assertIn("some left for the next sweep", lines[0])
        self.assertEqual(lines[1], problem)

    def test_a_quiet_run_says_nothing(self) -> None:
        self.assertEqual(HOOK.report(HOOK.Lines([], []), HOOK.Lines([], []), self.log()), [])


class PruneLines(unittest.TestCase):
    def run_prune(self, body: str) -> Any:  # a HOOK.Lines; HOOK is loaded by path, so mypy cannot name it
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / HOOK.PRUNE_SCRIPT
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        started = HOOK.start_prune(tmp.name)
        assert started is not None
        return HOOK.prune_lines(*started)

    def test_archived_lines_are_kept(self) -> None:
        self.assertEqual(self.run_prune('print("archived x"); print("noise")'), HOOK.Lines(["archived x"], []))

    def test_a_failure_and_a_timeout_are_one_line(self) -> None:
        failed = self.run_prune('sys.stderr.write("error: gh pr list failed\\n"); sys.exit(1)')
        self.assertEqual(
            failed.problems, [f"Progress files not pruned: error: gh pr list failed; run python3 {HOOK.PRUNE_SCRIPT}"]
        )
        with mock.patch.object(HOOK, "PRUNE_TIMEOUT", 0.5):
            slow = self.run_prune("time.sleep(5)")
        self.assertEqual(
            slow.problems, [f"Progress prune took over 0.5 s and was stopped; run python3 {HOOK.PRUNE_SCRIPT}"]
        )

    def test_a_checkout_without_the_script_starts_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(HOOK.start_prune(tmp))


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
            self.assertEqual(HOOK.memory_folder(tmp), Path.home() / ".claude" / "projects" / slug / "memory")


class OldDrivers(unittest.TestCase):
    """The old merge drivers' git config sections go at session start; other merge settings stay."""

    def test_old_sections_are_removed_once_and_others_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            git = ["git", "-C", tmp]
            subprocess.run([*git, "init", "-q"], check=True)
            for key, value in (
                ("merge.hand-tables.driver", "x"),
                ("merge.hand-tables.name", "y"),
                ("merge.pipeline-map.driver", "z"),
                ("merge.other.driver", "keep"),
                ("merge.conflictStyle", "diff3"),
            ):
                subprocess.run([*git, "config", key, value], check=True)
            self.assertEqual(
                HOOK.old_drivers_line(tmp),
                ["Removed the old merge driver settings from git config: merge.hand-tables, merge.pipeline-map"],
            )
            left = subprocess.run(
                [*git, "config", "--get-regexp", "^merge\\."], capture_output=True, text=True, check=True
            ).stdout.split()
            self.assertEqual(left[0::2], ["merge.other.driver", "merge.conflictstyle"])
            self.assertEqual(HOOK.old_drivers_line(tmp), [])

    def test_a_folder_that_is_not_a_repo_says_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(HOOK.old_drivers_line(tmp), [])


class MainCheckoutLine(unittest.TestCase):
    def test_the_main_checkout_gets_one_line_and_a_worktree_none(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.realpath(os.path.join(tmp, "main"))
            os.makedirs(os.path.join(main, "factory", "agent"))
            Path(main, "factory", "agent", "worktrees.py").write_text("", encoding="utf-8")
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

    def test_main_guard_loads_by_path_with_string_annotations(self) -> None:
        sys.modules.pop("hart_main_guard_for_sweep", None)
        with mock.patch.object(HOOK, "MAIN_CHECKOUT", "main"):
            HOOK.main_checkout_line(str(ROOT))
        guard = sys.modules.get("hart_main_guard_for_sweep")
        self.assertIsNotNone(guard)
        self.assertTrue(hasattr(guard, "main_checkout"))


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
        with mock.patch.object(HOOK, "LANES_TIMEOUT", 0.5):
            self.assertEqual(self.lines("time.sleep(5)"), ["Lanes took over 0.5 s and were stopped; run make orient"])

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
            with mock.patch.object(HOOK, "UNLANDED_TIMEOUT", 0.5):
                started = HOOK.start_unlanded(tmp)
                assert started is not None
                self.assertEqual(
                    ["Unlanded PRs took over 0.5 s and were stopped; run make orient"], HOOK.unlanded_lines(*started)
                )

    def test_a_start_after_a_compaction_shows_the_lanes(self) -> None:
        project = self.project('print("Lanes (from the PRs\' Lane lines):"); print("  p: P-L1 open #5")')
        event = {"hook_event_name": "SessionStart", "source": "compact", "cwd": project}
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": project}),
            mock.patch.object(HOOK, "sweep_lines", return_value=HOOK.Lines([], [])),
            mock.patch.object(HOOK, "old_drivers_line", return_value=[]),
            mock.patch.object(HOOK, "start_orient", return_value=None),
            mock.patch.object(HOOK, "start_prune", return_value=None),
            mock.patch.object(HOOK, "main_checkout_line", return_value=[]),
            mock.patch.object(HOOK, "session_line", return_value=[]),
            mock.patch.object(HOOK, "clock_line", return_value=[]),
            mock.patch.object(HOOK, "memory_line", return_value=[]),
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(HOOK.main(), 0)
        context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(context.splitlines(), ["Lanes (from the PRs' Lane lines):", "  p: P-L1 open #5"])


class SessionLineAtStart(unittest.TestCase):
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
        event = {"hook_event_name": "SessionStart", "source": "clear", "cwd": "/nowhere", "session_id": "s1"}
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/nowhere"}),
            mock.patch.object(HOOK, "sweep_lines", return_value=HOOK.Lines([], [])),
            mock.patch.object(HOOK, "old_drivers_line", return_value=[]),
            mock.patch.object(HOOK, "driver_line", return_value=[]),
            mock.patch.object(HOOK, "start_orient", return_value=None),
            mock.patch.object(HOOK, "start_prune", return_value=None),
            mock.patch.object(HOOK, "start_lanes", return_value=None),
            mock.patch.object(HOOK, "start_reconcile", return_value=None),
            mock.patch.object(HOOK, "start_unlanded", return_value=None),
            mock.patch.object(HOOK, "start_inflight", return_value=[]),
            mock.patch.object(HOOK, "main_checkout_line", return_value=["The main checkout is read-only"]),
            mock.patch.object(HOOK, "session_line", return_value=["This session: fresh [s1], no project"]) as said,
            mock.patch.object(HOOK, "clock_line", return_value=["Now: Mon 2026-12-14 02:07 EST"]),
            mock.patch.object(HOOK, "memory_line", return_value=[]),
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(HOOK.main(), 0)
        context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].splitlines()
        self.assertEqual(
            context[:3],
            ["This session: fresh [s1], no project", "Now: Mon 2026-12-14 02:07 EST", "The main checkout is read-only"],
        )
        self.assertEqual(said.call_args.args, ("/nowhere", event))

    def test_the_clock_line_is_the_one_eta_nudge_prints_every_turn(self) -> None:
        got = HOOK.clock_line()
        self.assertEqual(len(got), 1)
        self.assertRegex(got[0], r"^Now: [A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+$")


class ReconcileAtSessionStart(unittest.TestCase):
    def lines(self, body: str) -> list[str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / HOOK.RECONCILE_SCRIPT
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        started = HOOK.start_reconcile(tmp.name)
        assert started is not None
        return list(HOOK.reconcile_lines(*started))

    def test_what_it_wrote_is_one_counted_line_and_gh_gets_a_short_timeout(self) -> None:
        body = (
            f'assert sys.argv[1:] == ["--gh-timeout", "{HOOK.RECONCILE_GH_TIMEOUT}"]\n'
            'print("closed p L1 (merged): PR #5 merged"); print("closed p L2 (done): no PR")\n'
            'print("cleared p L3: ETA 12:00 cleared"); print("unowned project done: the last unowned lane closed")'
        )
        self.assertEqual(
            self.lines(body),
            [
                "Reconcile: closed 2 lane row(s) with no carrier, cleared 1 passed ETA(s); unowned project done",
            ],
        )

    def test_a_quiet_run_and_github_down_say_nothing(self) -> None:
        self.assertEqual(self.lines('print("GitHub not read: nothing closed")'), [])

    def test_a_failure_and_a_timeout_are_one_line(self) -> None:
        self.assertEqual(
            self.lines('sys.stderr.write("reconcile: boom\\n"); sys.exit(1)'),
            ["Lane rows not reconciled: reconcile: boom; run make housekeeping"],
        )
        with mock.patch.object(HOOK, "RECONCILE_TIMEOUT", 0.5):
            self.assertEqual(
                self.lines("time.sleep(5)"), ["Reconcile took over 0.5 s and was stopped; run make housekeeping"]
            )

    def test_a_checkout_without_the_script_starts_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(HOOK.start_reconcile(tmp))


if __name__ == "__main__":
    unittest.main()


class BulletinBoard(unittest.TestCase):
    BOARD = (
        '[[bulletin]]\nno = "SI 1"\ndecision = "D1"\nexpires = "when written into the agents"\ntext = "keep it short"\n\n'
        '[[bulletin]]\nno = "BO 2"\ndecision = "D2"\nexpires = "2020-01-01"\ntext = "old order"\n\n'
        '[[bulletin]]\nno = "BO 3"\ndecision = "D3"\nexpires = "2099-01-01"\ntext = "future order"\n'
    )

    def lines(self, body: str | None) -> list[str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "bulletins.toml"
        if body is not None:
            path.write_text(body, encoding="utf-8")
        with mock.patch.dict(os.environ, {HOOK.BULLETIN_ENV: str(path)}):
            return HOOK.bulletin_lines()

    def test_active_entries_print_and_an_expired_one_is_skipped(self) -> None:
        got = self.lines(self.BOARD)
        self.assertTrue(got[0].startswith("BULLETIN BOARD"))
        self.assertEqual(
            got[1:],
            [
                "SI 1 (D1, expires when written into the agents): keep it short",
                "BO 3 (D3, expires 2099-01-01): future order",
            ],
        )

    def test_a_missing_or_bad_file_is_silent(self) -> None:
        self.assertEqual(self.lines(None), [])
        self.assertEqual(self.lines("[[bulletin\nnot toml"), [])
        self.assertEqual(self.lines('[[bulletin]]\nno = "BO 1"\n'), [])

    def test_the_block_stays_under_the_cap(self) -> None:
        entry = '[[bulletin]]\nno = "BO {n}"\ndecision = "D"\nexpires = "2099-01-01"\ntext = "{t}"\n'
        got = self.lines("".join(entry.format(n=n, t="x" * 300) for n in range(20)))
        self.assertLessEqual(len("\n".join(got)), HOOK.BULLETIN_CAP)
        self.assertGreater(len(got), 2)

    def test_the_board_is_the_first_block_at_session_start(self) -> None:
        event = {"hook_event_name": "SessionStart", "source": "clear", "cwd": "/nowhere", "session_id": "s1"}
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/nowhere"}),
            mock.patch.object(HOOK, "sweep_lines", return_value=HOOK.Lines([], [])),
            mock.patch.object(HOOK, "old_drivers_line", return_value=[]),
            mock.patch.object(HOOK, "driver_line", return_value=[]),
            mock.patch.object(HOOK, "start_orient", return_value=None),
            mock.patch.object(HOOK, "start_prune", return_value=None),
            mock.patch.object(HOOK, "start_lanes", return_value=None),
            mock.patch.object(HOOK, "start_reconcile", return_value=None),
            mock.patch.object(HOOK, "start_unlanded", return_value=None),
            mock.patch.object(HOOK, "start_inflight", return_value=[]),
            mock.patch.object(HOOK, "main_checkout_line", return_value=[]),
            mock.patch.object(HOOK, "session_line", return_value=["This session: fresh [s1]"]),
            mock.patch.object(HOOK, "clock_line", return_value=[]),
            mock.patch.object(HOOK, "memory_line", return_value=[]),
            mock.patch.object(HOOK, "bulletin_lines", return_value=["BULLETIN BOARD (x)", "SI 1 (D1, expires y): z"]),
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(HOOK.main(), 0)
        context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].splitlines()
        self.assertEqual(context[0], "BULLETIN BOARD (x)")
        self.assertEqual(context[2], "This session: fresh [s1]")
