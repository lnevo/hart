"""factory/agent/triage.py: verdicts from a stub `claude` on PATH (confirmed, wrong, error, timeout), the jobs limit,
the session-cap wait and its deadline, the ancestor-free count, the verifier worktree, the SHA check, the Makefile
quoting, the brief and the whole run. No real verifier starts."""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
import claude_busy  # noqa: E402
import git_cmd  # noqa: E402
import triage  # noqa: E402
import triage_gate as gate  # noqa: E402
from capacity import Clock  # noqa: E402
from fake_clock import FakeClock  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"
HEAD = triage.Head(branch="agent/claude/topic", sha=SHA)

# The stub picks its answer from a word in the prompt's summary.
STUB_CLAUDE = r"""#!/usr/bin/env python3
import json, sys, time
import os, subprocess
prompt = sys.argv[sys.argv.index("-p") + 1]
if "STUB-SLEEP" in prompt:
    print(os.getpid(), file=open(os.environ.get("STUB_PID", os.devnull), "w"), flush=True)
    time.sleep(30)
if "STUB-ORPHAN" in prompt:  # a child that keeps the pipes open after the parent is killed
    subprocess.Popen(["sleep", "30"])
    time.sleep(30)
if "STUB-CWD" in prompt:
    print(json.dumps({"is_error": False, "result": "WRONG\ncwd " + os.getcwd(), "num_turns": 1}))
    sys.exit(0)
if "STUB-CRASH" in prompt:
    print("boom", file=sys.stderr)
    sys.exit(3)
if "STUB-ERROR" in prompt:
    print(json.dumps({"is_error": True, "subtype": "error_max_budget_usd", "result": "", "total_cost_usd": 0.75}))
    sys.exit(1)
word = "CONFIRMED" if "STUB-CONFIRM" in prompt else "PLAUSIBLE" if "STUB-PLAUSIBLE" in prompt else "WRONG"
text = f"**{word}**\nlib.py:12 reads the guard.\nFix: check x before y."
print(json.dumps({"is_error": False, "result": text, "total_cost_usd": 0.12, "num_turns": 4, "duration_ms": 7000}))
"""
STUB_GH = f'''#!/bin/sh
echo '{{"headRefName": "agent/claude/topic", "headRefOid": "{SHA}"}}'
'''
STUB_GIT = f"""#!/bin/sh
[ "$1" = -C ] && shift 2
case "$1" in
  rev-parse) echo {SHA} ;;
  cat-file) [ -n "$STUB_GIT_NO_SHA" ] && exit 1 ;;
  worktree) [ "$2" = add ] && mkdir -p "$4" && echo "$4" >> "$STUB_GIT_LOG" ;;
esac
exit 0
"""


def finding(summary: str, file: str = "tools/x.py", line: int = 3) -> triage.Finding:
    return triage.Finding(file=file, line=line, summary=summary, failure_scenario="when y", severity="high")


