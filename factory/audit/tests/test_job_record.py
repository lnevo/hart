"""One record per job: factory/repo/job_record.py, its writers and the Agent hook (wiki/projects/rerail.md, W3a)."""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import io
import json
import os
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
hartlib.root.use("factory/repo")
import job_record as jr  # noqa: E402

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
        jr.change(ident, lambda job: (job or {}) | values)

    def merge(self, ident: str) -> None:
        jr.change(ident, functools.partial(jr.finish, state="merged", when=jr.now()))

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
            "for _ in range(20): jr.change('rerail--w3a', lambda j: j | {'size': j['size'] + 1})",
            8,
        )
        self.assertEqual(self.one()["size"], 160)

    def test_many_processes_on_many_jobs_lose_no_job(self) -> None:
        self.children("jr.start('b' + sys.argv[1], ('p', 'L' + sys.argv[1]))", 10)
        self.assertEqual({j["lane"] for j in jr.read_all()[0]}, {f"L{n}" for n in range(10)})

    def test_a_killed_writer_leaves_the_old_file_and_no_lock(self) -> None:
        jr.start("b", LANE)
        old = (self.jobs / "rerail--w3a.json").read_bytes()
        kill = "os.replace = lambda *a: os.kill(os.getpid(), 9)\njr.change('rerail--w3a', lambda j: j | {'size': 5})"
        self.assertEqual(subprocess.run([sys.executable, "-c", PRELUDE + kill]).returncode, -9)
        self.assertEqual((self.jobs / "rerail--w3a.json").read_bytes(), old)
        self.put("rerail--w3a", {"size": 6})
        self.assertEqual(self.one()["size"], 6)

    def test_bad_files_are_skipped_and_named_and_a_writer_puts_one_aside(self) -> None:
        jr.start("good")
        good = json.loads((self.jobs / "good.json").read_text())
        cases = {"cut": "{", "list": "[]", "stranger": "{}", "bytes": "\udcff", "pr": json.dumps(good | {"id": "pr", "pr": "x"}),
                 "time": json.dumps(good | {"id": "time", "due": "soon"})}  # fmt: skip
        for name, text in cases.items():
            (self.jobs / f"{name}.json").write_text(text, errors="surrogateescape")
        jobs, bad = jr.read_all()
        self.assertEqual([j["id"] for j in jobs], ["good"])
        self.assertEqual([b.split(":")[0] for b in bad], sorted(f"{n}.json" for n in cases))
        jr.start("cut")
        self.assertEqual((self.jobs / "cut.bad").read_text(), "{")
        self.assertIn("cut", [j["id"] for j in jr.read_all()[0]])

    def test_a_lock_that_never_frees_is_one_warning(self) -> None:
        self.jobs.mkdir(parents=True)
        with open(self.jobs / ".b.lock", "w") as held, mock.patch.object(jr, "LOCK_WAIT", 0.05):
            jr.fcntl.flock(held, jr.fcntl.LOCK_EX)
            (line,) = self.warnings(lambda: jr.start("b"))
        self.assertIn("b stayed locked", line)


class Life(JobCase):
    def test_a_launch_records_the_job_and_a_second_launch_keeps_its_start(self) -> None:
        jr.start("agent/claude/topic", LANE, "one  record")
        job = self.one()
        self.assertEqual(tuple(job), tuple(jr.BLANK))
        self.assertEqual((job["id"], job["title"], job["state"]), ("rerail--w3a", "one record", "running"))
        self.assertEqual(job["who"], {"session": "s-1", "name": "lead"})
        self.assertEqual(jr.local(job["due"]) - jr.local(job["started"]), timedelta(minutes=10))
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

    def test_a_second_pr_of_a_lane_gets_its_own_record(self) -> None:
        tree = self.tree(self.repo(), "topic", "agent/claude/topic")
        self.ready(tree, 8, "Lane: W3a of rerail", "agent/claude/first")
        self.ready(tree, 9, "Lane: W3a of rerail")
        self.assertEqual({j["id"]: j["pr"] for j in jr.read_all()[0]}, {"rerail--w3a": 8, "topic": 9})

    def test_land_wait_ends_the_job_merged_or_closed(self) -> None:
        for state, want in (("MERGED", "merged"), ("CLOSED", "closed")):
            with self.subTest(state=state):
                jr.start("agent/claude/topic", ("p", want))
                self.put(f"p--{want}", {"pr": 5})
                pr = {"number": 5, "state": state, "headRefName": "agent/claude/topic", "body": "", "mergedAt": None}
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
            "why_kept": lambda main, tree, *args, **kw: "a process uses it" if tree.path.name == "kept" else "",
            "merged_at": lambda main, tree, fetch: "2026-12-01T00:00:00Z",
        }
        with mock.patch.multiple(SHIP.ship_tidy, **fakes):
            self.warnings(lambda: self.assertEqual(SHIP.main(["rm", "topic"]), 0))
            self.warnings(lambda: self.assertEqual(SHIP.main(["sweep"]), 0))
        self.assertEqual([p.name for p in (main / ".claude/worktrees").iterdir()], ["kept"])
        states = {j["id"]: j["state"] for j in jr.read_all()[0]}
        self.assertEqual(states, {"topic": "ended", "idle": "ended", "kept": "running", "shipped": "running"})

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

    def test_kind_and_lane_line(self) -> None:
        self.assertEqual(jr.kind_of(["wiki/a.md", "www/x.js"]), "site")
        self.assertEqual([jr.kind_of(p) for p in (["docs/a.csv"], ["ops/a.py"], [])], ["docs", "railroad", ""])
        for text in (
            "Lane: W3a of rerail\nx",
            "# Brief\n\nLane: W3a of wiki/projects/rerail.md",
            "Lane W3a of rerail.",
        ):
            self.assertEqual(jr.lane_of(text), LANE, text)
        for text in ("", "x\nLane W3a of the yard", "no Lane: W3a of rerail", "Lane: W3a"):
            self.assertEqual(jr.lane_of(text), ("", ""), text)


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
        with mock.patch.multiple(SHIP, **fakes), mock.patch.object(SHIP.ship_tests, "run_tests"):
            lines = self.warnings(lambda: SHIP.ship_steps(tree, args))
        self.assertEqual([ln.split(" (")[0] for ln in lines], ["warning: the job record was not written"])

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
