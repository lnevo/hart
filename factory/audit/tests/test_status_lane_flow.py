"""Lane S6 of wiki/projects/code-sweep.md: a lane workflow run's own events, step by step, through the status build."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import events  # noqa: E402
import lanes  # noqa: E402
import work  # noqa: E402
import worktree_events  # noqa: E402
from test_status_job_lanes import from_events, job, projects  # noqa: E402
from test_workflows import FLOWS, HARNESS  # noqa: E402

PROJECT = "flow-test"
LANE = {"id": "S9", "title": "Flow test", "brief": "Change factory/agent/x.py.", "agentType": "process-engineer"}
PAGE = "# Flow test\n\nStatus: active (2026-12-08)\n\n## Lanes\n\n| Lane | What |\n|---|---|\n| S9 | Change x. |\n"
NOTE = re.compile(r'make note (PROJECT=\S+ LANE=\S+ ETA=\S+ TEXT="[^"]*"(?: WHAT="[^"]*")?)')
BODY = re.compile(r'The PR body starts "([^"]+)"')
FIX_SHIP = re.compile(r'make ready PR=\d+ MSG="[^"]*" BODY_FILE=<file>')
FINDING = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
HEAD = "a" * 40
FIXED = "b" * 40


class Removed(NamedTuple):
    path: str
    branch: str | None


def gh_time(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def note_argv(prompt: str) -> list[str]:
    m = NOTE.search(prompt)
    if m is None:
        raise AssertionError(f"no make note in the prompt: {prompt[:200]}")
    given = dict(word.split("=", 1) for word in shlex.split(m.group(1)))
    # why: the same argv as the Makefile's note recipe
    return [
        *("note", given["TEXT"], "--project", given["PROJECT"], "--lane", given["LANE"]),
        *("--eta", given["ETA"], "--blocker", "", f"--what={given.get('WHAT', '')}"),
    ]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneRun(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for patch in (
            # why: its review events write review rows (flow_rows.py); a bare run wrote them into the real step-timings log
            unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.dir), "HART_STEP_TIMINGS_LOG": ""}),
            unittest.mock.patch.object(lanes, "slugs", return_value=[PROJECT]),
            # why: make note runs in the lane agent's harness worktree; the test may run from the main checkout or CI
            unittest.mock.patch.object(events, "lane_worktree", return_value="wf_1-1"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.prs: list[dict[str, Any]] = []
        self.jobs: list[dict[str, Any]] = []

    def run_lane(self) -> dict[str, Any]:
        answers = {
            "build": {"pr": 41, "head": HEAD, "files": ["factory/agent/x.py"], "summary": "s", "left": ""},
            "review": {"findings": [FINDING]},
            "verify": {"verdict": "CONFIRMED", "evidence": "x.py:3"},
            "fix": {"pr": 41, "head": FIXED, "files": ["factory/agent/x.py"], "summary": "s", "left": ""},
            "re-review": {"findings": [], "head": FIXED},
        }
        args = {"project": f"wiki/projects/{PROJECT}.md", "lanes": [LANE]}
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps(args)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def note(self, prompt: str) -> None:
        self.assertEqual(0, lanes.main(note_argv(prompt)))

    def states(self, now: datetime | None = None) -> tuple[str, str]:
        evs = list(events.read(date.min, self.dir))
        found = projects(self.prs, {PROJECT: PAGE}, self.jobs, evs)
        portal = {ln.id: ln.status for ln in found[PROJECT].lanes}
        orient = {ln.id: ln.state for ln in lanes.lane_states(self.prs, evs, now).get(PROJECT, [])}
        self.assertLessEqual(set(portal), {"S8", "S9"}, "the portal shows a lane the run never named")
        return portal.get("S9", "none"), orient.get("S9", "none")

    def open_pr(self, prompt: str) -> None:
        body = BODY.search(prompt)
        if body is None:
            raise AssertionError("the build prompt names no first line for the PR body")
        self.prs = [
            {
                "number": 41,
                "title": "Flow test",
                "state": "OPEN",
                "isDraft": True,
                "headRefName": f"agent/claude/{LANE['id'].lower()}",
                "body": body.group(1) + "\n\nWhat changed.",
                "createdAt": gh_time(events.now()),
                "url": "https://example.invalid/pull/41",
            }
        ]
        self.jobs[0].update(state="review", pr=41)

    def test_the_lane_state_at_each_step_of_a_risky_lane_run(self) -> None:
        out = self.run_lane()
        calls = {c["label"]: c["prompt"] for c in out["calls"]}
        self.assertEqual(["build S9", "review S9", "verify S9", "fix S9", "re-review S9"], [*calls])
        self.assertEqual(("queued", "none"), self.states())

        self.note(calls["build S9"])
        self.assertEqual(("queued", "running"), self.states(), "a note alone is no job on the portal")
        self.jobs = [job("s9", "S9", project=PROJECT)]
        self.assertEqual(("running", "running"), self.states())

        self.open_pr(calls["build S9"])
        self.assertEqual(("review", "open"), self.states(), "make ready opened a draft PR")

        self.note(calls["review S9"])
        self.assertEqual(("review", "open"), self.states(), "review started")

        self.note(calls["fix S9"])
        ship = FIX_SHIP.search(calls["fix S9"])
        if ship is None:
            raise AssertionError("the fix prompt ships with no make ready PR=N")
        self.prs[0]["isDraft"] = False
        self.assertEqual(("review", "in review"), self.states(), "fix round shipped with make ready PR=41")

        self.note(calls["re-review S9"])
        self.assertEqual(("review", "in review"), self.states(), "second review")

        self.prs[0].update(state="MERGED", mergedAt=gh_time(events.now()))
        events.append("merge", "merged #41", pr=41, commit=FIXED, project=PROJECT, lane="S9", lane_open="")
        self.assertEqual(("merged", "merged"), self.states(), "make land merged it")

        worktree_events.record_removed(Removed("/x/.claude/worktrees/wf_1-1", "worktree-wf_1-1"))
        self.assertEqual(("merged", "merged"), self.states(), "the sweep removed the harness worktree")
        self.assertTrue(out["result"][0]["ready"])

    def test_a_build_note_with_no_pr_stops_running_when_the_reconciler_ends_it(self) -> None:
        # why: lane HK-L5: orient reads lane_truth's rule through reconcile.py's events, not the ETA alone
        calls = {c["label"]: c["prompt"] for c in self.run_lane()["calls"]}
        self.note(calls["build S9"])
        self.jobs = [job("s9", "S9", project=PROJECT)]
        self.assertEqual(("running", "running"), self.states())
        (build,) = self.read()
        due = datetime.fromisoformat(work.eta_at(build["eta"], build["at"]))
        self.assertEqual(("running", "running"), self.states(due + timedelta(minutes=1)), "ETA passed, no end event")
        events.append(
            "lane", "no PR, the worktree is gone", project=PROJECT, lane="S9", status="done", source="reconcile"
        )
        self.jobs[0].update(state="ended")
        self.assertEqual(("done", "none"), self.states())

    def test_a_merge_event_ends_a_lane_only_a_build_note_started(self) -> None:
        calls = {c["label"]: c["prompt"] for c in self.run_lane()["calls"]}
        self.note(calls["build S9"])
        events.append("merge", "merged #41", pr=41, commit=FIXED, project=PROJECT, lane="S9", lane_open="")
        (ln,) = from_events(self.read(), {PROJECT: PAGE})[PROJECT].lanes
        self.assertEqual("merged", ln.status)
        self.assertEqual("none", self.states()[1], "make orient lists lanes still open; a merged one leaves the list")

    def test_the_coordinators_planning_eta_starts_no_lane(self) -> None:
        with unittest.mock.patch.object(events, "lane_worktree", return_value=""):
            self.assertEqual(0, lanes.main(note_argv('make note PROJECT=flow-test LANE=S9 ETA=+30m TEXT="starts"')))
        self.assertEqual(("queued", "none"), self.states())
        self.assertEqual(0, lanes.main(["note", "", "--project", PROJECT, "--lane", "S9 S8", "--eta", "+30m"]))
        self.assertEqual(("queued", "none"), self.states(), "make note")

    def test_old_events_with_a_lane_id_with_a_space_draw_no_lane(self) -> None:
        # why: the real 2026-12-08 log: make wt split LANE= at a space, so the branch was cut short too
        old = [
            {"kind": "worktree", "project": PROJECT, "lane": "S1b 2", "branch": "worktree-wf_16e0d851-752-"},
            {"kind": "worktree", "project": PROJECT, "lane": "CQ-L1a cq-l1a", "branch": "agent/claude/"},
            {"kind": "worktree", "project": PROJECT, "lane": "S1b 2", "branch": "agent/claude/s1b"},
            {"kind": "worktree", "branch": "worktree-wf_16e0d851-752-", "status": "done"},
        ]
        lines = [json.dumps({"at": events.now().isoformat(), **ev}) for ev in old]
        (self.dir / f"{date.today().isoformat()}.jsonl").write_text("\n".join(lines) + "\n")
        self.assertEqual(("queued", "none"), self.states())
        self.prs = [
            {**pr, "headRefName": "agent/claude/s1b"} for pr in self.pr("Lane S9 of wiki/projects/flow-test.md")
        ]
        self.assertEqual(("review", "in review"), self.states(), "the PR's own Lane line names the lane")

    def read(self) -> list[dict[str, Any]]:
        return list(events.read(date.min, self.dir))

    def pr(self, body: str) -> list[dict[str, Any]]:
        return [
            {
                "number": 41,
                "title": "Flow test",
                "state": "OPEN",
                "headRefName": "agent/claude/s9",
                "body": body,
                "createdAt": gh_time(events.now()),
            }
        ]

    def test_a_note_for_a_lane_id_with_a_space_is_refused(self) -> None:
        argv = note_argv('make note PROJECT=flow-test LANE=S9 ETA=+5m TEXT="build started"')
        argv[argv.index("--lane") + 1] = "S1b 2"
        self.assertEqual(2, lanes.main(argv))
        self.assertEqual([], list(events.read(date.min, self.dir)))

    def test_an_old_event_with_a_lane_id_with_a_space_is_no_lane(self) -> None:
        old = {"at": events.now().isoformat(), "kind": "note", "project": PROJECT, "lane": "S1b 2", "eta": "23:00"}
        (self.dir / f"{date.today().isoformat()}.jsonl").write_text(json.dumps(old) + "\n")
        self.assertEqual(("queued", "none"), self.states())


if __name__ == "__main__":
    unittest.main()
