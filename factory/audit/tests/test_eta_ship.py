"""make ready and make land refuse a passed ETA and take ETA= (wiki/projects/process-reset.md, P-L42; rule R56)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import events  # noqa: E402
import land_case  # noqa: E402
import lanes  # noqa: E402
import ready_case  # noqa: E402

R, LAND = ready_case.R, land_case.LAND
LANE_BODY = "Lane P-L1 of wiki/projects/process-reset.md\n\nWhat changed.\n"
NO_CACHE = mock.patch.dict(os.environ, {"HART_LANE_PRS": str(Path(tempfile.gettempdir()) / "hart-no-lane-prs.json")})


def setUpModule() -> None:
    NO_CACHE.start()  # why: the gate reads the PR list lanes.py last saved; not this Mac's


def tearDownModule() -> None:
    NO_CACHE.stop()


def late_note(folder: Path, lane: str = "P-L1") -> None:
    now = events.now()
    eta = f"{now - timedelta(minutes=10):%H:%M}"
    events.append(
        "note", "eta", at=now - timedelta(minutes=30), folder=folder, project="process-reset", lane=lane, eta=eta
    )


def logged(folder: Path) -> list[dict[str, Any]]:
    return list(events.read(date.min, folder))


class LaneGitHub(land_case.FakeGitHub):
    def __call__(self, args: list[str]) -> str:
        if args[:2] == ["pr", "list"]:
            self.calls.append(args)
            return json.dumps([{"number": 12, "body": self.pr.get("body", "")}, *self.others])
        return super().__call__(args)


class Ready(ready_case.ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.folder = self.tmp / "events"
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)})
        env.start()
        self.addCleanup(env.stop)
        late_note(self.folder)

    def ship_with(self, body: str, eta: str = "") -> Any:
        req = R.Request(("a.txt",), "fix: a", "fix: a", body, topic="topic", notes=("/tmp/b.md", ""), eta=eta)
        return R.ready(self.wt, req, self.tools())

    def test_a_passed_lane_eta_stops_before_anything_is_committed(self) -> None:
        self.change()
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_with(LANE_BODY)
        self.assertIn(
            "make ready TITLE='fix: a' BODY_FILE=/tmp/b.md FILES=a.txt TOPIC=topic ETA=+30m", str(caught.exception)
        )
        self.assertEqual(
            ready_case.sh("git", "rev-parse", "HEAD", cwd=self.wt),
            ready_case.sh("git", "rev-parse", "origin/main", cwd=self.wt),
        )
        self.assertEqual([], self.gh.bodies)

    def test_a_passed_eta_stops_before_the_branch_is_renamed_or_switched(self) -> None:
        ready_case.sh("git", "branch", "-m", "worktree-agent-abc123", cwd=self.wt)
        self.change()
        with self.assertRaises(R.ReadyError):
            self.ship_with(LANE_BODY)
        self.assertEqual("worktree-agent-abc123", ready_case.sh("git", "branch", "--show-current", cwd=self.wt))
        ready_case.sh("git", "branch", "-m", "agent/claude/topic", cwd=self.wt)
        req = R.Request(("a.txt",), "fix: a", "fix: a", LANE_BODY, topic="next", notes=("/tmp/b.md", ""), new_pr=True)
        with self.assertRaisesRegex(R.ReadyError, "Nothing was done"):
            R.ready(self.wt, req, self.tools())
        self.assertEqual("agent/claude/topic", ready_case.sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertEqual("", ready_case.sh("git", "branch", "--list", "agent/claude/next", cwd=self.wt))

    def test_eta_on_the_same_command_posts_it_and_ships(self) -> None:
        self.change()
        before = events.now()
        self.assertEqual(7, self.ship_with(LANE_BODY, "+35m").pr)
        # why: lane F17; make ready also logs a remote event after the note, so the note is picked by kind
        posted = [e for e in logged(self.folder) if e["kind"] == "note"][-1]
        self.assertEqual("P-L1", posted["lane"])
        self.assertEqual("ETA", posted["text"].split()[0])
        self.assertEqual(["note", "note", "remote"], [e["kind"] for e in logged(self.folder)])
        due = datetime.fromisoformat(lanes.eta_at(posted["eta"], posted["at"]))
        self.assertLessEqual(before + timedelta(minutes=34), due)
        self.assertLessEqual(due, events.now() + timedelta(minutes=35))
        self.assertEqual(1, len(self.gh.bodies))

    def test_an_update_reads_the_lane_from_the_open_prs_description(self) -> None:
        self.gh.made, self.gh.description = True, LANE_BODY
        self.change()
        with self.assertRaises(R.ReadyError):
            self.ship_with("Fixed the review finding.")

    def test_a_pr_without_a_lane_line_is_not_refused(self) -> None:
        self.change()
        self.assertEqual(7, self.ship_with("What changed.").pr)

    def test_make_ready_passes_eta_through(self) -> None:
        with mock.patch.object(R, "ready", side_effect=R.ReadyError("stop")) as ready:
            self.assertEqual(1, R.main(["--title", "t", "--body", "b", "--eta", "+35m", "--escaped"]))
        self.assertEqual("+35m", ready.call_args.args[1].eta)


class Land(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"HART_CI_REPO": land_case.SLUG, "HART_STEP_TIMINGS_LOG": ""})
        env.start()
        self.addCleanup(env.stop)
        late_note(self.folder)
        self.gh = LaneGitHub()
        self.gh.pr["body"] = LANE_BODY + "\nReviewed: /code-review high, 1 finding, 1 fixed after finding-verifier\n"

    def land(self, **kw: Any) -> tuple[int, str, Any]:
        lnd = land_case.lander(self.gh, events=True, events_folder=self.folder, **kw)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.run_job(lnd, 12, watch_main=False, log_dir=self.folder / "land")
        return code, buf.getvalue(), lnd

    def test_a_passed_lane_eta_refuses_the_land_and_prints_the_command_again(self) -> None:
        code, out, _ = self.land()
        self.assertEqual(LAND.REFUSED_EXIT, code, out)
        self.assertIn("make land PR=12 ETA=+30m", out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(self.gh.merge_call())

    def test_eta_posts_it_lands_and_the_merge_ends_the_lane(self) -> None:
        when = f"{events.now() + timedelta(minutes=20):%H:%M}"
        code, out, _ = self.land(eta=when)
        self.assertEqual(0, code, out)
        self.assertIn(f"process-reset P-L1: ETA {when} posted", out)
        merge = next(e for e in logged(self.folder) if e["kind"] == "merge")
        self.assertEqual(("process-reset", "P-L1"), (merge["project"], merge["lane"]))
        self.assertNotIn("lane_open", merge)
        self.assertNotIn("process-reset", lanes.open_etas(logged(self.folder)))
        self.assertIn("Lane P-L1 merged: update its row in wiki/projects/process-reset.md\n", out)

    def test_a_refused_land_prints_no_lane_row_reminder(self) -> None:
        _, out, _ = self.land()
        self.assertNotIn("update its row", out)

    def test_a_merge_with_no_lane_line_prints_no_lane_row_reminder(self) -> None:
        self.gh.pr["body"] = "no lane here\nReviewed: /code-review high, 0 findings\n"
        code, out, _ = self.land()
        self.assertEqual(0, code, out)
        self.assertNotIn("update its row", out)

    def test_a_merge_that_leaves_the_lane_another_open_pr_keeps_its_eta(self) -> None:
        self.gh.others = [{"number": 13, "body": LANE_BODY}, {"number": 14, "body": "x"}]
        code, out, _ = self.land(eta=f"{events.now() + timedelta(minutes=20):%H:%M}")
        self.assertEqual(0, code, out)
        merge = next(e for e in logged(self.folder) if e["kind"] == "merge")
        self.assertEqual("#13", merge["lane_open"])
        self.assertEqual(["p-l1"], list(lanes.open_etas(logged(self.folder))["process-reset"].lanes))

    def test_make_land_resolves_plus_minutes_before_the_job_and_refuses_a_bad_eta(self) -> None:
        with mock.patch.object(LAND, "detach", return_value=0) as detach:
            self.assertEqual(0, LAND.main(["12", "--eta", "+5m"]))
        self.assertRegex(detach.call_args.args[0].eta, r"^(\d{4}-\d\d-\d\d )?\d\d:\d\d$")
        err = io.StringIO()
        with mock.patch.object(LAND, "detach") as detach, contextlib.redirect_stderr(err):
            self.assertEqual(2, LAND.main(["12", "--eta", "soon"]))
        detach.assert_not_called()
        self.assertIn("nothing was started", err.getvalue())


if __name__ == "__main__":
    unittest.main()