class StubPath(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        bin_dir = Path(self.tmp, "bin")
        bin_dir.mkdir()
        for name, body in (("claude", STUB_CLAUDE), ("gh", STUB_GH), ("git", STUB_GIT)):
            path = bin_dir / name
            path.write_text(body)
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        saved = os.environ.copy()

        def restore() -> None:
            os.environ.clear()
            os.environ.update(saved)

        self.addCleanup(restore)
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"


class Verdicts(StubPath):
    def test_confirmed_wrong_and_plausible(self) -> None:
        for word, verdict in (("STUB-CONFIRM", "CONFIRMED"), ("STUB-WRONG", "WRONG"), ("STUB-PLAUSIBLE", "PLAUSIBLE")):
            with self.subTest(verdict=verdict):
                result = triage.verify(finding(word), HEAD, timeout=20)
                self.assertEqual(result.verdict, verdict)
                self.assertEqual(result.cost_usd, 0.12)
                self.assertEqual(result.duration_s, 7.0)
                self.assertIn("lib.py:12", triage.evidence(result))

    def test_error_result_is_not_verified_with_the_reason(self) -> None:
        result = triage.verify(finding("STUB-ERROR"), HEAD, timeout=20)
        self.assertEqual(result.verdict, triage.NOT_VERIFIED)
        self.assertIn("error_max_budget_usd", result.reason)
        self.assertEqual(result.cost_usd, 0.75)

    def test_crash_without_json_is_not_verified(self) -> None:
        result = triage.verify(finding("STUB-CRASH"), HEAD, timeout=20)
        self.assertEqual(result.verdict, triage.NOT_VERIFIED)
        self.assertIn("exit 3", result.reason)
        self.assertIn("boom", result.reason)

    def test_timeout_kills_the_children_too(self) -> None:
        began = time.monotonic()
        result = triage.verify(finding("STUB-ORPHAN"), HEAD, timeout=1)
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(result.verdict, triage.NOT_VERIFIED)
        self.assertIn("timed out after 1 s", result.reason)

    def test_the_verifier_runs_in_the_tree(self) -> None:
        tree = Path(self.tmp, "tree")
        tree.mkdir()
        result = triage.verify(finding("STUB-CWD"), HEAD, timeout=20, tree=tree)
        self.assertEqual(Path(result.text.split("cwd ", 1)[1]).resolve(), tree.resolve())

    def test_the_prompt_names_the_branch_the_sha_and_the_answer_form(self) -> None:
        prompt = triage.prompt_for(finding("summary text"), HEAD)
        for part in (
            SHA,
            "The working tree is the PR's head: branch agent/claude/topic",
            "summary text",
            "when y",
            "CONFIRMED, PLAUSIBLE or WRONG on the first line",
        ):
            self.assertIn(part, prompt)
        self.assertNotIn("git show", prompt)
        argv = triage.claude_command(prompt)
        tools = argv[argv.index("--allowedTools") + 1 : argv.index("--max-turns")]
        self.assertEqual(tools, ["Read", "Grep", "Glob"])  # no Bash: finding text must not reach a shell
        self.assertEqual(argv[argv.index("--agent") + 1], "finding-verifier")
        self.assertEqual(argv[argv.index("--max-turns") + 1], "12")
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.75")

    def test_a_first_line_without_a_verdict_is_not_verified(self) -> None:
        run = triage.Run(code=0, out=json.dumps({"result": "I looked.\nCONFIRMED later"}), err="")
        self.assertEqual(triage.parse_verdict(finding("x"), run, 1.0, 5).reason, "no verdict on the first line")

    def test_the_verdict_must_open_the_first_line(self) -> None:
        def verdict(first: str) -> str:
            run = triage.Run(code=0, out=json.dumps({"result": first + "\nevidence"}), err="")
            return triage.parse_verdict(finding("x"), run, 1.0, 5).verdict

        for first, want in (
            ("**CONFIRMED**", "CONFIRMED"),
            ("WRONG: the guard holds", "WRONG"),
            ("## PLAUSIBLE", "PLAUSIBLE"),
            ("Not CONFIRMED yet", triage.NOT_VERIFIED),
            ("The finding is WRONG", triage.NOT_VERIFIED),
            ("CONFIRMEDISH", triage.NOT_VERIFIED),
        ):
            with self.subTest(first=first):
                self.assertEqual(verdict(first), want)


class Concurrency(unittest.TestCase):
    def test_at_most_jobs_run_at_once(self) -> None:
        lock, live, peak = threading.Lock(), [0], [0]

        def work(f: triage.Finding) -> triage.Result:
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            with lock:
                live[0] -= 1
            return triage.Result(f, "WRONG", text="WRONG\nno")

        cap = gate.SessionCap(10, count=lambda: 0, waits=gate.CapWaits(settle=0))
        with contextlib.redirect_stdout(io.StringIO()):
            results = triage.run_all([finding(f"f{i}") for i in range(9)], work, jobs=3, cap=cap)
        self.assertEqual(peak[0], 3)
        self.assertEqual([r.finding.summary for r in results], [f"f{i}" for i in range(9)])

    def test_the_start_lock_is_free_at_once_though_a_copy_of_its_file_is_still_open(self) -> None:
        # why: a child forked while the lock is held has a copy of the file until exec; os.dup stands in for it
        taken, flock = [], fcntl.flock

        def seen(handle, operation: int) -> None:
            flock(handle, operation)
            taken.append(handle)

        for retry in (None, lambda: False):
            with self.subTest(retry=retry), tempfile.TemporaryDirectory() as tmp:
                lock = Path(tmp) / "start.lock"
                with mock.patch.object(gate.fcntl, "flock", seen), gate.held(lock, retry):
                    copy = os.dup(taken[-1].fileno())
                try:
                    with gate.held(lock, lambda: False) as got:
                        self.assertTrue(got)
                finally:
                    os.close(copy)

    def test_a_second_run_waits_for_the_shared_start_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "start.lock"
            cap = gate.SessionCap(10, count=lambda: 0, waits=gate.CapWaits(poll=0.01, settle=0), shared=lock)
            ran: list[str] = []

            def work(f: triage.Finding) -> triage.Result:
                ran.append("b")
                return triage.Result(f, "WRONG")

            other = threading.Thread(target=lambda: triage.run_all([finding("b")], work, jobs=1, cap=cap))
            try:
                with gate.held(lock), contextlib.redirect_stdout(io.StringIO()):
                    other.start()
                    time.sleep(0.3)
                    self.assertEqual(ran, [])
            finally:
                if other.ident:
                    other.join(5)
            self.assertFalse(other.is_alive())
            self.assertEqual(ran, ["b"])
        with gate.held(None):
            pass

    def test_waits_while_at_the_session_cap(self) -> None:
        counts, slept = iter([10, 11, 9]), list[float]()
        cap = gate.SessionCap(
            10, count=lambda: next(counts), clock=Clock(slept.append), waits=gate.CapWaits(poll=15, settle=0)
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            triage.run_all([finding("only")], lambda f: triage.Result(f, "WRONG"), jobs=3, cap=cap)
        self.assertEqual(slept, [15, 15])
        self.assertIn("10 Claude processes running, cap 10; finding 1 (tools/x.py:3) waits", out.getvalue())

    def test_a_wait_past_the_deadline_is_not_verified(self) -> None:
        fake = FakeClock()
        cap = gate.SessionCap(10, count=lambda: 12, clock=Clock(fake.sleep, fake.now), waits=gate.CapWaits(15, 0, 60))
        ran: list[triage.Finding] = []

        def verify(f: triage.Finding) -> triage.Result:
            ran.append(f)
            return triage.Result(f, "WRONG")

        with contextlib.redirect_stdout(io.StringIO()):
            results = triage.run_all([finding("a"), finding("b")], verify, jobs=1, cap=cap)
        self.assertEqual(ran, [])
        self.assertEqual([r.verdict for r in results], [triage.NOT_VERIFIED] * 2)
        self.assertEqual(
            [r.reason for r in results],
            [
                "waited 60 s at the capacity ceiling of 10 Claude processes; the run's starts waited 60 s of the 60 s allowed",
                "waited 0 s at the capacity ceiling of 10 Claude processes; the run's starts waited 60 s of the 60 s allowed",
            ],
        )
        # why: one deadline for the run; the second finding no longer waits its own 60 s (Q8: 40 min, nothing verified)
        self.assertEqual(fake.slept, [15] * 4)

    def queued_run(
        self,
        queue: float | None,
        counts: list[int],
        names: tuple[str, ...] = ("a",),
        poll: float = 15,
        budget: float = 60,
    ) -> tuple[list[triage.Result], list[float], list[str], int]:
        fake, ran = FakeClock(), list[str]()
        busy = iter(counts)
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "start.lock"
            other = open(lock, "a")
            if queue != 0:
                fcntl.flock(other, fcntl.LOCK_EX)

            def sleep(s: float) -> None:
                fake.sleep(s)
                if queue is not None and fake.t >= queue:
                    fcntl.flock(other, fcntl.LOCK_UN)

            def verify(f: triage.Finding) -> triage.Result:
                ran.append(f.summary)
                return triage.Result(f, "WRONG")

            cap = gate.SessionCap(
                10,
                count=lambda: next(busy),
                clock=Clock(sleep, fake.now),
                waits=gate.CapWaits(poll, 0, budget),
                shared=lock,
            )
            with mock.patch.object(gate, "held", wraps=gate.held) as spy:
                with contextlib.redirect_stdout(io.StringIO()):
                    results = triage.run_all([finding(n) for n in names], verify, 1, cap)
            other.close()
        shared = sum(1 for c in spy.call_args_list if c.args[0] is not None)
        return results, fake.slept, ran, shared

    def test_time_queued_behind_another_run_counts_against_the_wait(self) -> None:
        results, slept, ran, _ = self.queued_run(40, [12, 12])
        self.assertEqual(ran, [])
        self.assertEqual(slept, [15, 15, 15, 15])
        self.assertEqual(
            results[0].reason,
            "queued 45 s behind another triage run's start, waited 15 s at the capacity ceiling of 10 Claude"
            " processes; the run's starts waited 60 s of the 60 s allowed",
        )

    def test_a_queue_on_the_shared_lock_gives_up_within_the_budget(self) -> None:
        results, slept, ran, _ = self.queued_run(None, [], poll=25)
        self.assertEqual(ran, [])
        self.assertEqual(slept, [25, 25, 10])
        self.assertEqual(results[0].verdict, triage.NOT_VERIFIED)
        self.assertIn("queued 60 s behind another triage run's start", results[0].reason)

    def test_the_cap_wait_after_a_queue_stops_at_the_budget(self) -> None:
        # why: 45 s queued left 5 s, and the cap wait slept a full 15 s poll: 60 s of a 50 s budget, start.lock held
        results, slept, ran, _ = self.queued_run(40, [12, 12], budget=50)
        self.assertEqual((ran, slept), ([], [15, 15, 15, 5]))
        self.assertTrue(results[0].reason.endswith("waited 50 s of the 50 s allowed"), results[0].reason)

    def test_a_zero_budget_gives_up_at_once_while_another_run_holds_the_lock(self) -> None:
        # why: HART_TRIAGE_MAX_WAIT=0 polled the held start.lock without end
        results, slept, ran, shared = self.queued_run(None, [], budget=0)
        self.assertEqual((ran, slept, shared), ([], [], 1))
        self.assertEqual(results[0].verdict, triage.NOT_VERIFIED)

    def test_a_zero_budget_verifies_when_the_lock_and_the_cap_are_free(self) -> None:
        results, slept, ran, _ = self.queued_run(0, [0, 0], names=("a", "b"), budget=0)
        self.assertEqual((ran, slept), (["a", "b"], []))
        self.assertEqual([r.verdict for r in results], ["WRONG"] * 2)

    def test_an_exhausted_run_does_not_queue_on_the_shared_lock_again(self) -> None:
        results, slept, ran, shared = self.queued_run(None, [], names=("a", "b", "c"))
        self.assertEqual((ran, sum(slept), shared), ([], 60, 1))
        self.assertEqual([r.verdict for r in results], [triage.NOT_VERIFIED] * 3)
        self.assertTrue(results[2].reason.startswith("waited 0 s"), results[2].reason)

    def test_time_spent_verifying_does_not_count_against_the_wait(self) -> None:
        fake = FakeClock()
        busy = iter([0, 12, 12, 0])
        cap = gate.SessionCap(
            10, count=lambda: next(busy), clock=Clock(fake.sleep, fake.now), waits=gate.CapWaits(15, 0, 60)
        )

        def verify(f: triage.Finding) -> triage.Result:
            fake.t += 1800
            return triage.Result(f, "WRONG")

        with contextlib.redirect_stdout(io.StringIO()):
            results = triage.run_all([finding("a"), finding("b")], verify, jobs=1, cap=cap)
        self.assertEqual([r.verdict for r in results], ["WRONG", "WRONG"])
        self.assertEqual(fake.slept, [15, 15])

    def test_a_start_waits_while_capacity_has_no_room(self) -> None:
        rooms = iter([False, False, True])
        slept: list[float] = []
        cap = gate.SessionCap(
            10, count=lambda: 0, clock=Clock(slept.append), waits=gate.CapWaits(15, 0), room=lambda: next(rooms)
        )
        self.assertTrue(cap.wait("f1", 1800)[0])
        self.assertEqual(slept, [15, 15])

    def test_the_count_leaves_out_this_run_and_its_ancestors(self) -> None:
        ps = "\n".join(
            (
                "    1     0 0:09.00 /sbin/launchd",
                "  100     1 0:01.00 /usr/local/bin/claude",
                "  200   100 0:00.01 /bin/zsh",
                "  300   200 0:00.01 make",
                "  400   300 0:00.01 python3",
                "  500   400 0:01.00 claude",
                "  600     1 1-02:03:04.50 claude",
                "  700   600 0:00.01 node",
                "junk line",
            )
        )
        with mock.patch.object(claude_busy, "read_ps", return_value=ps):
            with mock.patch.object(os, "getpid", return_value=400):
                self.assertEqual(triage.running_claude(), 2)  # 500 (a verifier) and 600; 100 started this run
            with mock.patch.object(os, "getpid", return_value=999):
                self.assertEqual(triage.running_claude(), 3)  # an unknown pid leaves all three in

    def test_an_unreadable_process_list_counts_as_at_the_cap(self) -> None:
        fake, ran, out = FakeClock(), list[str](), io.StringIO()

        def verify(f: triage.Finding) -> triage.Result:
            ran.append(f.summary)
            return triage.Result(f, "WRONG")

        for got in (None, "", "junk line"):
            self.assertIsNone(self.count_of(got), got)
        cap = gate.SessionCap(
            10, count=lambda: self.count_of(None), clock=Clock(fake.sleep, fake.now), waits=gate.CapWaits(15, 0, 30)
        )
        with contextlib.redirect_stdout(out):
            results = triage.run_all([finding("a")], verify, jobs=1, cap=cap)
        self.assertEqual((ran, fake.slept, results[0].verdict), ([], [15, 15], triage.NOT_VERIFIED))
        self.assertIn("the process list cannot be read, cap 10; finding 1 (tools/x.py:3) waits", out.getvalue())

    def count_of(self, ps: str | None) -> int | None:
        with mock.patch.object(claude_busy, "read_ps", return_value=ps):
            return triage.running_claude()

    def test_a_worker_that_raises_is_not_verified(self) -> None:
        def work(f: triage.Finding) -> triage.Result:
            raise RuntimeError("bad")

        cap = gate.SessionCap(10, count=lambda: 0, waits=gate.CapWaits(settle=0))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            results = triage.run_all([finding("x")], work, jobs=1, cap=cap)
        self.assertEqual(results[0].verdict, triage.NOT_VERIFIED)


class Brief(unittest.TestCase):
    def test_sections_and_cost(self) -> None:
        results = [
            triage.Result(
                finding("real bug", "a.py", 5),
                "CONFIRMED",
                text="CONFIRMED\na.py:5 x is None.\nFix: guard.",
                cost_usd=0.1,
            ),
            triage.Result(
                finding("maybe", "b.py", 6), "PLAUSIBLE", text="PLAUSIBLE\nb.py:6 depends on input.", cost_usd=0.2
            ),
            triage.Result(finding("not real", "c.py", 7), "WRONG", text="WRONG\nc.py:2 guards it.\nmore", cost_usd=0.3),
            triage.Result(finding("lost", "d.py", 8), triage.NOT_VERIFIED, reason="timed out after 300 s"),
        ]
        text = triage.brief(12, HEAD, results)
        confirmed = text.split("## Confirmed: fix these")[1].split("## Plausible")[0]
        self.assertIn("### a.py:5: real bug", confirmed)
        self.assertIn("Fix: guard.", confirmed)
        plausible = text.split("## Plausible: check against the code")[1].split("## Wrong")[0]
        self.assertIn("### b.py:6: maybe", plausible)
        self.assertIn("Check against the code.", plausible)
        self.assertIn("- c.py:7: not real (c.py:2 guards it.)", text)
        self.assertIn("## Not verified\n\n- d.py:8: lost (timed out after 300 s)", text)
        self.assertIn("1 confirmed, 1 plausible, 1 wrong, 1 not verified", text)
        self.assertIn("Total cost: $0.60.", text)
        self.assertIn(SHA, text)


class Tree(unittest.TestCase):
    def setUp(self) -> None:
        if not shutil.which("git"):
            self.skipTest("no git")
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.repo = Path(self.tmp, "repo")
        self.repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for argv in (
            ["init", "-q"],
            ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one"],
        ):
            subprocess.run(["git", *argv], cwd=self.repo, check=True, env=env, capture_output=True)
        (self.repo / "a.txt").write_text("head\n")
        subprocess.run(["git", "add", "a.txt"], cwd=self.repo, check=True, env=env)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "two"],
            cwd=self.repo,
            check=True,
            env=env,
        )
        self.sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.repo, check=True, capture_output=True, text=True
        ).stdout.strip()
        (self.repo / "a.txt").write_text("working copy\n")

    def worktrees(self) -> str:
        return subprocess.run(["git", "worktree", "list"], cwd=self.repo, capture_output=True, text=True).stdout

    def tree(self, sha: str) -> contextlib.AbstractContextManager[Path]:
        return triage.scratch_tree(self.repo, "hart-triage-", sha, triage.TriageError)

    def test_a_stop_signal_removes_the_tree_and_its_record(self) -> None:
        code = (
            "import sys, time; from pathlib import Path; from scratch_tree import scratch_tree\n"
            "with scratch_tree(Path(sys.argv[1]), 'hart-triage-', 'HEAD') as tree:\n"
            "    print(tree, flush=True); time.sleep(30)\n"
        )
        env = {**os.environ, "PYTHONPATH": str(ROOT / "factory/agent")}
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sig.name):
                argv, pipe = [sys.executable, "-c", code, str(self.repo)], subprocess.PIPE
                with subprocess.Popen(argv, env=env, stdout=pipe, stderr=subprocess.DEVNULL, text=True) as run:
                    tree = Path(run.stdout.readline().strip())
                    self.assertTrue((tree / "a.txt").exists())
                    run.send_signal(sig)
                    self.assertNotEqual(run.wait(timeout=20), 0)
                self.assertFalse(tree.parent.exists())
                self.assertEqual(len(self.worktrees().strip().splitlines()), 1)

    def test_the_handlers_are_put_back_and_an_ignored_signal_stays_ignored(self) -> None:
        self.addCleanup(signal.signal, signal.SIGHUP, signal.signal(signal.SIGHUP, signal.SIG_IGN))
        before = [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)]
        with self.tree(self.sha):
            self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
            self.assertNotEqual(signal.getsignal(signal.SIGTERM), before[1])
        with mock.patch("scratch_tree.tempfile.mkdtemp", side_effect=SystemExit), self.assertRaises(SystemExit):
            with self.tree(self.sha):
                self.fail("no tree was made")
        self.assertEqual([signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)], before)

    def test_the_tree_is_the_sha_and_is_removed_after(self) -> None:
        with self.tree(self.sha) as tree:
            self.assertEqual((tree / "a.txt").read_text(), "head\n")
            self.assertEqual(len(self.worktrees().strip().splitlines()), 2)
            self.assertIn("(detached HEAD)", self.worktrees())
        self.assertFalse(tree.parent.exists())
        self.assertEqual(len(self.worktrees().strip().splitlines()), 1)

    def test_the_tree_is_removed_when_the_run_raises(self) -> None:
        with self.assertRaises(RuntimeError), self.tree(self.sha) as tree:
            raise RuntimeError("verifier crash")
        self.assertFalse(tree.parent.exists())
        self.assertEqual(len(self.worktrees().strip().splitlines()), 1)

    def test_a_failed_removal_is_tried_again_once_the_folder_is_gone_by_the_path_git_recorded(self) -> None:
        link = Path(self.tmp, "link")  # why: as /var is a link to /private/var on the Mac
        link.with_name("real").mkdir()
        link.symlink_to(link.with_name("real"))
        real = git_cmd.git_try
        for first in (None, subprocess.CompletedProcess([], 128)):
            calls: list[tuple[tuple[str, ...], bool]] = []

            def once_failing(*args: str, first=first, calls=calls, **run: Any) -> Any:
                calls.append((args, tree.exists()))
                return first if len(calls) == 1 else real(*args, **run)

            with (
                self.subTest(first=first),
                mock.patch("scratch_tree.git_try", once_failing),
                mock.patch.object(tempfile, "tempdir", str(link)),
            ):
                with self.tree(self.sha) as tree:
                    self.assertEqual(len(self.worktrees().strip().splitlines()), 2)
                remove = ("worktree", "remove", "--force", "--force", str(tree))
                self.assertEqual(calls, [(remove, True), (remove, False)])
                self.assertFalse(tree.parent.exists())
                self.assertEqual(len(self.worktrees().strip().splitlines()), 1)

    def test_the_record_of_another_missing_worktree_stays(self) -> None:
        other = Path(self.tmp, "offline")
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(other)], cwd=self.repo, check=True)
        other.rename(other.with_name("away"))
        with self.assertRaises(triage.TriageError), self.tree("f" * 40):
            pass
        with self.tree(self.sha) as tree:
            shutil.rmtree(tree)
        self.assertIn("offline", self.worktrees())
        self.assertEqual(len(self.worktrees().strip().splitlines()), 2)

    def test_a_verifier_started_after_the_stop_is_killed(self) -> None:
        self.addCleanup(triage.STOPPED.clear)
        triage.kill_verifiers()
        self.assertEqual(triage.run_process(["sleep", "30"], timeout=20).code, -signal.SIGKILL)

    def test_fetch_refuses_a_sha_that_is_not_here(self) -> None:
        bare = Path(self.tmp, "origin.git")
        subprocess.run(["git", "clone", "-q", "--bare", str(self.repo), str(bare)], check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", str(bare)], cwd=self.repo, check=True)
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=self.repo, capture_output=True, text=True
        ).stdout.strip()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            triage.fetch(triage.Head(branch, self.sha), self.repo)
        self.assertEqual(out.getvalue(), "")
        with self.assertRaises(triage.TriageError) as raised:
            triage.fetch(triage.Head(branch, "e" * 40), self.repo)
        self.assertIn("is not a commit here", str(raised.exception))


