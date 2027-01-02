"""One record per job: factory/repo/job_record.py, and its writers (archive/history/wiki/projects/rerail.md, W3a)."""

from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/repo", "factory")
import job_record as jr  # noqa: E402
import ship_locks  # noqa: E402

_spec = importlib.util.spec_from_file_location("hart_ship_for_jobs", ROOT / "factory/ship.py")
assert _spec and _spec.loader
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)
MERGE = SHIP.ship_merge

LANE = ("rerail", "W3a")
PRELUDE = f"import os, sys\nsys.path.insert(0, {str(ROOT / 'factory/repo')!r})\nimport job_record as jr\n"
QUIET_GIT = ("-c", "user.email=t@example.com", "-c", "user.name=t")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *QUIET_GIT, *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


class JobCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.jobs = self.root / "home/jobs"
        env = {
            "HOME": str(self.root / "home"),
            "HART_JOBS_DIR": str(self.jobs),
            "HART_SESSIONS_DIR": str(self.root / "sessions"),
            "HART_EVENTS_DIR": "off",
            "HART_STEP_TIMINGS_LOG": "",
            "HART_LAND_LOGS": str(self.root / "land"),
            "CLAUDE_PID": "77",
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(os.chdir, os.getcwd())
        (self.root / "sessions").mkdir()
        (self.root / "sessions/77.json").write_text(json.dumps({"pid": 77, "sessionId": "s-1", "name": "lead"}))

    def put(self, ident: str, values: dict) -> None:
        with jr.locked():
            jr.save((jr.load(ident) or {}) | values)

    def merge(self, ident: str) -> None:
        self.put(ident, jr.finish({}, "merged", jr.now()))

    def one(self) -> dict:
        jobs, bad = jr.read_all()
        self.assertEqual((len(jobs), bad), (1, []))
        return jobs[0]

    def repo(self) -> Path:
        main, bare = self.root / "main", self.root / "origin.git"
        git(self.root, "init", "-q", "--bare", "-b", "main", str(bare))
        git(self.root, "clone", "-q", str(bare), str(main))
        (main / "a.txt").write_text("one\n")
        git(main, "add", "a.txt")
        git(main, "commit", "-qm", "base")
        git(main, "push", "-q", "origin", "HEAD:main")
        return main

    def tree(self, main: Path, name: str, branch: str) -> Path:
        path = main / ".claude/worktrees" / name
        git(main, "worktree", "add", "-q", "-b", branch, str(path), "origin/main")
        (path / "tool.py").write_text("a = 1\nb = 2\n")
        git(path, "add", "tool.py")
        git(path, "commit", "-qm", "work")
        return path

    def ready(self, tree: Path, number: int = 9, body: str = "text", branch: str = "agent/claude/topic") -> None:
        jr.ready(tree, jr.Shipped(number, branch, "PR title", body, "origin/main", ["tool.py"]))

    def warnings(self, act) -> list[str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            act()
        return err.getvalue().splitlines()


class Store(JobCase):
    def children(self, code: str, count: int) -> None:
        procs = [subprocess.Popen([sys.executable, "-c", PRELUDE + code, str(n)]) for n in range(count)]
        self.assertEqual([p.wait(60) for p in procs], [0] * count)

    def test_many_processes_on_one_job_lose_no_change(self) -> None:
        jr.start("b", LANE)
        self.children(
            "for _ in range(20):\n with jr.locked():\n  j = jr.load('rerail--w3a'); jr.save(j | {'size': j['size'] + 1})",
            8,
        )
        self.assertEqual(self.one()["size"], 160)

    def test_many_processes_on_many_jobs_lose_no_job(self) -> None:
        self.children("jr.start('b' + sys.argv[1], ('p', 'L' + sys.argv[1]))", 10)
        self.assertEqual({j["lane"] for j in jr.read_all()[0]}, {f"L{n}" for n in range(10)})

    def test_a_killed_writer_leaves_the_old_file_and_no_lock(self) -> None:
        jr.start("b", LANE)
        old = (self.jobs / "rerail--w3a.json").read_bytes()
        kill = "os.replace = lambda *a: os.kill(os.getpid(), 9)\njr.start('b', title='new', who={'name': 'x'})"
        self.assertEqual(subprocess.run([sys.executable, "-c", PRELUDE + kill]).returncode, -9)
        self.assertEqual((self.jobs / "rerail--w3a.json").read_bytes(), old)
        self.put("rerail--w3a", {"size": 6})
        self.assertEqual(self.one()["size"], 6)

    def test_every_writer_looks_its_job_up_inside_the_lock(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        real, free = jr.read_all, []

        def look() -> tuple[list, list]:
            with open(self.jobs / ".lock", "w") as mine:
                try:
                    fcntl.flock(mine, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    free.append(True)
                except BlockingIOError:
                    free.append(False)
            return real()

        self.jobs.mkdir(parents=True)
        os.chdir(tree)
        writers = {
            "start": lambda: jr.start("agent/claude/topic", LANE),
            "block": lambda: jr.block("x", "ci"),
            "ready": lambda: self.ready(tree),
            "from_github": lambda: jr.from_github([]),
            "end": lambda: jr.end("agent/claude/topic"),
        }
        for name, act in writers.items():
            with self.subTest(name), mock.patch.object(jr, "read_all", look):
                free.clear()
                self.assertEqual(self.warnings(act), [])
                self.assertEqual(free, [False])


class Life(JobCase):
    def test_a_second_pr_of_a_lane_gets_its_own_record(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        self.ready(tree, 8, "Lane: W3a of rerail", "agent/claude/first")
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {"rerail--w3a": 8, "rerail--w3a.2": 9})

    def states(self) -> dict[str, tuple]:
        return {j["id"]: (j["state"], j["pr"]) for j in jr.read_all()[0]}

    def test_ready_deletes_no_record_of_another_lane(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        jr.start("topic", ("p", "x"))
        jr.start("", ("p", "y"))
        self.ready(tree, 9, "Lane: y of p")
        self.assertEqual(self.states(), {"p--x": ("running", 0), "p--y": ("review", 9)})

    def test_the_sync_ends_nothing_when_the_worktrees_or_their_times_are_unknown(self) -> None:
        main = self.repo()
        self.tree(main, "topic", "agent/claude/topic")
        jr.start("agent/claude/topic")
        long_ago = (jr.now() - timedelta(hours=5)).isoformat()
        jr.write(self.one() | {"due": long_ago, "updated": long_ago})
        with mock.patch.object(ship_locks, "newest", side_effect=TimeoutError("out of time")):
            jr.end_stale(main)
        with mock.patch.object(jr, "git", return_value=""):
            jr.end_stale(main)
        self.assertEqual(
            self.warnings(lambda: jr.end_stale(self.root / "none"))[0][:36], "warning: the job record was not writ"
        )
        self.assertEqual(self.one()["state"], "running")

    def test_a_forks_pr_changes_no_job(self) -> None:
        jr.start("", LANE)
        before, late = self.one(), (jr.now() + timedelta(hours=1)).isoformat()
        named = {"number": 5, "state": "CLOSED", "headRefName": "x", "body": "Lane: W3a of rerail", "createdAt": late}
        jr.from_github([named | {"isCrossRepository": True}])
        self.assertEqual(self.one(), before)
        jr.from_github([named | {"isCrossRepository": False}])
        self.assertEqual(self.one()["state"], "closed")


class Condition(JobCase):
    def test_lost_and_no_lander(self) -> None:
        jr.start("worktree-agent-x")
        job, at = self.one(), jr.now()
        dead = {"other"}
        cases = [
            (job, {"s-1"}, (), ""),
            (job, None, (), ""),
            (job, dead, ("agent-x",), ""),
            (job, dead, (), "lost"),
            (job | {"pr": 4}, dead, (), "no lander"),
            (job | {"state": "merged"}, dead, (), ""),
        ]
        for row, live, trees, want in cases:
            self.assertEqual(jr.condition(row, live, trees, at), want)

    def test_a_tree_the_sweep_moved_aside_is_no_live_worktree(self) -> None:
        main = self.repo()
        self.tree(main, "live", "agent/claude/topic")
        gone, spot = self.tree(main, "gone", "agent/claude/held"), Path.home() / ship_locks.HELD / "gone-1"
        spot.mkdir(parents=True)
        git(main, "worktree", "move", str(gone), str(spot / "tree"))
        shutil.rmtree(self.tree(main, "deleted", "agent/claude/deleted"))
        self.assertEqual(jr.worktrees(main), {"main", "live", "agent/claude/topic"})
        with mock.patch.object(jr, "git", return_value=""):
            self.assertEqual(jr.worktrees(main), set())

    def test_a_cloud_job_is_lost_by_age_and_never_once_it_has_a_pr(self) -> None:
        jr.start("", LANE, who={"agent": "cloud"})
        job, late = self.one(), jr.now() + timedelta(hours=13)
        self.assertEqual(jr.condition(job, set(), (), jr.now()), "")
        self.assertEqual(jr.condition(job, set(), (), late), "lost")
        self.assertEqual(jr.condition(job | {"pr": 4}, set(), (), late), "")


class NothingStops(JobCase):
    def setUp(self) -> None:
        super().setUp()
        (self.root / "file").write_text("")
        os.environ["HART_JOBS_DIR"] = str(self.root / "file/jobs")

    def test_wt_prints_the_path_with_one_warning(self) -> None:
        os.chdir(self.repo())
        lines = self.warnings(
            lambda: self.assertEqual(SHIP.main(["wt", "topic", "--lane", "W3a", "--project", "p"]), 0)
        )
        self.assertTrue((self.root / "main/.claude/worktrees/topic/a.txt").is_file())
        self.assertEqual([ln.split(" (")[0] for ln in lines], ["warning: the job record was not written"])

    def test_ready_and_land_wait_end_as_before_with_one_warning(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        text = SHIP.Text("t", "Lane: W3a of rerail", False, [], "", lambda _: False, [])
        steps = dict.fromkeys(("change_files", "format_python", "stage", "merge_up", "checks", "push"))
        fakes = {name: mock.Mock() for name in steps}
        fakes |= {
            "begin": mock.Mock(return_value=SHIP.Start("agent/claude/topic", {}, text, "m", [])),
            "gate": mock.Mock(return_value=(True, [])),
            "open_or_update": mock.Mock(return_value=(9, "url")),
        }
        args = mock.Mock(body_file="")
        with mock.patch.multiple(SHIP, **fakes):
            lines = self.warnings(lambda: SHIP.ship_steps(tree, args))
        self.assertEqual([ln.split(" (")[0] for ln in lines], ["warning: the job record was not written"])

    def test_land_wait_wt_rm_and_the_sweep_go_on_whatever_the_record_raises(self) -> None:
        main = self.repo()
        for name in ("topic", "idle"):
            self.tree(main, name, f"agent/claude/{name}")
        os.chdir(main)
        pr = {"number": 5, "state": "MERGED", "headRefName": "x", "body": "", "isCrossRepository": False}
        fakes: dict = {name: lambda *args: "" for name in ("open_pr", "process_in")}
        fakes["merged_at"] = lambda *args: "2026-12-01T00:00:00Z"
        merge: dict = {
            "await_merge": mock.Mock(return_value=(pr, 0, "")),
            "watch_main": mock.Mock(return_value=(5, {})),
            "ship_rows": mock.Mock(),
        }
        with (
            mock.patch.object(jr, "locked", side_effect=RuntimeError("anything")),
            mock.patch.multiple(SHIP.ship_tidy, **fakes),
            mock.patch.multiple(MERGE, **merge),
        ):
            for argv in (["rm", "topic"], ["sweep"]):
                lines = self.warnings(lambda a=argv: self.assertEqual(SHIP.main(a), 0))
                self.assertIn("warning: the job record was not written (RuntimeError: anything)", lines)
            lines = self.warnings(lambda: MERGE.land_wait(self.root, 5))
        self.assertIn("warning: the job record was not written (RuntimeError: anything)", lines)
        merge["watch_main"].assert_called_once()
        self.assertEqual(list((main / ".claude/worktrees").iterdir()), [])

    def test_the_command_warns_and_exits_0(self) -> None:
        argv = ["start", "--project", "p", "--lane", "L", "--what", "w", "--where", "windows"]
        self.assertEqual(len(self.warnings(lambda: self.assertEqual(jr.main(argv), 0))), 1)


if __name__ == "__main__":
    unittest.main()
