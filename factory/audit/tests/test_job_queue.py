from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import job_queue  # noqa: E402

QUEUE = """
[[job]]
name = "first"
agent = "process-engineer"
brief = "/tmp/first.txt"
after = [101]

[[job]]
name = "second"
agent = "tool-fixer"
brief = "/tmp/second.txt"
cap = 1.5
hold = true

[[job]]
name = "third"
agent = "docs-keeper"
brief = "/tmp/third.txt"
"""


class JobQueueTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.queue = tmp / "q.toml"
        self.log = tmp / "q.log"
        for name in ("first", "second", "third"):
            (tmp / f"{name}.txt").write_text("brief")
        self.queue.write_text(QUEUE.replace("/tmp/", f"{tmp}/"))
        self.started: list[list[str]] = []

    def run_tick(self, go: bool, merged: set[int], launch: bool) -> tuple[int, str]:
        deps = job_queue.Deps(
            gate=lambda: (go, "fake capacity"),
            merged=lambda n: n in merged,
            start=self.started.append,
        )
        rc, lines = job_queue.tick(self.queue, self.log, launch, deps)
        return rc, "\n".join(lines)

    def test_prerequisite_not_merged_skips_to_next_free_item(self) -> None:
        rc, out = self.run_tick(True, set(), False)
        self.assertEqual(rc, 0)
        self.assertIn("first: waits for PR #101", out)
        self.assertIn("second: held", out)
        self.assertIn("would launch third", out)
        self.assertEqual(self.started, [])

    def test_merged_prerequisite_picks_first_item(self) -> None:
        _, out = self.run_tick(True, {101}, False)
        self.assertIn("would launch first", out)
        self.assertIn("--agent process-engineer", out)
        self.assertIn("--budget 2.5", out)

    def test_capacity_hold_launches_nothing(self) -> None:
        rc, out = self.run_tick(False, {101}, True)
        self.assertEqual(rc, 1)
        self.assertIn("held by capacity: fake capacity", out)
        self.assertEqual(self.started, [])
        self.assertFalse(self.log.exists())

    def test_launch_logs_and_is_not_repeated(self) -> None:
        rc, _ = self.run_tick(True, {101}, True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.started), 1)
        self.assertEqual(Path(self.started[0][0]).name, "claude-api-job")
        self.assertEqual(json.loads(self.log.read_text())["name"], "first")
        self.run_tick(True, {101}, True)
        self.assertEqual(json.loads(self.log.read_text().splitlines()[1])["name"], "third")
        rc, out = self.run_tick(True, {101}, True)
        self.assertEqual(rc, 1)
        self.assertIn("nothing to start", out)
        self.assertEqual(len(self.started), 2)

    def test_hold_is_honoured_when_alone(self) -> None:
        self.queue.write_text('[[job]]\nname = "second"\nagent = "x"\nbrief = "b"\nhold = true\n')
        rc, out = self.run_tick(True, set(), True)
        self.assertEqual(rc, 1)
        self.assertEqual(self.started, [])
        self.assertIn("second: held", out)

    def test_bad_queue_fails_closed(self) -> None:
        self.queue.write_text('[[job]]\nname = "Bad Name"\nagent = "x"\nbrief = "b"\n')
        rc, out = self.run_tick(True, set(), True)
        self.assertEqual(rc, 2)
        self.assertIn("must be [a-z0-9-]", out)
        self.queue.write_text("[[job]\n")
        self.assertEqual(self.run_tick(True, set(), True)[0], 2)
        self.assertEqual(self.started, [])

    def test_bad_after_and_cap_fail_closed(self) -> None:
        for bad in ('after = "12"', "after = [true]", "cap = nan", "cap = inf", "cap = -50", "cap = 0"):
            self.queue.write_text(f'[[job]]\nname = "x"\nagent = "a"\nbrief = "b"\n{bad}\n')
            rc, _ = self.run_tick(True, set(), True)
            self.assertEqual(rc, 2, bad)
        self.assertEqual(self.started, [])

    def test_missing_brief_is_not_started_or_logged(self) -> None:
        self.queue.write_text('[[job]]\nname = "x"\nagent = "a"\nbrief = "/nonexistent/b.txt"\n')
        rc, out = self.run_tick(True, set(), True)
        self.assertEqual(rc, 2)
        self.assertIn("not a file", out)
        self.assertEqual(self.started, [])
        self.assertFalse(self.log.exists())

    def test_failed_start_is_not_logged(self) -> None:
        def boom(cmd: list[str]) -> None:
            raise job_queue.QueueError("exited with status 2")

        deps = job_queue.Deps(gate=lambda: (True, ""), merged=lambda n: True, start=boom)
        rc, lines = job_queue.tick(self.queue, self.log, True, deps)
        self.assertEqual(rc, 1)
        self.assertIn("not logged", "\n".join(lines))
        self.assertFalse(self.log.exists())

    def test_start_detached_reports_early_exit_and_closes_output(self) -> None:
        with self.assertRaises(job_queue.QueueError):
            job_queue.start_detached([sys.executable, "-c", "import sys; sys.exit(2)"])
        child = "import time; print('x'); time.sleep(30)"
        parent = (
            "import job_queue; job_queue.STARTUP_WAIT = 0.3\n"
            f"p = job_queue.start_detached([{sys.executable!r}, '-c', {child!r}])\n"
            "p.kill()\n"
        )
        r = subprocess.run(
            [sys.executable, "-c", parent],
            capture_output=True,
            text=True,
            timeout=20,
            cwd=str(Path(job_queue.__file__).parent),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout + r.stderr, "")

    def test_missing_queue_is_empty(self) -> None:
        self.queue.unlink()
        rc, out = self.run_tick(True, set(), True)
        self.assertEqual(rc, 1)
        self.assertIn("nothing to start", out)


if __name__ == "__main__":
    unittest.main()