class Makefile(unittest.TestCase):
    def test_values_with_quotes_reach_triage_whole(self) -> None:
        if not shutil.which("make"):
            self.skipTest("no make")
        values = {"PR": "12", "FINDINGS": "/tmp/it's here.json", "OUT": "/tmp/o'ut $(shell echo EXPANDED)"}
        done = subprocess.run(
            ["make", "-n", "-s", "triage", *(f"{k}={v}" for k, v in values.items())],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("EXPANDED", done.stderr)
        line = next(x for x in done.stdout.splitlines() if "triage.py" in x)
        argv = shlex.split(line)
        self.assertEqual(argv[argv.index("factory/agent/triage.py") + 1], "12")
        self.assertEqual(argv[argv.index("--findings") + 1], values["FINDINGS"])
        self.assertEqual(argv[argv.index("--out") + 1], values["OUT"])


class WholeRun(StubPath):
    def setUp(self) -> None:
        super().setUp()
        # why: a whole run takes start.lock under HOME, so two test runs, or a triage run beside one, waited 15 s
        os.environ["HOME"] = self.tmp
        self.enterContext(mock.patch.object(triage, "DEFAULT_OUT", Path(self.tmp, ".cache/hart/triage")))

    def test_main_writes_one_json_per_finding_the_summary_and_the_brief(self) -> None:
        os.environ["HART_SESSION_CAP"] = "100000"
        log = Path(self.tmp, "git.log")
        os.environ["STUB_GIT_LOG"] = str(log)
        findings = Path(self.tmp, "findings.json")
        findings.write_text(
            json.dumps(
                [
                    {
                        "file": "a.py",
                        "line": 1,
                        "summary": "STUB-CONFIRM one",
                        "failure_scenario": "s",
                        "severity": "high",
                    },
                    {"file": "b.py", "line": 2, "summary": "STUB-WRONG two"},
                    {"file": "c.py", "line": 3, "summary": "STUB-ERROR three"},
                ]
            )
        )
        out_dir = Path(self.tmp, "out")
        printed = io.StringIO()
        no_settle = lambda **kw: gate.CapWaits(settle=0, **kw)  # noqa: E731  # the 0.5 s a start waits for ps is not under test
        with contextlib.redirect_stdout(printed), mock.patch.object(triage, "CapWaits", no_settle):
            code = triage.main(["12", "--findings", str(findings), "--out", str(out_dir), "--timeout", "20"])
        self.assertEqual(code, 1)  # one not verified
        self.assertEqual(
            sorted(p.name for p in out_dir.iterdir()),
            ["finding-01.json", "finding-02.json", "finding-03.json", "fix-brief.md", "summary.json"],
        )
        one = json.loads((out_dir / "finding-01.json").read_text())
        self.assertEqual((one["verdict"], one["finding"]["file"], one["cost_usd"]), ("CONFIRMED", "a.py", 0.12))
        summary = json.loads((out_dir / "summary.json").read_text())
        self.assertEqual(summary["sha"], SHA)
        self.assertEqual(summary["counts"], {"CONFIRMED": 1, "PLAUSIBLE": 0, "WRONG": 1, "NOT VERIFIED": 1})
        self.assertIn(str(out_dir / "fix-brief.md"), printed.getvalue())
        self.assertIn("1 confirmed, 0 plausible, 1 wrong, 1 not verified", printed.getvalue())
        tree = Path(log.read_text().strip())
        self.assertTrue(tree.name == "tree" and not tree.parent.exists())  # made, then removed

    def test_a_stopped_run_ends_at_once_with_no_worktree_and_no_verifier(self) -> None:
        log, pid, findings = (Path(self.tmp, name) for name in ("git.log", "pid", "findings.json"))
        findings.write_text(json.dumps([{"file": "a.py", "summary": f"STUB-SLEEP {n}"} for n in range(3)]))
        env = {**os.environ, "HART_SESSION_CAP": "100000", "STUB_GIT_LOG": str(log), "STUB_PID": str(pid)}
        argv = [sys.executable, triage.__file__, "12", "--findings", str(findings), "--jobs", "1"]
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(sig.name), subprocess.Popen(argv, env=env, stderr=subprocess.DEVNULL) as run:
                deadline = time.monotonic() + 20
                while not (pid.exists() and pid.read_text().strip()) and time.monotonic() < deadline:
                    time.sleep(0.05)
                run.send_signal(sig)
                self.assertEqual(run.wait(timeout=10), 128 + sig)
                self.assertFalse(Path(log.read_text().split()[-1]).parent.exists())
                with self.assertRaises(ProcessLookupError):
                    for _ in range(100):
                        os.kill(int(pid.read_text()), 0)
                        time.sleep(0.05)
                pid.unlink()

    def test_a_head_that_is_not_here_is_a_bad_call(self) -> None:
        os.environ["STUB_GIT_NO_SHA"] = "1"
        findings = Path(self.tmp, "findings.json")
        findings.write_text(json.dumps([{"file": "a.py", "summary": "STUB-CONFIRM"}]))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(triage.main(["12", "--findings", str(findings)]), 2)
        self.assertIn(f"the PR's head {SHA} is not a commit here", err.getvalue())

    def test_bad_findings_file_is_a_bad_call(self) -> None:
        findings = Path(self.tmp, "findings.json")
        findings.write_text(json.dumps({"file": "a.py"}))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(triage.main(["12", "--findings", str(findings)]), 2)
        self.assertIn("must be a JSON list", err.getvalue())


if __name__ == "__main__":
    unittest.main()
