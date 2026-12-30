"""One record per job: factory/repo/job_record.py, its writers and the Agent hook (wiki/projects/rerail.md, W3a)."""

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

AGENT = "a" + "0123456789abcdef"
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

    def test_bad_files_are_skipped_and_named_and_a_writer_puts_one_aside(self) -> None:
        jr.start("good")
        good = json.loads((self.jobs / "good.json").read_text())
        cases = {"cut": "{", "list": "[]", "stranger": "{}", "bytes": "\udcff", "pr": json.dumps(good | {"id": "pr", "pr": "x"}),
                 "time": json.dumps(good | {"id": "time", "due": "soon"}), "deep": "[" * 100_000,
                 "early": json.dumps(good | {"id": "early", "due": "0001-01-01T00:00:00+23:00"}),
                 "why": json.dumps(good | {"id": "why", "blocked_on": {"why": "x"}}),
                 "kind": json.dumps(good | {"id": "kind", "kind": "other"}),
                 "who": json.dumps(good | {"id": "who", "who": {"session": ["s-1"]}}),
                 "end": json.dumps(good | {"id": "end", "state": "ended", "ended": "soon"})}  # fmt: skip
        for name, text in cases.items():
            (self.jobs / f"{name}.json").write_text(text, errors="surrogateescape")
        os.mkfifo(self.jobs / "pipe.json")
        jobs, bad = jr.read_all()
        self.assertEqual([j["id"] for j in jobs], ["good"])
        self.assertEqual([b.split(":")[0] for b in bad], sorted(f"{n}.json" for n in cases))
        jr.start("cut")
        self.assertEqual((self.jobs / "cut.bad").read_text(), "{")
        for name in ("deep", "early"):
            self.assertEqual(self.warnings(lambda n=name: jr.start(n)), [])
        self.assertIn("cut", [j["id"] for j in jr.read_all()[0]])

    def test_a_bad_record_does_not_keep_github_from_ending_the_others(self) -> None:
        jr.start("agent/claude/good")
        late = (jr.now() + timedelta(hours=1)).isoformat()
        bad = self.one() | {"id": "z", "branch": "agent/claude/z", "kind": "other"}
        (self.jobs / "z.json").write_text(json.dumps(bad))
        facts = {"state": "MERGED", "body": "", "createdAt": late, "mergedAt": late}
        prs = [facts | {"number": n, "headRefName": f"agent/claude/{b}"} for n, b in ((5, "good"), (6, "z"))]
        self.assertEqual(self.warnings(lambda: jr.from_github(prs)), [])
        self.assertEqual(jr.read(self.jobs / "good.json")["state"], "merged")

    def test_a_lock_that_never_frees_is_one_warning(self) -> None:
        self.jobs.mkdir(parents=True)
        with open(self.jobs / ".lock", "w") as held, mock.patch.object(jr, "LOCK_WAIT", 0.05):
            jr.fcntl.flock(held, jr.fcntl.LOCK_EX)
            (line,) = self.warnings(lambda: jr.start("b"))
        self.assertIn("stayed locked", line)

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

    def test_different_names_never_share_an_id(self) -> None:
        names = [("", "", "agent/claude/a/b"), ("", "", "agent/claude/a-b"), ("a", "b", ""), ("", "", "agent/claude/a--b"),
                 ("a--b", "c", ""), ("a", "b--c", ""), ("", "", "x" * 121), ("", "", "x" * 122)]  # fmt: skip
        ids = [jr.job_id(*n) for n in names]
        self.assertEqual(len(set(ids)), len(names), ids)
        self.assertEqual((ids[1], ids[2]), ("a-b", "a--b"))
        self.assertEqual(jr.job_id("rerail", "W3a", ""), jr.job_id("Rerail", "w3a", ""))
        for same in ("worktree-agent-x", "agent/claude/agent-x"):
            self.assertEqual(jr.job_id("", "", same), "agent-x")


