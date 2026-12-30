"""golden_warm.py: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import fcntl
import os
import sys
import tempfile
import time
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
from test_snapshot_golden import git, new_repo, write  # noqa: E402


class Warm(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = new_repo(self.tmp)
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
        self.assertTrue(G.all_ok(G.entry(self.repo, head, self.gate.cache, self.gate.engine)))
        self.assertEqual(f"golden warm: {head[:12]} already cached", W.warm(self.repo, "HEAD", self.gate))
        rows = [r.split("\t") for r in (self.tmp / "timings.tsv").read_text(encoding="utf-8").splitlines()]
        warm = [r for r in rows if r[1] == W.RUNNER]
        self.assertEqual(1, len(warm))
        self.assertEqual(["golden-warm", "build"], warm[0][1:3])
        # why: lane T6a; the build's own step rows (snapshot_golden.record_steps), one per step it ran
        self.assertEqual(
            [["golden", "site", "ok", "built"]], [[r[1], r[2], r[4], r[5]] for r in rows if r[1] == G.RUNNER]
        )

    def test_an_engine_file_that_differs_from_the_commit_s_builds_nothing(self) -> None:
        self.engine.write_text("v2\n", encoding="utf-8")  # why: a main checkout behind or ahead of the commit
        line = W.warm(self.repo, "HEAD", self.gate)
        self.assertEqual(
            f"golden warm: skipped, engine.py here differs from {git(self.repo, 'rev-parse', 'HEAD')[:12]}'s "
            "(the cache key would not match)",
            line,
        )
        self.assertFalse((self.gate.cache).exists() and any(self.gate.cache.iterdir()))

    def slot(self, script: str, timeout: float = 30.0) -> W.Slot:
        # why: a stand-in for capacity.py heavy --pool golden -- golden_warm.py build: a python3 -c script
        return W.Slot(lambda _src, commit: [sys.executable, "-c", script, commit], timeout, self.tmp / "warm.log")

    def test_a_hung_build_is_killed_its_locks_go_free_and_a_row_is_logged(self) -> None:
        golden_lock = self.tmp / "golden.lock"  # why: stands in for the golden-pool lock capacity.py holds
        hang = (
            f"import fcntl, os, time; f = open({str(golden_lock)!r}, 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
            "os.fork() or time.sleep(60); time.sleep(60)"
        )
        warm_lock = self.tmp / "warm.lock"
        began = time.monotonic()
        code, said = W.queue(self.repo, "HEAD", warm_lock, self.gate, self.slot(hang, timeout=1.0))
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(1, code)
        self.assertIn("killed after 1 s", said[-1])
        for lock in (golden_lock, warm_lock):
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # why: raises if a killed child still held it
        row = (self.tmp / "warm.log").read_text(encoding="utf-8")
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertRegex(
            row, rf"^\d{{4}}-\d\d-\d\dT\S+ golden warm: timed out: rev {head} \(HEAD\), limit 1 s, build killed\n$"
        )

    def test_a_failed_or_killed_warm_leaves_make_ready_to_build_its_base_as_before(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        code, _ = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, self.slot("raise SystemExit(4)"))
        self.assertEqual(1, code)
        # why: a killed build's leftover
        work = self.gate.cache / f".{G.entry(self.repo, base, self.gate.cache, self.gate.engine).name}.999999"
        (work / "site").mkdir(parents=True)
        git(self.repo, "checkout", "-q", "-b", "pr")
        self.commit({"www/p.html": b"<p>two\n"})
        lines, notes, _ = G.golden(self.repo, base, self.gate)
        self.assertEqual(["changed site/p.html (bytes)"], lines)
        self.assertTrue(next(n for n in notes if n.startswith("base ")).startswith(f"base {base[:12]}: built in "))

    def capacity(self) -> None:
        (self.repo / W.CAPACITY).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / W.CAPACITY).write_text("", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
