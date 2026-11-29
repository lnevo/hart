"""tools/ci/shards.py and check.sh's CHECK_SHARD: every queued job runs on exactly one shard (a job with no measured
seconds included), the panels jobs together on shard 1, and the merges the `check` job makes refuse a split that went
wrong."""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from typing import Any, ClassVar

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "ci"))
import shards  # noqa: E402

# their folder is on sys.path under discover
from test_pipeline_manifest import OWN, STATIC, STATIC_ONLY, scratch_check_sh  # noqa: E402


def measured() -> list[str]:
    """The job names of the measured run, in its queue order, and two jobs added since (no seconds)."""
    names = [line.rpartition("\t")[0] for line in shards.WEIGHTS.read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    return names[:40] + ["unit-mimic signal_twin", "unit-new test_brand_new"] + names[40:]


class AssignTest(unittest.TestCase):
    def test_every_job_is_on_exactly_one_shard(self) -> None:
        names = measured()
        weights = shards.read_weights()
        for n in range(1, shards.MAX_SHARDS + 1):
            with self.subTest(n=n):
                picked = [shards.pick(f"{i}/{n}", names, weights) for i in range(1, n + 1)]
                every = sorted(k for p in picked for k in p)
                self.assertEqual(list(range(len(names))), every, "a job on no shard or on two")
                for p in picked:
                    self.assertEqual(sorted(p), p, "a shard's jobs out of queue order")

    def test_the_split_is_the_same_every_time_and_balanced(self) -> None:
        names = measured()
        weights = shards.read_weights()
        a = shards.assign(names, 3, weights)
        self.assertEqual(a, shards.assign(list(names), 3, dict(weights)))
        loads = [sum(weights.get(m, shards.DEFAULT_SECONDS) for m, s in zip(names, a) if s == i) for i in (1, 2, 3)]
        self.assertLess(max(loads) - min(loads), 60, loads)

    def test_the_panels_jobs_stay_together_on_shard_one(self) -> None:
        names = measured()
        a = shards.assign(names, 3, shards.read_weights())
        self.assertEqual({1}, {s for m, s in zip(names, a) if m.startswith("panels-")})
        self.assertEqual([1, 1, 2], shards.assign(["panels-a", "panels-b", "x"], 2, {}))

    def test_unmeasured_jobs_count_the_default(self) -> None:
        self.assertEqual([1, 2, 2], shards.assign(["big", "a", "b"], 2, {"big": 10.0}))
        self.assertEqual([1, 2], shards.assign(["a", "b"], 2, {}), "ties go by name, then to the lowest shard")

    def test_names_that_would_shift_the_places_are_refused(self) -> None:
        """Line k of the names file is job k: a name with a line break makes more lines than jobs, a tab is the
        results files' separator."""
        for names, count, why in ((["a", "b\tc"], 2, "holds a tab"), (["a", ""], 2, "is empty"),
                                  (["a", "b", "c"], 2, "3 job names for 2 queued jobs")):
            with self.subTest(why=why), self.assertRaisesRegex(shards.ShardError, why):
                shards.pick("1/2", names, {}, count)
        self.assertEqual([0], shards.pick("1/2", ["a", "b"], {}, 2))
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stderr(err):
            f = Path(d) / "names"
            f.write_text("a\nb\n", encoding="utf-8")
            self.assertEqual(2, shards.main(["pick", "1/2", str(f), "--count", "3"]))
        self.assertIn("2 job names for 3 queued jobs", err.getvalue())

    def test_a_bad_spec_is_refused(self) -> None:
        for spec in ("", "1", "0/3", "4/3", "1/4", "a/b", "1/3 "):
            with self.subTest(spec=spec), self.assertRaises(shards.ShardError):
                shards.parse_spec(spec)


class MergeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, rel: str, text: str) -> Path:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_stamps_merge_without_the_mtime_cache_or_a_manifest(self) -> None:
        self.write("s1/a-1.json", "{}")
        self.write("s1/filehash.json", "{}")
        self.write("s2/b-2.json", "{}")
        self.write("s2/manifest.json", "{}")
        self.write("s3/a-1.json", "{}")
        got = shards.merge_stamps(self.tmp / "out", [self.tmp / "s1", self.tmp / "s2", self.tmp / "s3"])
        self.assertEqual(2, got)
        self.assertEqual(["a-1.json", "b-2.json"], sorted(p.name for p in (self.tmp / "out").iterdir()))

    def test_stamps_that_differ_or_a_missing_shard_are_refused(self) -> None:
        self.write("s1/a-1.json", "{}")
        self.write("s2/a-1.json", "{\"x\": 1}")
        with self.assertRaisesRegex(shards.ShardError, "two shards with different bytes"):
            shards.merge_stamps(self.tmp / "out", [self.tmp / "s1", self.tmp / "s2"])
        with self.assertRaisesRegex(shards.ShardError, "no such shard stamps folder"):
            shards.merge_stamps(self.tmp / "out", [self.tmp / "s1", self.tmp / "gone"])

    def test_results_join_in_shard_order(self) -> None:
        a = self.write("r1.tsv", "one\tpassed\n")
        b = self.write("r2.tsv", "two\tfailed\nthree\tskipped\n")
        self.assertEqual(3, shards.merge_results(self.tmp / "all.tsv", [a, b]))
        self.assertEqual("one\tpassed\ntwo\tfailed\nthree\tskipped\n", (self.tmp / "all.tsv").read_text())

    def test_results_missing_empty_or_twice_are_refused(self) -> None:
        a = self.write("r1.tsv", "one\tpassed\n")
        for files, why in (([a, self.tmp / "gone.tsv"], "cannot read"), ([a, self.write("e.tsv", "")], "no job"),
                           ([a, self.write("d.tsv", "one\tfailed\n")], "in two shards")):
            with self.subTest(why=why), self.assertRaisesRegex(shards.ShardError, why):
                shards.merge_results(self.tmp / "all.tsv", files)

    def test_the_command_line_says_why_and_exits_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(2, shards.main(["pick", "5/3", str(self.write("n", "x\n"))]))
        self.assertIn("shards.py pick: CHECK_SHARD=5/3", err.getvalue())


