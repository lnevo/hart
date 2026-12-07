"""Tests for tools/agent/takeover_ship.py (wiki/projects/process-reset.md, P-L46): git, gh, make ready and land stubbed."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/ops")
import takeover_ship as ts  # noqa: E402

AT = datetime(2026, 12, 6, 22, 5, 9).astimezone()
PAGE = "# P\n\nStatus: active\nCoordinator: hart-43, since 2026-12-05 19:20\n\nGoal: x.\n"


def branch(stamp: str, slug: str = "process-reset") -> str:
    return f"agent/claude/takeover-{slug}-{stamp}"


class Fake:
    def __init__(self, tmp: Path, before: list[dict[str, Any]], after: list[dict[str, Any]], number: int = 50) -> None:
        self.tmp, self.lists, self.number = tmp, [before, after], number
        self.calls: list[list[str]] = []
        self.bodies: list[str] = []
        self.landed: list[int] = []
        self.trees: list[str] = []
        self.shipped = ("", "")

    def gh(self, args: list[str]) -> str:
        self.calls.append(args)
        return json.dumps(self.lists.pop(0)) if args[:2] == ["pr", "list"] else ""

    def worktree(self, name: str) -> Path:
        self.trees.append(name)
        tree = self.tmp / name
        (tree / "wiki/projects").mkdir(parents=True)
        (tree / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        return tree

    def ready(self, tree: Path, title: str, body_file: Path, files: str) -> str:
        self.bodies.append(body_file.read_text(encoding="utf-8"))
        self.shipped = (title, files)
        return f"PR #{self.number} https://example.invalid/pull/{self.number}\nhead {'a' * 40}\n"

    def land(self, number: int) -> int:
        self.landed.append(number)
        return 0

    def steps(self) -> ts.Steps:
        return ts.Steps(gh=self.gh, worktree=self.worktree, ready=self.ready, land=self.land)

    def closed(self) -> list[str]:
        return [c[2] for c in self.calls if c[:2] == ["pr", "close"]]


class Run(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_the_job_writes_the_line_in_its_own_worktree_ships_it_and_lands_it(self) -> None:
        fake = Fake(self.tmp, [], [{"number": 50, "headRefName": branch("20261206-220509")}])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.trees, ["takeover-process-reset-20261206-220509"])
        page = (self.tmp / fake.trees[0] / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("Status: active\nCoordinator: hart-a7, since 2026-12-06 22:05\n", page)
        self.assertEqual(
            fake.shipped, ("process-reset: hart-a7 takes over as coordinator", "wiki/projects/process-reset.md")
        )
        self.assertTrue(
            fake.bodies[0].startswith("Lane Takeover-20261206220509 of wiki/projects/process-reset.md: hart-a7"),
            fake.bodies[0],
        )
        self.assertNotIn("Supersedes", fake.bodies[0])
        self.assertEqual(fake.landed, [50])
        self.assertEqual(fake.closed(), [])

    def test_the_body_line_is_a_lane_line_of_the_project(self) -> None:
        import lanes

        self.assertEqual(
            lanes.pr_lane({"body": ts.body("process-reset", "hart-a7", AT, [])}),
            ("process-reset", "Takeover-20261206220509"),
        )

    def test_a_later_takeover_closes_the_earlier_open_pr_and_names_it_in_its_body(self) -> None:
        old = {"number": 40, "headRefName": branch("20261206-210000")}
        other = {"number": 41, "headRefName": branch("20261206-210000", "slim-down")}
        mine = {"number": 50, "headRefName": branch("20261206-220509")}
        fake = Fake(self.tmp, [old, other, {"number": 9, "headRefName": "agent/claude/x"}], [old, other, mine])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertIn("Supersedes #40: closed once this PR is open.", fake.bodies[0])
        self.assertEqual(fake.closed(), ["40"])
        self.assertIn("Superseded by #50", fake.calls[-1][-1])
        self.assertEqual(fake.landed, [50])

    def test_an_earlier_pr_that_cannot_be_closed_still_lets_this_pr_land(self) -> None:
        old = {"number": 40, "headRefName": branch("20261206-210000")}
        older = {"number": 39, "headRefName": branch("20261206-200000")}
        mine = {"number": 50, "headRefName": branch("20261206-220509")}
        fake = Fake(self.tmp, [old, older], [older, old, mine])
        steps = fake.steps()

        def gh(args: list[str]) -> str:
            out = fake.gh(args)
            if args[:3] == ["pr", "close", "39"]:
                raise ts.ShipError("gh pr close failed: Pull request #39 can't be closed because it was already merged")
            return out

        steps.gh = gh
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, steps), 0)
        self.assertEqual(fake.closed(), ["39", "40"])
        self.assertEqual(fake.landed, [50])

    def test_an_earlier_takeover_that_finds_a_later_one_open_closes_itself_and_does_not_land(self) -> None:
        later = {"number": 60, "headRefName": branch("20261206-230000")}
        mine = {"number": 50, "headRefName": branch("20261206-220509")}
        fake = Fake(self.tmp, [], [mine, later])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.closed(), ["50"])
        self.assertIn("Superseded by #60", fake.calls[-1][-1])
        self.assertEqual(fake.landed, [])

    def test_no_pr_number_from_make_ready_stops_before_any_close_or_land(self) -> None:
        fake = Fake(self.tmp, [], [])
        steps = fake.steps()
        steps.ready = lambda *_: "make ready: the static checks failed\n"
        with self.assertRaises(ts.ShipError):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual((fake.closed(), fake.landed), ([], []))

    def test_gh_list_that_is_not_json_stops_before_the_worktree(self) -> None:
        fake = Fake(self.tmp, [], [])
        steps = fake.steps()
        steps.gh = lambda _args: "not json"
        with self.assertRaises(ts.ShipError):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual(fake.trees, [])

    def test_only_branches_of_this_project_with_a_full_stamp_count(self) -> None:
        self.assertEqual(ts.stamp_of(branch("20261206-220509"), "process-reset"), "20261206-220509")
        self.assertEqual(ts.stamp_of(branch("20261206-220509", "process-reset-2"), "process-reset"), "")
        self.assertEqual(ts.stamp_of("agent/claude/takeover-process-reset-today", "process-reset"), "")


class Start(unittest.TestCase):
    def test_start_runs_the_job_in_the_background_and_names_its_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spawned: list[dict[str, Any]] = []

            def spawn(argv: list[str], **kw: Any) -> Any:
                spawned.append({"argv": argv, **kw})
                return mock.Mock(pid=4242)

            line = ts.start("process-reset", "hart-a7", AT, Path(tmp), spawn)
            log = Path(tmp) / "takeover-process-reset-20261206-220509.log"
            self.assertIn(f"log: {log}", line)
            self.assertIn("PID 4242", line)
            argv = spawned[0]["argv"]
            self.assertEqual(argv[2:5], ["run", "--project", "process-reset"])
            self.assertEqual(argv[argv.index("--at") + 1], AT.isoformat())
            self.assertTrue(spawned[0]["start_new_session"])
            self.assertIn("takeover of process-reset by hart-a7", log.read_text(encoding="utf-8"))

    def test_main_refuses_a_project_with_no_page(self) -> None:
        done = subprocess.run(
            [
                sys.executable,
                str(Path(ts.__file__)),
                "run",
                "--project",
                "no-such-page",
                "--name",
                "n",
                "--at",
                AT.isoformat(),
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "HART_EVENTS_DIR": tempfile.gettempdir()},
            timeout=60,
        )
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("takeover_ship:", done.stdout)


if __name__ == "__main__":
    unittest.main()
