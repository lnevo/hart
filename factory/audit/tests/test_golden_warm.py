"""golden_warm.py: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/agent", "factory/audit/tests")
import golden_warm as W  # noqa: E402
import run_progress  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from test_snapshot_golden import git, write  # noqa: E402


class Warm(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        self.engine = self.repo / "engine.py"
        self.commit({S.GOLDEN_TOML: b"# contract\n", "engine.py": b"v1\n", "www/p.html": b"<p>\n"})
        steps = (
            S.BuildStep(
                "site",
                ("sh", "-c", "mkdir -p {snapshot}/site && cp www/p.html {snapshot}/site/"),
                keep="site",
                inputs=("www/**",),
            ),
        )
        self.gate = G.Gate(self.tmp / "cache", S.Contract(), (self.engine,), S.Build(steps, outputs=lambda copy: []))
        log = mock.patch.dict(os.environ, {run_progress.LOG_ENV: str(self.tmp / "timings.tsv")})
        log.start()
        self.addCleanup(log.stop)

    def commit(self, files: dict[str, bytes]) -> str:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def test_it_builds_main_s_snapshot_once_and_records_its_seconds(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        line = W.warm(self.repo, "HEAD", self.gate)
        self.assertTrue(line.startswith(f"golden warm: {head[:12]} built in "), line)
        self.assertTrue(G.all_ok(self.gate.cache / G.cache_key(head, self.gate.engine)))
        self.assertEqual(f"golden warm: {head[:12]} already cached", W.warm(self.repo, "HEAD", self.gate))
        rows = (self.tmp / "timings.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(1, len(rows))
        self.assertEqual(["golden-warm", "build"], rows[0].split("\t")[1:3])

    def test_a_pr_based_on_the_warmed_commit_finds_its_base_cached(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        W.warm(self.repo, "HEAD", self.gate)
        git(self.repo, "checkout", "-q", "-b", "pr")
        self.commit({"www/p.html": b"<p>two\n"})
        _, notes = G.golden(self.repo, base, self.gate)
        self.assertEqual(f"base {base[:12]}: reused", next(n for n in notes if n.startswith("base ")))

    def test_an_engine_file_that_differs_from_the_commit_s_builds_nothing(self) -> None:
        self.engine.write_text("v2\n", encoding="utf-8")  # why: a main checkout behind or ahead of the commit
        line = W.warm(self.repo, "HEAD", self.gate)
        self.assertEqual(
            f"golden warm: skipped, engine.py here differs from {git(self.repo, 'rev-parse', 'HEAD')[:12]}'s "
            "(the cache key would not match)",
            line,
        )
        self.assertFalse((self.gate.cache).exists() and any(self.gate.cache.iterdir()))

    def test_a_commit_without_the_contract_builds_nothing(self) -> None:
        git(self.repo, "rm", "-q", S.GOLDEN_TOML)
        git(self.repo, "commit", "-q", "-m", "no contract")
        self.assertIn(f"has no {S.GOLDEN_TOML}", W.warm(self.repo, "HEAD", self.gate))

    def test_the_queue_builds_in_a_golden_slot_only_when_needed(self) -> None:
        calls: list[list[str]] = []

        def run(argv: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0)

        lock = self.tmp / "warm.lock"
        self.assertEqual("golden warm: build exit 0", W.queue(self.repo, "HEAD", lock, self.gate, run))
        self.assertEqual(["heavy", "--pool", "golden", "--"], calls[0][2:6])
        self.assertEqual(["build", "--rev", "HEAD"], calls[0][-3:])
        W.warm(self.repo, "HEAD", self.gate)
        self.assertTrue(W.queue(self.repo, "HEAD", lock, self.gate, run).endswith("already cached"))
        self.assertEqual(1, len(calls))

    def test_a_held_lock_means_another_warm_build_waits_or_runs_and_nothing_is_done(self) -> None:
        lock = self.tmp / "warm.lock"
        with lock.open("a") as handle, mock.patch.object(W.subprocess, "Popen") as popen:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.assertEqual(W.BUSY, W.queue(self.repo, "HEAD", lock, self.gate))
            self.capacity()
            self.assertEqual(W.BUSY, W.start(self.repo, "origin/main", self.tmp / "warm.log", lock))
        popen.assert_not_called()
        self.assertFalse(self.gate.cache.exists())

    def capacity(self) -> None:
        (self.repo / W.CAPACITY).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / W.CAPACITY).write_text("", encoding="utf-8")

    def test_start_queues_detached_without_the_run_s_id(self) -> None:
        self.capacity()
        env = {run_progress.RUN_ENV: "r1", run_progress.WAITS_ENV: str(self.tmp / "waits")}
        with mock.patch.dict(os.environ, env), mock.patch.object(W.subprocess, "Popen") as popen:
            line = W.start(self.repo, "origin/main", self.tmp / "warm.log", self.tmp / "warm.lock")
        argv, kw = popen.call_args.args[0], popen.call_args.kwargs
        self.assertEqual(["queue", "--rev", "origin/main"], argv[-3:])
        self.assertTrue(kw["start_new_session"])
        self.assertFalse(set(env) & set(kw["env"]))
        self.assertIn("started for origin/main in the background", line)

    def test_start_without_capacity_py_starts_nothing(self) -> None:
        with mock.patch.object(W.subprocess, "Popen") as popen:
            line = W.start(self.repo, "origin/main", self.tmp / "warm.log", self.tmp / "warm.lock")
        popen.assert_not_called()
        self.assertEqual(f"golden warm: not started, {W.CAPACITY} is missing here", line)


if __name__ == "__main__":
    unittest.main()