class CheckShShardTest(unittest.TestCase):
    """check.sh with CHECK_SHARD in a scratch repo (test_pipeline_manifest.scratch_check_sh) and the real shards.py."""
    tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    s: ClassVar[Any]        # test_check_docs_only.Scratch

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))
        for rel in ("tools/ci/shards.py", "tools/ci/shard_weights.tsv"):
            cls.s.write(rel, (ROOT / rel).read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_check(self, **env: str) -> subprocess.CompletedProcess:
        base = {"STUB_PIN": "", "STUB_STATIC": STATIC, "STUB_OWN": OWN, "FULL": "1", "CHECK_ONLY": STATIC_ONLY}
        return self.s.check_sh(**{**base, **env})

    @staticmethod
    def jobs(done: subprocess.CompletedProcess) -> list[str]:
        return [m.group(1) for m in re.finditer(r"(?m)^--- (\S+) \(\d+s\)$", done.stdout)]

    def test_the_shards_run_every_job_once_and_unset_runs_all(self) -> None:
        whole = self.run_check()
        self.assertEqual(0, whole.returncode, whole.stdout + whole.stderr)
        self.assertNotIn("shard ", whole.stdout)
        every: list[str] = []
        for i in (1, 2):
            done = self.run_check(CHECK_SHARD=f"{i}/2")
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            self.assertIn(f"shard {i}/2: {len(self.jobs(done))} of {len(self.jobs(whole))} queued jobs", done.stdout)
            self.assertEqual("ALL PASSED", done.stdout.splitlines()[-1])
            if i == 1:
                self.assertIn("panels-tables", self.jobs(done))
            every += self.jobs(done)
        self.assertEqual(sorted(self.jobs(whole)), sorted(every))
        self.assertEqual(len(every), len(set(every)), "a job ran on two shards")

    def test_no_job_sees_check_shard(self) -> None:
        """A job's own test runs check.sh in a scratch repo: CHECK_SHARD must not reach it, or that inner run would
        keep only one shard of its own jobs."""
        self.s.write("tools/e.py", "import os\nprint('job sees CHECK_SHARD=' + str(os.environ.get('CHECK_SHARD')))\n")
        done = self.run_check(CHECK_SHARD="1/1", STUB_STATIC=STATIC + "envy python3 tools/e.py\n",
                              CHECK_ONLY=STATIC_ONLY.replace("odd)", "odd|envy)"))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("job sees CHECK_SHARD=None\n", done.stdout)

    def test_a_bad_shard_stops_the_run_before_any_job(self) -> None:
        done = self.run_check(CHECK_SHARD="4/2")
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertIn("STOP: tools/ci/shards.py pick 4/2 failed", done.stderr)
        self.assertEqual([], self.jobs(done))


if __name__ == "__main__":
    unittest.main()
