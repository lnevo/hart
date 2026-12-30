"""win_run.sh: it refuses before it reaches Windows while the operating flag is set (CATS has the box) or with no
command, runs the commit asked for, holds its slots, and records its waits for the Build times page."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
WIN_RUN = ROOT / "tools/hosts/win_run.sh"


class WinRunRefuses(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.called = self.tmp / "ssh-called"
        ssh = self.bin / "ssh"
        ssh.write_text(f"#!/bin/sh\ntouch '{self.called}'\nexit 0\n")
        ssh.chmod(0o755)
        self.flag = self.tmp / "operating"

    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(
            os.environ,
            PATH=f"{self.bin}:{os.environ['PATH']}",
            HART_OPERATING_FLAG=str(self.flag),
            HART_WIN_SSH="nobody@example.invalid",
            HART_WIN_SSH_PORT="2222",
        )
        return subprocess.run(
            ["bash", str(WIN_RUN), *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
        )

    def test_operating_flag_set_exits_3_without_ssh(self) -> None:
        self.flag.write_text("by=owner\nsince=2026-11-20T00:00:00\nreason=test\n")
        r = self.run_it("--", "true")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("operating flag", r.stderr)
        self.assertFalse(self.called.exists())

    def test_no_command_is_a_usage_error(self) -> None:
        r = self.run_it()
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertFalse(self.called.exists())

    def test_make_remote_without_cmd_is_a_usage_error(self) -> None:
        r = subprocess.run(
            ["make", "-s", "remote"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            env=dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", HART_WIN_SSH="nobody@example.invalid"),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("set CMD", r.stderr)
        self.assertFalse(self.called.exists())


FLOCK = shutil.which("flock")


def kill_group(p: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(p.pid, signal.SIGKILL)
    p.wait()


@unittest.skipUnless(FLOCK, "flock is a Linux tool (CI and the Windows box have it)")
class WinRunSlots(unittest.TestCase):
    """The block that waits for a slot on Windows and prints the line wait_row reads. Rendered with --print-script
    and run alone against a fake main clone."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "main/.git").mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "nproc").write_text("#!/bin/sh\necho 8\n")
        (self.bin / "nproc").chmod(0o755)
        self.held: dict[int, subprocess.Popen] = {}
        env = dict(os.environ, WIN_RUN_SLOTS="2", HART_WIN_SSH="nobody@example.invalid")
        script = subprocess.run(
            ["bash", str(WIN_RUN), "--print-script", "--", "true"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        block = script.split("# --- slots", 1)[1].split("# --- end slots", 1)[0]
        self.block = self.tmp / "slots.sh"
        self.block.write_text(f'set -euo pipefail\nmain="{self.tmp}/main"\n#{block}\n')

    def stand_in_sleep(self, frees: tuple[int, ...]) -> None:
        # why: no real wait; it frees the slots held and returns once they are free
        lines = []
        for slot in frees:
            lock = self.tmp / f"main/.git/win_run.slot{slot}"
            lines += [f"kill -9 -{self.held[slot].pid}", f'"{FLOCK}" -w 10 "{lock}" true']
        sleep = self.bin / "sleep"
        sleep.write_text("#!/bin/sh\n" + "\n".join(lines) + "\n")
        sleep.chmod(0o755)

    def run_block(self) -> subprocess.CompletedProcess:
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}")
        return subprocess.run(["bash", str(self.block)], env=env, capture_output=True, text=True, timeout=30)

    def hold(self, slot: int) -> None:
        p = subprocess.Popen(
            [FLOCK, str(self.tmp / f"main/.git/win_run.slot{slot}"), "sleep", "30"], start_new_session=True
        )
        self.addCleanup(kill_group, p)
        self.held[slot] = p

    def wait_held(self, slot: int) -> None:
        lock = self.tmp / f"main/.git/win_run.slot{slot}"
        deadline = time.monotonic() + 10
        while subprocess.run([str(FLOCK), "-n", str(lock), "true"]).returncode == 0:
            self.assertLess(time.monotonic(), deadline, f"slot {slot} was never taken")
            time.sleep(0.01)

    def test_a_run_that_waited_says_how_long_for_the_macs_wait_row(self) -> None:
        self.hold(0), self.hold(1)
        self.wait_held(0), self.wait_held(1)
        self.stand_in_sleep(frees=(0, 1))
        done = self.run_block()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("win_run.sh: waited 10 s for a Windows slot", done.stderr)
        self.assertNotIn("waited", self.run_block().stderr, "a run that did not wait says nothing")


class WinRunWaitRow(unittest.TestCase):
    # why: D1220-2b96 A; one "wait win-slot" row per run, the Mac-side and the Windows-side waits together
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tsv, self.waits, self.log = self.tmp / "timings.tsv", self.tmp / "waits", self.tmp / "run.log"
        self.script = self.tmp / "row.sh"
        self.script.write_text(
            f'set -euo pipefail\nROOT="{ROOT}"\nsource "$ROOT/tools/hosts/profile_tables_guard.sh"\n'
            f'source "$ROOT/factory/pipeline/step_timings.sh"\n{block_of(WIN_RUN.read_text(), "wait row")}\n'
            'wait_row "$1" "$2"\n'
        )

    def row(self, log: Path, mac: str, **env: str) -> list[str]:
        full = {**os.environ, "HART_STEP_TIMINGS_LOG": str(self.tsv), "HART_TIMINGS_HOST": "", **env}
        subprocess.run(["/bin/bash", str(self.script), str(log), mac], check=True, env=full, timeout=30)
        return self.tsv.read_text(encoding="utf-8").splitlines()[-1].split("\t")

    def test_the_row_adds_both_waits_names_the_run_and_feeds_the_waits_file(self) -> None:
        self.log.write_text("--- x\nwin_run.sh: waited 20 s for a Windows slot\nALL PASSED\n", encoding="utf-8")
        cols = self.row(self.log, "5", HART_RUN_ID="r1", HART_RUN_WAITS=str(self.waits))
        self.assertEqual((cols[1], cols[2], cols[3], cols[4], cols[10]), ("wait", "win-slot", "25", "ok", "run=r1"))
        self.assertEqual(self.waits.read_text(encoding="utf-8").split(), ["25"])

    def test_no_log_and_no_run_still_writes_a_row_without_a_run_word(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ("HART_RUN_ID", "HART_RUN_WAITS")}
        with mock.patch.dict(os.environ, env, clear=True):
            cols = self.row(Path("/dev/null"), "0")
        self.assertEqual((cols[2], cols[3], cols[10]), ("win-slot", "0", ""))
        self.assertFalse(self.waits.exists())

    def test_the_row_names_the_host_after_the_run_word(self) -> None:
        self.assertEqual(
            self.row(Path("/dev/null"), "0", HART_RUN_ID="r2", HART_TIMINGS_HOST="mac")[10], "run=r2 host=mac"
        )
        env = {k: v for k, v in os.environ.items() if k != "HART_RUN_ID"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.row(Path("/dev/null"), "0", HART_TIMINGS_HOST="cloud")[10], "host=cloud")


def block_of(text: str, marker: str) -> str:
    """The lines between "# --- <marker>" and "# --- end <marker>" in `text` (win_run.sh or its --print-script)."""
    return text.split(f"# --- {marker}", 1)[1].split(f"# --- end {marker}", 1)[0].split("\n", 1)[1]


class WinRunFetch(unittest.TestCase):
    """The fetch into the box's shared clone: the run's commit and origin/main, so check.sh's changed paths (the diff
    from the merge base with origin/main) are the branch's own. Rendered with --print-script and run alone against a
    scratch origin, with a fake flock where there is none."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, work, self.clone = self.tmp / "origin.git", self.tmp / "work", self.tmp / "clone"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        if not FLOCK:
            (self.bin / "flock").write_text('#!/bin/sh\nshift\nexec "$@"\n')
            (self.bin / "flock").chmod(0o755)
        g = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(work), *g, "commit", "-q", "--allow-empty", "-m", "c1"], check=True)
        subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
        subprocess.run(["git", "clone", "-q", str(origin), str(self.clone)], check=True)  # origin/main at c1
        subprocess.run(["git", "-C", str(work), *g, "commit", "-q", "--allow-empty", "-m", "c2"], check=True)
        subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
        subprocess.run(["git", "-C", str(work), *g, "commit", "-q", "--allow-empty", "-m", "branch"], check=True)
        subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:refs/heads/agent/x"], check=True)
        self.main_sha, self.branch_sha = (self.rev(work, r) for r in ("HEAD^", "HEAD"))
        env = dict(os.environ, HART_WIN_SSH="nobody@example.invalid")
        script = subprocess.run(
            ["bash", str(WIN_RUN), "--print-script", "--", "true"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        rendered = self.rev(ROOT, "HEAD")  # --print-script fills in this checkout's HEAD
        self.block = self.tmp / "fetch.sh"
        self.block.write_text(
            f'set -euo pipefail\nmain="{self.clone}"\n{block_of(script, "fetch").replace(rendered, self.branch_sha)}\n'
        )

    @staticmethod
    def rev(repo: Path, ref: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", ref], check=True, capture_output=True, text=True
        ).stdout.strip()

    def test_the_run_commit_and_origin_main_are_fetched(self) -> None:
        done = subprocess.run(
            ["bash", str(self.block)],
            capture_output=True,
            text=True,
            timeout=60,
            env=dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}"),
        )
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(self.main_sha, self.rev(self.clone, "origin/main"))
        self.assertEqual(
            "commit",
            subprocess.run(
                ["git", "-C", str(self.clone), "cat-file", "-t", self.branch_sha], capture_output=True, text=True
            ).stdout.strip(),
        )


class WinRunMacLock(unittest.TestCase):
    """The mac lock block: at most WIN_RUN_SLOTS remote runs at once from the Mac, a run waiting with a line only when
    every slot is held. Run alone with the slot folders in a temp folder."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lock = self.tmp / "remote.lock"
        self.block = self.tmp / "lock.sh"
        self.block.write_text(
            'set -euo pipefail\nslots="${WIN_RUN_SLOTS:-2}"\n'
            f"{block_of(WIN_RUN.read_text(), 'mac lock')}\n"
            'trap release_lock EXIT\ntake_lock some/branch\necho "TAKEN $lock_dir"\n'
            'cat "$lock_dir/owner"\nsleep "${END_SLEEP:-0}"\nexit "${END_RC:-0}"\n'
        )
        self.env = dict(os.environ, WIN_RUN_LOCK=str(self.lock), WIN_RUN_LOCK_POLL="1", WIN_RUN_LOCK_SAY="60")

    def slot(self, n: int) -> Path:
        return Path(f"{self.lock}.{n}")

    def bash(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["/bin/bash", str(self.block)], capture_output=True, text=True, timeout=30, env={**self.env, **env}
        )

    def start(self, **env: str) -> subprocess.Popen:
        p = subprocess.Popen(
            ["/bin/bash", str(self.block)],
            env={**self.env, **env},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        self.addCleanup(kill_group, p)
        return p

    def hold(self, n: int, pid: int, since: int) -> None:
        self.slot(n).mkdir()
        (self.slot(n) / "owner").write_text(f"{pid} {since} other/branch\n")

    def stand_in(self, name: str, body: str) -> str:
        # why: a PATH for the block with one command of ours first, so a wait is read, not slept through
        folder = self.tmp / "bin"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(f"#!/bin/sh\n{body}\n")
        (folder / name).chmod(0o755)
        return f"{folder}:{os.environ['PATH']}"

    def stop_at_sleep(self) -> tuple[str, Path]:
        seen = self.tmp / "slept"
        return self.stand_in("sleep", f'echo "$1" >>"{seen}"\n[ "$(wc -l <"{seen}")" -lt 2 ] || kill -TERM $PPID'), seen

    def wait_for(self, path: Path) -> None:
        deadline = time.monotonic() + 10
        while not path.exists():
            self.assertLess(time.monotonic(), deadline, f"{path} never appeared")
            time.sleep(0.01)

    def test_two_runs_hold_the_two_slots_at_once(self) -> None:
        release = self.tmp / "release"
        path = self.stand_in("sleep", f'until [ -e "{release}" ]; do /bin/sleep 0.01; done')
        first = self.start(END_SLEEP="1", PATH=path)
        self.wait_for(self.slot(1) / "owner")
        second = self.start(END_SLEEP="1", PATH=path)
        self.wait_for(self.slot(2) / "owner")
        release.touch()
        outs = [p.communicate(timeout=20) for p in (first, second)]
        self.assertEqual([0, 0], [first.returncode, second.returncode], outs)
        taken = sorted(out.split()[1] for out, _ in outs)
        self.assertEqual([str(self.slot(1)), str(self.slot(2))], taken)
        self.assertTrue(all("waiting" not in err for _, err in outs), outs)
        self.assertFalse(self.slot(1).exists() or self.slot(2).exists())

    def test_a_third_run_waits_with_a_line(self) -> None:
        for n in (1, 2):
            self.hold(n, os.getpid(), int(time.time()) - 4000)
        path, seen = self.stop_at_sleep()
        done = self.bash(PATH=path)
        self.assertEqual(-signal.SIGTERM, done.returncode, "the block ended only at its second sleep")
        self.assertEqual(["1", "1"], seen.read_text().split())
        out, err = done.stdout, done.stderr
        self.assertNotIn("TAKEN", out)
        self.assertIn("all 2 remote slots", err)
        self.assertTrue(
            (self.slot(1) / "owner").exists() and (self.slot(2) / "owner").exists(), "the other holders' slots stay"
        )


if __name__ == "__main__":
    unittest.main()