class Life(JobCase):
    def test_a_launch_records_the_job_and_a_second_launch_keeps_its_start(self) -> None:
        jr.start("agent/claude/topic", LANE, "one  record")
        job = self.one()
        self.assertEqual(tuple(job), tuple(jr.BLANK))
        self.assertEqual((job["id"], job["title"], job["state"]), ("rerail--w3a", "one record", "running"))
        self.assertEqual(job["who"], {"session": "s-1", "name": "lead"})
        self.assertEqual(jr.local(job["due"]) - jr.local(job["started"]), timedelta(minutes=60))
        self.put(job["id"], {"started": "2026-12-01T00:00:00-05:00"})
        jr.start("worktree-agent-x", LANE, "other", {"agent": "fixer"})
        again = self.one()
        self.assertEqual((again["title"], again["started"][:10]), ("one record", "2026-12-01"))
        self.assertEqual((again["branch"], again["who"]["agent"]), ("worktree-agent-x", "fixer"))

    def test_a_branch_rename_keeps_the_link_and_the_lane_line_fills_the_lane(self) -> None:
        tree = self.tree(self.repo(), f"agent-{AGENT}", f"worktree-agent-{AGENT}")
        for renamed in (f"agent/claude/agent-{AGENT}", "agent/claude/other-words"):
            with self.subTest(renamed=renamed):
                jr.start(f"worktree-agent-{AGENT}", title="t")
                self.ready(tree, body="Lane: W3a of rerail\n\ntext", branch=renamed)
                job = self.one()
                self.assertEqual((job["branch"], job["pr"], job["state"]), (renamed, 9, "review"))
                self.assertEqual((job["project"], job["lane"], job["kind"], job["size"]), (*LANE, "process", 2))
                self.assertEqual(job["title"], "t")
                (self.jobs / f"{job['id']}.json").unlink()

    def test_ready_leaves_one_record_when_the_lane_and_the_branch_each_had_one(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        jr.start("agent/claude/topic")
        jr.start("", LANE)
        self.ready(tree, body="Lane: W3a of rerail")
        self.assertEqual((self.one()["id"], self.one()["pr"]), ("rerail--w3a", 9))

    def test_a_lane_typed_with_and_without_a_capital_is_one_job_at_ready(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        jr.start("", ("rerail", "w3a"))
        self.put("second", self.one() | {"id": "second", "lane": "W3a", "branch": "agent/claude/topic"})
        self.ready(tree, body="Lane: W3a of rerail")
        self.assertEqual(self.one()["pr"], 9)

    def test_a_lane_launched_with_and_without_a_capital_is_one_job(self) -> None:
        jr.start("agent/claude/first", ("rerail", "W3a"))
        jr.start("agent/claude/second", ("Rerail", "w3a"))
        self.assertEqual(self.one()["branch"], "agent/claude/second")

    def test_a_project_typed_with_and_without_a_capital_is_one_job_at_ready(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        jr.start("", ("Rerail", "W3a"))
        self.put("second", self.one() | {"id": "second", "project": "rerail", "branch": "agent/claude/topic"})
        self.ready(tree, body="Lane: W3a of rerail")
        self.assertEqual(self.one()["pr"], 9)

    def test_a_pr_that_names_another_lane_does_not_end_the_job_of_its_branch(self) -> None:
        jr.start("agent/claude/topic", LANE)
        late = (jr.now() + timedelta(hours=1)).isoformat()
        facts = {"number": 5, "state": "CLOSED", "headRefName": "agent/claude/topic", "createdAt": late}
        jr.from_github([facts | {"body": "Lane: W2 of rerail"}])
        self.assertEqual((self.one()["state"], self.one()["pr"]), ("running", 0))
        jr.from_github([facts | {"body": "Lane: w3A of Rerail"}])
        self.assertEqual((self.one()["state"], self.one()["pr"]), ("closed", 5))

    def test_a_pr_is_read_as_the_portal_reads_it(self) -> None:
        late = (jr.now() + timedelta(hours=1)).isoformat()
        facts = {"number": 5, "state": "CLOSED", "headRefName": "agent/claude/topic", "createdAt": late}
        jr.start("agent/claude/topic", ("rerail", "W3"))
        jr.from_github([facts | {"body": "Lane: rerail W2"}])
        self.assertEqual((self.one()["state"], self.one()["pr"]), ("running", 0))
        jr.start("", ("rerail", "W2"))
        jr.from_github([facts | {"body": "Lane: rerail W2"}])
        self.assertEqual(self.states(), {"rerail--w3": ("running", 0), "rerail--w2": ("closed", 5)})

    def test_a_second_pr_of_a_lane_gets_its_own_record(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        self.ready(tree, 8, "Lane: W3a of rerail", "agent/claude/first")
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {"rerail--w3a": 8, "rerail--w3a.2": 9})

    def states(self) -> dict[str, tuple]:
        return {j["id"]: (j["state"], j["pr"]) for j in jr.read_all()[0]}

    def test_a_lane_started_again_while_its_pr_is_open_keeps_both_jobs_apart(self) -> None:
        jr.start("agent/claude/first", LANE)
        self.put("rerail--w3a", {"pr": 8, "state": "review"})
        jr.start("agent/claude/second", LANE)
        self.assertEqual(self.states(), {"rerail--w3a": ("review", 8), "rerail--w3a.2": ("running", 0)})
        late = (jr.now() + timedelta(hours=1)).isoformat()
        merged = {"number": 8, "state": "MERGED", "headRefName": "agent/claude/first", "body": "Lane: W3a of rerail"}
        for facts in (merged, merged | {"createdAt": late}):
            jr.from_github([facts])
            self.assertEqual(self.states(), {"rerail--w3a": ("merged", 8), "rerail--w3a.2": ("running", 0)})
        jr.from_github([merged | {"number": 7, "createdAt": late}])
        self.assertEqual(self.states()["rerail--w3a.2"], ("running", 0), "a PR of the lane on another branch")

    def test_ready_ends_no_other_worktrees_job_and_a_pr_keeps_its_record(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        self.ready(tree, 9, "Lane: W3a of rerail")
        jr.start("agent/claude/other", LANE)
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.assertEqual(self.states(), {"rerail--w3a": ("review", 9), "rerail--w3a.2": ("running", 0)})

    def test_a_late_ready_of_a_merged_pr_leaves_the_lanes_next_job_alone(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.merge("rerail--w3a")
        jr.start("agent/claude/other", LANE)
        before = jr.read_all()
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.assertEqual(jr.read_all(), before)

    def test_ready_deletes_no_record_of_another_lane(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        jr.start("topic", ("p", "x"))
        jr.start("", ("p", "y"))
        self.ready(tree, 9, "Lane: y of p")
        self.assertEqual(self.states(), {"p--x": ("running", 0), "p--y": ("review", 9)})

    def test_a_removed_worktree_ends_no_job_that_has_a_pr_by_now(self) -> None:
        jr.start("agent/claude/topic", LANE)
        self.put("rerail--w3a", {"pr": 8, "state": "review"})
        jr.end("agent/claude/topic", "topic")
        self.assertEqual(self.states(), {"rerail--w3a": ("review", 8)})

    def test_two_runs_that_end_in_one_second_are_both_kept(self) -> None:
        at = jr.now()
        with mock.patch.object(jr, "now", return_value=at):
            for branch, ident in (("one", "rerail--w3a"), ("two", "rerail--w3a.2"), ("three", "rerail--w3a.3")):
                jr.start(branch, LANE)
                self.merge(ident)
            jr.start("four", LANE)
        self.assertEqual(sorted(j["branch"] for j in jr.read_all()[0]), ["four", "one", "three", "two"])

    def test_a_late_start_of_an_ended_branch_writes_nothing(self) -> None:
        jr.start("worktree-agent-x")
        self.put("agent-x", {"project": "rerail", "lane": "W3a", "pr": 8})
        self.merge("agent-x")
        jr.start("worktree-agent-x", LANE, restart=False)
        self.assertEqual(self.states(), {"agent-x": ("merged", 8)})

    def test_blocked_marks_the_job_in_review_or_the_newer_run_beside_it(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        os.chdir(tree)
        self.ready(tree, 9, "Lane: W3a of rerail")
        jr.block("checks", "ci")
        self.assertEqual((self.one()["pr"], self.one()["blocked_on"]["kind"]), (9, "ci"))
        jr.block("", "ci")
        jr.start("agent/claude/topic", LANE)
        jr.block("a look", "owner")
        self.assertEqual(
            {j["id"]: bool(j["blocked_on"]) for j in jr.read_all()[0]}, {"rerail--w3a": False, "rerail--w3a.2": True}
        )

    def test_clearing_a_block_with_no_record_writes_none(self) -> None:
        os.chdir(self.tree(self.repo(), "topic", "agent/claude/topic"))
        self.assertEqual(self.command("blocked", "--why="), 0)
        self.assertEqual(jr.read_all(), ([], []))

    def test_the_sync_writes_a_merge_from_the_saved_pr_list_and_nothing_without_one(self) -> None:
        jr.start("b")
        at = (jr.now() + timedelta(minutes=1)).isoformat()
        merged = {"number": 5, "state": "MERGED", "headRefName": "b", "createdAt": at, "mergedAt": at}
        for found, state in ((None, "running"), ([merged], "merged")):
            with mock.patch.object(jr, "pr_facts", return_value=found), mock.patch.object(jr, "end_stale"):
                self.assertEqual(self.warnings(jr.sync), [])
            self.assertEqual(self.one()["state"], state)

    def test_wt_refuses_a_project_or_lane_that_is_no_plain_id(self) -> None:
        main = self.repo()
        os.chdir(main)
        for number, (project, lane) in enumerate((("a b", "W1"), ("rerail", "W1;x"), ("rerail", ""))):
            argv = ["wt", f"t{number}", "--project", project, "--lane", lane]
            self.assertIn("plain ids", self.warnings(lambda a=argv: self.assertEqual(SHIP.main(a), 1))[0])
        self.assertFalse((main / ".claude/worktrees").exists())
        self.warnings(
            lambda: self.assertEqual(
                SHIP.main(["wt", "ok", "--project", "wiki/projects/rerail.md", "--lane", "W3a"]), 0
            )
        )
        self.assertEqual((self.one()["project"], self.one()["lane"]), LANE)

    def test_land_wait_ends_the_job_merged_or_closed(self) -> None:
        for state, want in (("MERGED", "merged"), ("CLOSED", "closed")):
            with self.subTest(state=state):
                jr.start("agent/claude/topic", ("p", want))
                self.put(f"p--{want}", {"pr": 5})
                pr = {"number": 5, "state": state, "headRefName": "agent/claude/topic", "isCrossRepository": False}
                with (
                    mock.patch.object(MERGE, "await_merge", return_value=(pr, int(state == "CLOSED"), "why")),
                    mock.patch.multiple(MERGE, watch_main=mock.Mock(return_value=(5, {})), ship_rows=mock.Mock()),
                ):
                    self.warnings(lambda: MERGE.land_wait(self.root, 5))
                job = jr.read(self.jobs / f"p--{want}.json")
                self.assertEqual((job["state"], bool(job["ended"])), (want, True))

    def test_wt_rm_and_the_sweep_end_the_jobs_of_removed_worktrees_with_no_pr(self) -> None:
        main = self.repo()
        for name in ("topic", "idle", "kept", "shipped"):
            self.tree(main, name, f"agent/claude/{name}")
            jr.start(f"agent/claude/{name}")
        self.put("shipped", {"pr": 4})
        os.chdir(main)
        fakes: dict = {
            "open_pr": lambda *args: "",
            "process_in": lambda path, *args: "a process uses it" if path.name == "kept" else "",
            "merged_at": lambda main, tree, fetch: "2026-12-01T00:00:00Z",
        }
        with mock.patch.multiple(SHIP.ship_tidy, **fakes):
            self.warnings(lambda: self.assertEqual(SHIP.main(["rm", "topic"]), 0))
            self.warnings(lambda: self.assertEqual(SHIP.main(["sweep"]), 0))
        self.assertEqual([p.name for p in (main / ".claude/worktrees").iterdir()], ["kept"])
        states = {j["id"]: j["state"] for j in jr.read_all()[0]}
        self.assertEqual(states, {"topic": "ended", "idle": "ended", "kept": "running", "shipped": "running"})

    def test_the_sync_ends_past_due_jobs_whose_worktree_is_gone_or_idle(self) -> None:
        main, cloud = self.repo(), {"agent": "cloud"}
        for name in ("review", "busy", "early", "asked", "shipped"):
            git(self.tree(main, name, f"agent/claude/{name}"), "checkout", "-q", "--detach")
        for name in ("review", "busy", "early", "asked", "shipped", "gone", "new", "lane"):
            jr.start(f"agent/claude/{name}", ("plan", "L1") if name == "lane" else ("", ""))
        jr.start("", LANE, who=cloud)
        long_ago = (jr.now() - timedelta(hours=5)).isoformat()
        for name in ("review", "busy", "asked", "shipped", "gone", "rerail--w3a", "plan--l1"):
            self.put(name, {"due": long_ago})
        self.put("early", {"due": (jr.now() - timedelta(hours=1)).isoformat()})
        self.put("asked", {"blocked_on": {"why": "colour", "kind": "owner"}})
        self.put("shipped", {"pr": 4, "state": "review"})
        for job in jr.read_all()[0]:
            jr.write(job | {"updated": long_ago})
        old = jr.now().timestamp() - 4 * 3600

        def newest(path: Path, _gitdir: Path, _deadline: float) -> float:
            return old if path.name != "busy" else jr.now().timestamp()

        with mock.patch.object(ship_locks, "newest", side_effect=newest):
            jr.end_stale(main)
        ended = {j["id"] for j in jr.read_all()[0] if j["state"] == "ended"}
        self.assertEqual(ended, {"review", "gone"})

    def test_a_job_just_unblocked_or_live_in_another_folder_is_not_ended(self) -> None:
        main, at = self.repo(), jr.now()
        jr.start("agent/claude/topic")
        job = self.one() | {"due": (at - timedelta(hours=5)).isoformat()}
        with mock.patch.object(jr, "idle", side_effect=lambda place, _at: place.name == "topic"):
            places = {"agent/claude/topic": main / "live", "topic": main / "topic"}
            stale = job | {"updated": (at - timedelta(hours=5)).isoformat()}
            self.assertFalse(jr.over(job, {}, at))
            self.assertTrue(jr.over(stale, {}, at))
            self.assertFalse(jr.over(stale, places, at))
            self.assertTrue(jr.over(stale, {"topic": main / "topic"}, at))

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

    def test_a_new_run_of_an_ended_job_keeps_the_old_times(self) -> None:
        jr.start("agent/claude/topic", LANE)
        self.merge("rerail--w3a")
        jr.start("agent/claude/again", LANE)
        states: dict = {j["id"].partition(".")[0]: [] for j in jr.read_all()[0]}
        for j in jr.read_all()[0]:
            states[j["id"].partition(".")[0]].append((j["state"], j["branch"]))
        want = [("merged", "agent/claude/topic"), ("running", "agent/claude/again")]
        self.assertEqual({k: sorted(v) for k, v in states.items()}, {"rerail--w3a": want})

    def test_blocked_is_set_in_the_worktree_and_ready_clears_it(self) -> None:
        main = self.repo()
        tree = self.tree(main, "topic", "agent/claude/topic")
        os.chdir(main)
        self.assertEqual(self.command("blocked", "--why", "x", "--kind", "ci"), 2)
        os.chdir(tree)
        self.assertEqual(self.command("blocked", "--why", "a look", "--kind", "owner"), 0)
        self.assertEqual(self.one()["blocked_on"], {"why": "a look", "kind": "owner"})
        self.ready(tree)
        self.assertEqual(self.one()["blocked_on"], {})

    def command(self, *args: str) -> int:
        with contextlib.redirect_stderr(io.StringIO()):
            return jr.main(list(args))

    def test_a_dispatched_job_gets_its_pr_and_end_from_github(self) -> None:
        self.assertEqual(
            self.command("start", "--project", "rerail", "--lane", "W5b", "--what", "w", "--where", "cloud"), 0
        )
        self.assertEqual(
            self.command("start", "--project", "a b", "--lane", "W5b", "--what", "w", "--where", "cloud"), 2
        )
        self.assertEqual(self.one()["who"]["agent"], "cloud")
        start = jr.local(self.one()["started"])
        base = {"headRefName": "agent/cloud/x", "body": "Lane: W5b of rerail", "additions": 60, "deletions": 1}
        old = base | {"number": 3, "state": "MERGED", "createdAt": (start - timedelta(days=1)).isoformat()}
        jr.from_github([old])
        self.assertEqual(self.one()["state"], "running")
        opened = base | {"number": 7, "state": "OPEN", "createdAt": (start + timedelta(hours=1)).isoformat()}
        jr.from_github([old, opened])
        job = self.one()
        self.assertEqual((job["pr"], job["state"], job["size"], job["branch"]), (7, "review", 61, "agent/cloud/x"))
        self.assertEqual(jr.local(job["due"]), start + timedelta(hours=1, minutes=12))
        merged = (start + timedelta(hours=2)).isoformat()
        jr.from_github([opened | {"state": "MERGED", "mergedAt": merged}])
        self.assertEqual((self.one()["state"], jr.local(self.one()["ended"])), ("merged", jr.local(merged)))

    def test_a_forks_pr_changes_no_job(self) -> None:
        jr.start("", LANE)
        before, late = self.one(), (jr.now() + timedelta(hours=1)).isoformat()
        named = {"number": 5, "state": "CLOSED", "headRefName": "x", "body": "Lane: W3a of rerail", "createdAt": late}
        jr.from_github([named | {"isCrossRepository": True}])
        self.assertEqual(self.one(), before)
        jr.from_github([named | {"isCrossRepository": False}])
        self.assertEqual(self.one()["state"], "closed")

    def test_kind_and_lane_line(self) -> None:
        self.assertEqual(jr.kind_of(["wiki/a.md", "www/x.js"]), "site")
        self.assertEqual([jr.kind_of(p) for p in (["docs/a.csv"], ["ops/a.py"], [])], ["docs", "railroad", ""])
        for text in (
            "Lane: W3a of rerail\nx",
            "# Brief\n\nLane: W3a of wiki/projects/rerail.md",
            "Lane W3a of rerail.",
        ):
            self.assertEqual(jr.lane_of(text), LANE, text)
        for text in (
            "",
            "x\nLane W3a of the yard",
            "no Lane: W3a of rerail",
            "Lane: W3a",
            "Lane: W3a of rerail landed it.",
        ):
            self.assertEqual(jr.lane_of(text), ("", ""), text)


class Queue(JobCase):
    def run_it(self, *args: str, code: int = 0) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(jr.main(list(args)), code, out.getvalue())
        return out.getvalue()

    def add(self, what: str, *more: str) -> str:
        return self.run_it("add", "--what", what, *more).split()[0]

    def line(self) -> list[str]:
        return [j["id"] for j in jr.waiting(jr.records()[0])]

    def all(self) -> dict[str, str]:
        jobs, bad = jr.records()
        self.assertEqual(bad, [])
        return {j["id"]: j["state"] for j in jobs}

    def test_waiting_jobs_are_added_moved_and_closed_in_order_and_no_reader_sees_them(self) -> None:
        self.assertEqual(
            [self.add("First job"), self.add("Second job"), self.add("Now", "--at", "1")], self.line()[1:] + ["now"]
        )
        self.run_it("move", "--job", "second-job", "--at", "1")
        self.assertEqual(self.line(), ["second-job", "now", "first-job"])
        self.assertEqual(self.run_it("close", "--job", "now"), "now closed\n")
        self.assertEqual(self.line(), ["second-job", "first-job"])
        self.assertEqual(self.add("Now"), "now.2")
        self.assertEqual(jr.read_all(), ([], []))
        for args in (("move", "--job", "now", "--at", "1"), ("close", "--job", "none"), ("close", "--job", "../x")):
            self.run_it(*args, code=2)
        jr.start("agent/claude/first-job")
        self.assertEqual(self.all()["first-job.2"], "running", "a branch of the same name is another job")
        self.assertEqual(self.line(), ["second-job", "first-job", "now.2"])

    def test_a_remote_job_with_no_pr_is_closed_but_not_moved(self) -> None:
        for ident, agent, pr in (("far", "windows", 0), ("shipped", "cloud", 5), ("here", "", 0)):
            with jr.locked():
                jr.save(jr.BLANK | {"id": ident, "who": {"agent": agent} if agent else {}, "pr": pr} | jr.begun())
        for args in (("move", "--job", "far", "--at", "1"), ("close", "--job", "shipped"), ("close", "--job", "here")):
            self.assertIn("is not waiting: running", self.run_it(*args, code=2))
        self.assertEqual(self.run_it("close", "--job", "far"), "far closed\n")
        self.assertEqual(self.all(), {"far": "ended", "shipped": "running", "here": "running"})

    def test_show_lists_the_waiting_jobs_after_the_running_ones(self) -> None:
        self.add("Wait", "--next", "read the log", "--to", "tool-fixer", "--remote", "12")
        jr.start("agent/claude/busy", title="Busy")
        with (
            mock.patch.object(jr, "worktrees", return_value={"busy"}),
            mock.patch.object(jr.session_registry, "running_sessions", return_value={"s-1": 1}),
        ):
            with mock.patch.object(jr, "pr_facts", return_value=None):
                busy, wait, total, old = self.run_it("show").splitlines()
            late = (jr.now() + timedelta(minutes=1)).isoformat()
            pr = {"number": 5, "state": "OPEN", "isDraft": True, "headRefName": "agent/claude/busy", "createdAt": late}
            with mock.patch.object(jr, "pr_facts", return_value=[pr]):
                self.assertIn("(PR 5 draft)", self.run_it("show"))
            with mock.patch.object(jr, "pr_facts", return_value=[pr | {"state": "MERGED"}]):
                self.assertIn("0 open, 1 waiting, 1 ended", self.run_it("show"))
        self.assertEqual(self.one()["pr"], 0, "make jobs writes nothing")
        self.assertTrue(busy.startswith("busy "))
        self.assertIn("not current", old)
        self.assertEqual(wait.split(maxsplit=3)[3], "Wait; to tool-fixer; JOB 12; next: read the log")
        self.assertEqual(total, "1 open, 1 waiting, 0 ended")

    def test_make_wt_of_a_waiting_job_starts_its_own_record(self) -> None:
        os.chdir(self.repo())
        ident = self.add("Fix it", "--project", "rerail", "--lane", "W3a", "--next", "look")
        self.warnings(lambda: self.assertEqual(SHIP.main(["wt", "topic", "--job", ident]), 0))
        job = self.one()
        self.assertEqual((job["id"], job["state"], job["branch"]), (ident, "running", "agent/claude/topic"))
        self.assertEqual((job["title"], job["next"], job["order"]), ("Fix it", "look", 0))
        self.assertEqual(jr.local(job["due"]) - jr.local(job["started"]), jr.BEFORE_PR)
        self.warnings(lambda: self.assertEqual(SHIP.main(["wt", "other", "--job", "none"]), 1))
        self.assertFalse(Path(".claude/worktrees/other").exists())

    def test_job_start_folds_the_record_the_launch_made_into_the_waiting_job(self) -> None:
        os.chdir(self.tree(self.repo(), "topic", "agent/claude/topic"))
        ident = self.add("Fix it")
        jr.start("agent/claude/topic", LANE)
        for _ in range(2):
            self.run_it("start", "--project=", "--lane=", "--what=", "--job", ident)
            self.assertEqual((self.one()["id"], self.one()["project"], self.one()["lane"]), (ident, *LANE))
        second = self.add("Next one")
        self.run_it("start", "--project=", "--lane=", "--what=", "--job", second)
        self.assertEqual(self.all(), {ident: "ended", second: "running"})

    def test_a_retry_and_a_reused_branch_are_new_attempts(self) -> None:
        ident = self.add("Fix it")
        jr.start("agent/claude/topic", job_named=ident, new_tree=True)
        jr.start("agent/claude/topic", new_tree=True)
        self.assertEqual(self.all(), {ident: "ended", "topic": "running"})
        for _ in range(2):
            jr.start("agent/claude/again", job_named=ident)
        self.assertEqual(self.all(), {ident: "ended", "topic": "running", f"{ident}.2": "running"})
        self.assertEqual(jr.load(f"{ident}.2")["title"], "Fix it")

    def test_two_named_jobs_of_one_lane_each_get_their_own_pr(self) -> None:
        tree = self.tree(self.repo(), "two", "agent/claude/two")
        first, second = (self.add(w, "--project", "rerail", "--lane", "W3a") for w in ("One", "Two"))
        jr.start("agent/claude/one", job_named=first)
        jr.start("agent/claude/two", job_named=second)
        self.ready(tree, 9, "Lane: W3a of rerail", "agent/claude/two")
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {first: 0, second: 9})

    def test_a_launch_by_lane_leaves_the_job_of_a_live_worktree_alone(self) -> None:
        first, second = (self.add(w, "--project", "rerail", "--lane", "W3a") for w in ("One", "Two"))
        jr.start("agent/claude/one", job_named=first)
        with mock.patch.object(jr, "worktrees", return_value={"one", "agent/claude/one", "two", "agent/claude/two"}):
            jr.start("agent/claude/two", LANE, new_tree=True)
            jr.start("agent/claude/two", job_named=second)
        self.assertEqual(self.all(), {first: "running", second: "running"})
        self.assertEqual(jr.load(first)["branch"], "agent/claude/one")

    def test_a_launch_by_lane_leaves_a_running_cloud_job_alone(self) -> None:
        os.chdir(self.repo())
        first, second = (self.add(w, "--project", "rerail", "--lane", "W3a") for w in ("One", "Two"))
        self.run_it("start", "--project=", "--lane=", "--what=", "--job", first, "--where", "cloud")
        self.warnings(lambda: self.assertEqual(SHIP.main(["wt", "topic", "--project", "rerail", "--lane", "W3a"]), 0))
        self.assertEqual((jr.load(first)["who"], jr.load(first)["branch"]), ({"agent": "cloud"}, ""))
        jr.start("agent/claude/topic", job_named=second)
        self.assertEqual(self.all(), {first: "running", second: "running"})

    def test_make_ready_gives_the_pr_to_the_lane_its_body_names_in_either_form(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        ident = self.add("Fix it", "--project", "rerail", "--lane", "W5")
        jr.start("agent/claude/topic", LANE)
        jr.start("agent/claude/topic", job_named=ident)
        body = "Lane: rerail W5\n\nText"
        text = SHIP.Text("t", "", False, [], False, lambda _: False)
        fakes = {n: mock.Mock() for n in ("change_files", "format_python", "stage", "merge_up", "checks", "push")}
        fakes |= {
            "begin": mock.Mock(return_value=SHIP.Start("agent/claude/topic", {"body": body}, text, "m", [])),
            "gate": mock.Mock(return_value=("full", True)),
            "open_or_update": mock.Mock(return_value=(9, "url")),
        }
        with mock.patch.multiple(SHIP, **fakes):
            self.assertEqual(self.warnings(lambda: SHIP.ship_steps(tree, mock.Mock(body_file=""))), [])
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {"rerail--w3a": 0, ident: 9})

    def test_a_retry_is_not_another_job_with_a_numbered_id(self) -> None:
        first, second = self.add("Fix it"), self.add("Fix it")
        self.run_it("close", "--job", first)
        jr.start("agent/claude/topic", job_named=second)
        jr.start("agent/claude/topic", job_named=first)
        self.assertEqual(jr.load(f"{first}.3")["retries"], first)
        self.assertEqual(self.all(), {first: "ended", second: "ended", f"{first}.3": "running"})

    def test_a_remote_retry_started_twice_is_one_job(self) -> None:
        ident = self.add("Fix it")
        self.run_it("close", "--job", ident)
        for _ in range(2):
            self.run_it("start", "--project=", "--lane=", "--what=", "--job", ident, "--where", "cloud")
        self.assertEqual(self.all(), {ident: "ended", f"{ident}.2": "running"})

    def test_a_named_job_leaves_the_record_of_another_lane(self) -> None:
        ident = self.add("Fix it", "--project", "rerail", "--lane", "W5")
        jr.start("agent/claude/topic", LANE)
        jr.start("agent/claude/topic", job_named=ident)
        self.assertEqual(self.all(), {"rerail--w3a": "running", ident: "running"})

    def test_github_gives_a_pr_to_the_job_of_its_branch_before_one_of_its_lane(self) -> None:
        jr.start("", LANE, who={"agent": "cloud"})
        self.put("z", self.one() | {"id": "z", "branch": "agent/claude/topic", "who": {}})
        late = (jr.now() + timedelta(hours=1)).isoformat()
        pr = {"number": 7, "state": "OPEN", "headRefName": "agent/claude/topic", "createdAt": late}
        jr.from_github([pr | {"body": "Lane: W3a of rerail"}])
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {"rerail--w3a": 0, "z": 7})

    def test_show_counts_a_job_that_starts_while_it_reads(self) -> None:
        ident, real = self.add("Fix it"), jr.records

        def then_start() -> tuple[list, list]:
            found = real()
            with mock.patch.object(jr, "records", real):
                jr.start("agent/claude/topic", job_named=ident)
            return found

        with (
            mock.patch.object(jr, "records", then_start),
            mock.patch.object(jr, "pr_facts", return_value=[]),
            mock.patch.object(jr, "worktrees", return_value=set()),
            mock.patch.object(jr.session_registry, "running_sessions", return_value={}),
        ):
            self.assertIn("0 open, 1 waiting, 0 ended", self.run_it("show"))

    def test_a_record_without_the_new_fields_reads_as_before(self) -> None:
        jr.start("agent/claude/topic", LANE)
        job = self.one()
        new = ("queued", "next", "to", "retries", "order", "remote")
        (self.jobs / f"{job['id']}.json").write_text(json.dumps({k: v for k, v in job.items() if k not in new}))
        self.assertEqual(self.one(), job)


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
        text = SHIP.Text("t", "Lane: W3a of rerail", False, [], False, lambda _: False)
        steps = dict.fromkeys(("change_files", "format_python", "stage", "merge_up", "checks", "push"))
        fakes = {name: mock.Mock() for name in steps}
        fakes |= {
            "begin": mock.Mock(return_value=SHIP.Start("agent/claude/topic", {}, text, "m", [])),
            "gate": mock.Mock(return_value=("full", True)),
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


class AgentHook(JobCase):
    def launch(self, main: Path, prompt: str, status: str = "async_launched", raw: str = "") -> str:
        data = {
            "session_id": "s-9",
            "tool_input": {"prompt": prompt, "description": "build it", "subagent_type": "process-engineer"},
            "tool_response": {"status": status, "agentId": AGENT, "resolvedModel": "claude-x"},
        }
        # why: the hook loads the module of its project, so the project is this repo and its main checkout the sample
        runner = (
            f"import runpy, sys\nsys.path.insert(0, {str(ROOT / 'factory/repo')!r})\nimport job_record\n"
            f"import pathlib\njob_record.main_checkout = lambda p: pathlib.Path({str(main)!r})\n"
            f"runpy.run_path({str(ROOT / '.claude/hooks/job_launch.py')!r}, run_name='__main__')"
        )
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}
        done = subprocess.run(
            [sys.executable, "-c", runner], input=raw or json.dumps(data), env=env, capture_output=True, text=True
        )
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        return done.stderr

    def test_a_brief_with_a_lane_line_records_the_agents_worktree(self) -> None:
        main = self.root / "sample"
        (main / f".claude/worktrees/agent-{AGENT}").mkdir(parents=True)
        self.launch(main, "Lane: W3a of rerail\n\nBuild it.")
        job = self.one()
        self.assertEqual((job["id"], job["branch"]), ("rerail--w3a", f"worktree-agent-{AGENT}"))
        self.assertEqual(job["who"], {"session": "s-9", "agent": "process-engineer", "model": "claude-x"})
        self.merge(job["id"])
        self.launch(main, "Lane: W3a of rerail", status="completed")
        self.assertEqual(self.one()["state"], "merged")

    def test_no_lane_no_worktree_or_a_bad_payload_writes_nothing_and_passes(self) -> None:
        main = self.root / "sample"
        self.launch(main, "Lane: W3a of rerail")
        (main / f".claude/worktrees/agent-{AGENT}").mkdir(parents=True)
        self.launch(main, "Review the lanes of rerail")
        for raw in ("{", "[]", '{"tool_input": {}}', '{"tool_input": null, "tool_response": "x"}'):
            self.assertIn("job_launch: no job record", self.launch(main, "", raw=raw))
        self.assertEqual(jr.read_all(), ([], []))


if __name__ == "__main__":
    unittest.main()
