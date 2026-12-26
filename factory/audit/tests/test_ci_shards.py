"""factory/ci/shards.py and check.sh's CHECK_SHARD: every queued job runs on exactly one shard (a job with no measured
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
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import shards  # noqa: E402

# their folder is on sys.path under discover
from test_pipeline_manifest import OWN, STATIC, STATIC_ONLY, scratch_check_sh  # noqa: E402


def queue() -> list[str]:
    """A queue shaped like check.sh's: panels jobs, static steps, the solo unit jobs, the tiny jobs and the kinds' own."""
    solo = [ln for ln in (ROOT / "factory/ci/unit_solo.txt").read_text(encoding="utf-8").splitlines() if ln[:1] != "#"]
    tiny = [f"unit-{kind} tiny" for kind in ("guards", "hosts", "schematic", "portal")]
    return [
        "panels-schematic",
        "panels-cats",
        "panels-tables",
        *tiny,
        *solo,
        "ruff",
        "public-text",
        "unit-jmri",
        "unit-cats",
    ]


class AssignTest(unittest.TestCase):
    def test_every_job_is_on_exactly_one_shard(self) -> None:
        names = queue()
        for n in range(1, shards.MAX_SHARDS + 1):
            with self.subTest(n=n):
                picked = [shards.pick(f"{i}/{n}", names) for i in range(1, n + 1)]
                every = sorted(k for p in picked for k in p)
                self.assertEqual(list(range(len(names))), every, "a job on no shard or on two")
                for p in picked:
                    self.assertEqual(sorted(p), p, "a shard's jobs out of queue order")

    def test_the_split_is_the_same_every_time_and_balanced_by_job_count(self) -> None:
        names = queue()
        a = shards.assign(names, 3)
        self.assertEqual(a, shards.assign(list(names), 3))
        loads = [sum(1 for s in a if s == i) for i in (1, 2, 3)]
        panels = sum(1 for m in names if m.startswith("panels-"))
        self.assertLessEqual(max(loads) - min(loads), panels, loads)

    def test_the_panels_jobs_stay_together_on_shard_one(self) -> None:
        names = queue()
        a = shards.assign(names, 3)
        self.assertEqual({1}, {s for m, s in zip(names, a) if m.startswith("panels-")})
        self.assertEqual([1, 1, 2], shards.assign(["panels-a", "panels-b", "x"], 2))

    def test_every_job_counts_one_and_ties_go_by_name_then_to_the_lowest_shard(self) -> None:
        self.assertEqual([1, 2, 1], shards.assign(["a", "b", "c"], 2))
        self.assertEqual([2, 1], shards.assign(["b", "a"], 2))

    def test_listed_seconds_spread_the_jobs_and_every_job_still_runs_once(self) -> None:
        self.assertEqual([1, 2, 2, 2], shards.assign(["a", "b", "c", "d"], 2, {"a": 30, "b": 20, "c": 5}))
        weights = shards.read_weights(shards.WEIGHTS)
        self.assertTrue(weights)
        a = shards.assign(queue(), 3, weights)
        self.assertEqual(len(queue()), len(a))
        self.assertLessEqual(set(a), {1, 2, 3})
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "w.tsv"
            for text in (None, "# only a header\n"):
                if text:
                    f.write_text(text, encoding="utf-8")
                with mock.patch.object(shards, "WEIGHTS", f), self.assertRaisesRegex(shards.ShardError, "no job"):
                    shards.pick("1/3", ["a"])
            f.write_text("a\t5\na\t6\n", encoding="utf-8")
            with self.assertRaisesRegex(shards.ShardError, "twice"):
                shards.read_weights(f)
            f.write_text("a\tb\t5\n", encoding="utf-8")
            with self.assertRaises(shards.ShardError):
                shards.read_weights(f)
            f.write_text("a job\n", encoding="utf-8")
            with self.assertRaises(shards.ShardError):
                shards.read_weights(f)

    def test_weights_takes_the_middle_of_three_green_runs_and_names_them(self) -> None:
        runs = {"9": [{"a": 10, "b": 50}], "8": [], "7": [{"a": 30}], "6": [{"a": 20}]}
        with (
            mock.patch.object(shards, "gh", return_value="9 8 7 6"),
            mock.patch.object(shards, "shard_times", runs.get),
        ):
            head, *rows = shards.newest_weights().splitlines()
        self.assertIn("`factory/ci/shards.py weights` from runs 9, 7, 6:", head)
        self.assertEqual(["a\t20"], rows)

    def test_weights_drops_a_name_two_shards_ran_and_refuses_an_empty_list(self) -> None:
        runs = {"3": [{"a": 10, "b": 20}, {"b": 20}], "2": [{"a": 10, "b": 20}], "1": [{"a": 10}]}
        with mock.patch.object(shards, "gh", return_value="3 2 1"):
            with mock.patch.object(shards, "shard_times", runs.get):
                self.assertEqual(["a\t10"], shards.newest_weights().splitlines()[1:])
            with mock.patch.object(shards, "shard_times", return_value=[{"quick": 1}]):
                with self.assertRaisesRegex(shards.ShardError, "no job"):
                    shards.newest_weights()

    def test_the_stale_line_warns_past_the_limit_and_never_fails(self) -> None:
        for times, said in (([{"new": 59, "a": 900, "quick": 3}], False), ([{"new": 30}, {"other": 30}], True)):
            with (
                mock.patch.object(shards, "shard_times", return_value=times),
                mock.patch.object(shards, "read_weights", return_value={"a": 900}),
            ):
                self.assertEqual(said, shards.stale_line("1").startswith("::warning::"))
        out = io.StringIO()
        with mock.patch.object(shards, "gh", side_effect=OSError), redirect_stdout(out):
            self.assertEqual(0, shards.main(["stale", "1"]))
        self.assertIn("not looked at", out.getvalue())

    def test_a_run_with_a_shard_that_names_no_job_is_not_looked_at(self) -> None:
        log = "2026-12-26T00:00:00Z ##[group]a (5s, passed)\n"

        def gh(*args: str) -> str:
            return "1 2 3" if "--jq" in args else "" if "/2/" in args[0] else log

        with mock.patch.object(shards, "gh", gh):
            self.assertEqual([], shards.shard_times("9"))
            self.assertIn("not looked at", shards.stale_line("9"))

    def test_a_gh_that_refuses_colour_codes_is_asked_again_with_the_flag(self) -> None:
        def run(cmd: list[str], **_: object) -> subprocess.CompletedProcess:
            ok = "--allow-escape-sequences" in cmd
            return subprocess.CompletedProcess(
                cmd, 0 if ok else 1, "log" if ok else "", "pass --allow-escape-sequences"
            )

        with mock.patch.object(shards.subprocess, "run", run):
            self.assertEqual("log", shards.gh("x"))

    def test_names_that_would_shift_the_places_are_refused(self) -> None:
        """Line k of the names file is job k: a name with a line break makes more lines than jobs, a tab is the
        results files' separator."""
        for names, count, why in (
            (["a", "b\tc"], 2, "holds a tab"),
            (["a", ""], 2, "is empty"),
            (["a", "b", "c"], 2, "3 job names for 2 queued jobs"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(shards.ShardError, why):
                shards.pick("1/2", names, count)
        self.assertEqual([0], shards.pick("1/2", ["a", "b"], 2))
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

    def test_results_join_in_shard_order(self) -> None:
        a = self.write("r1.tsv", "one\tpassed\n")
        b = self.write("r2.tsv", "two\tfailed\nthree\tpassed\n")
        self.assertEqual(3, shards.merge_results(self.tmp / "all.tsv", [a, b]))
        self.assertEqual("one\tpassed\ntwo\tfailed\nthree\tpassed\n", (self.tmp / "all.tsv").read_text())

    def test_results_missing_empty_or_twice_are_refused(self) -> None:
        a = self.write("r1.tsv", "one\tpassed\n")
        for files, why in (
            ([a, self.tmp / "gone.tsv"], "cannot read"),
            ([a, self.write("e.tsv", "")], "no job"),
            ([a, self.write("d.tsv", "one\tfailed\n")], "in two shards"),
            ([a, self.write("s.tsv", "two\tskipped\n")], "tskipped' is not '<name>"),
            ([a, self.write("n.tsv", "two passed\n")], "'two passed' is not"),
            ([a, self.write("b.tsv", "\tpassed\n")], "is not '<name>"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(shards.ShardError, why):
                shards.merge_results(self.tmp / "all.tsv", files)

    def test_a_dropped_result_in_a_non_empty_shard_fails_and_a_whole_set_passes(self) -> None:
        plan1 = self.write("p1.txt", "one\ntwo\nthree\n")
        plan2 = self.write("p2.txt", "four\nfive\n")
        res2 = self.write("r2.tsv", "four\tpassed\nfive\tfailed\n")
        whole = self.write("r1.tsv", "one\tpassed\ntwo\tpassed\nthree\tpassed\n")
        self.assertEqual(5, shards.merge_results(self.tmp / "all.tsv", [whole, res2], [plan1, plan2]))
        for results, plans, why in (
            ("one\tpassed\nthree\tpassed\n", [plan1, plan2], r"no result for \['two'\]"),
            ("one\tpassed\ntwo\tpassed\nthree\tpassed\nsix\tpassed\n", [plan1, plan2], r"no plan for \['six'\]"),
            ("one\tpassed\ntwo\tpassed\nfour\tpassed\n", [plan1, plan2], r"no result for \['three'\]"),
            ("one\tpassed\ntwo\tpassed\nthree\tpassed\n", [plan2, plan1], "planned and passed differ"),
        ):
            with self.subTest(why=why):
                f = self.write("drop.tsv", results)
                with self.assertRaisesRegex(shards.ShardError, why):
                    shards.merge_results(self.tmp / "all.tsv", [f, res2], plans)
        for plans, why in (
            ([plan1], "2 results files"),
            ([self.write("e.txt", ""), plan2], "no job in the shard's planned"),
        ):
            with (
                self.subTest(why=why),
                self.assertRaisesRegex(shards.ShardError, why.replace("2 results", "for 2 results")),
            ):
                shards.merge_results(self.tmp / "all.tsv", [whole, res2], plans)
        twice = self.write("t.txt", "one\none\ntwo\nthree\n")
        with self.assertRaisesRegex(shards.ShardError, "planned twice"):
            shards.merge_results(self.tmp / "all.tsv", [whole, res2], [twice, plan2])

    def test_a_selected_name_that_no_queued_job_ran_fails_the_merge(self) -> None:
        res = self.write("r.tsv", "one\tpassed\ntwo\tpassed\n")
        out = self.tmp / "all.tsv"
        self.assertEqual(2, shards.merge_results(out, [res], selected=self.write("s.txt", "one\ntwo\n")))
        for chosen, why in (
            ("one\ntwo\ntypo\n", r"no result for \['typo'\]"),
            ("one\n", r"no plan for \['two'\]"),
        ):
            with self.subTest(chosen=chosen), self.assertRaisesRegex(shards.ShardError, why):
                shards.merge_results(out, [res], selected=self.write("s.txt", chosen))

    def test_the_command_line_takes_the_selection_file(self) -> None:
        res = self.write("r.tsv", "one\tpassed\n")
        args = ["merge-results", str(self.tmp / "o.tsv"), "--selected"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, shards.main([*args, str(self.write("s.txt", "one\n")), "--", str(res)]))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(2, shards.main([*args, str(self.write("s.txt", "one\ngone\n")), "--", str(res)]))

    def test_the_command_line_takes_the_planned_files_before_a_double_dash(self) -> None:
        plan = self.write("p.txt", "one\n")
        res = self.write("r.tsv", "one\tpassed\n")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                0, shards.main(["merge-results", str(self.tmp / "o.tsv"), "--planned", str(plan), "--", str(res)])
            )
        self.assertIn("merged 1 job results from 1 shards", out.getvalue())
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(
                2,
                shards.main(
                    ["merge-results", str(self.tmp / "o.tsv"), "--planned", str(plan), str(plan), "--", str(res)]
                ),
            )
        self.assertIn("2 planned files for 1 results files", err.getvalue())

    def test_the_command_line_says_why_and_exits_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(2, shards.main(["pick", "5/3", str(self.write("n", "x\n"))]))
        self.assertIn("shards.py pick: CHECK_SHARD=5/3", err.getvalue())


class CheckShShardTest(unittest.TestCase):
    """check.sh with CHECK_SHARD in a scratch repo (test_pipeline_manifest.scratch_check_sh) and the real shards.py."""

    tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    s: ClassVar[Any]  # test_check_docs_only.Scratch

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))
        for rel in (
            "factory/ci/shards.py",
            "factory/ci/shard_weights.tsv",
            "factory/ci/unit_solo.txt",
            "factory/ci/unit_batch.py",
            "factory/ci/unit_order.py",
        ):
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
        done = self.run_check(
            CHECK_SHARD="1/1",
            STUB_STATIC=STATIC + "envy python3 tools/e.py\n",
            CHECK_ONLY=STATIC_ONLY.replace("odd)", "odd|envy)"),
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("job sees CHECK_SHARD=None\n", done.stdout)

    def portal_tests(self, *names: str) -> Path:
        """Portal test files that each add their module name to the returned file when they run; the repo's own
        unit_solo.txt gains `unit-portal test_slow` for the one named so."""
        ran = self.s.repo / "ran.txt"
        ran.write_text("", encoding="utf-8")
        for name in names:
            test = (
                "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                f"        open({str(ran)!r}, 'a').write('{name}\\n')\n"
            )
            self.s.write(f"www/scripts/tests/{name}.py", test)
            self.addCleanup((self.s.repo / f"www/scripts/tests/{name}.py").unlink)
        solo = self.s.repo / "factory/ci/unit_solo.txt"
        was = solo.read_text(encoding="utf-8")
        solo.write_text(was + "unit-portal test_slow\n", encoding="utf-8")
        self.addCleanup(solo.write_text, was, encoding="utf-8")
        return ran

    @staticmethod
    def portal_jobs(done: subprocess.CompletedProcess) -> list[str]:
        return sorted(re.findall(r"(?m)^--- (unit-portal [^\n]*?) \(\d+s\)$", done.stdout))

    def test_tiny_portal_files_share_one_job_and_a_listed_file_keeps_its_own(self) -> None:
        ran = self.portal_tests("test_a", "test_b", "test_c", "test_slow")
        done = self.run_check(CHECK_ONLY="^unit-portal ")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["unit-portal test_slow", "unit-portal tiny"], self.portal_jobs(done))
        self.assertEqual(["test_a", "test_b", "test_c", "test_slow"], sorted(ran.read_text(encoding="utf-8").split()))

    def test_every_portal_test_runs_once_across_the_shards(self) -> None:
        ran = self.portal_tests("test_a", "test_b", "test_slow")
        jobs = []
        for i in (1, 2):
            done = self.run_check(CHECK_ONLY="^unit-portal ", CHECK_SHARD=f"{i}/2")
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            jobs += self.portal_jobs(done)
        self.assertEqual(["unit-portal test_slow", "unit-portal tiny"], sorted(jobs))
        self.assertEqual(["test_a", "test_b", "test_slow"], sorted(ran.read_text(encoding="utf-8").split()))

    def test_a_plan_runs_exactly_the_jobs_it_names_and_no_path_skips_a_kind(self) -> None:
        ran = self.portal_tests("test_a", "test_b", "test_slow")
        only = "^(unit-portal test_slow|unit-portal tiny)$"
        done = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY=only, CHECK_SHARD="1/1")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["unit-portal test_slow", "unit-portal tiny"], self.portal_jobs(done))
        self.assertEqual(["test_a", "test_b", "test_slow"], sorted(ran.read_text(encoding="utf-8").split()))
        ran.write_text("", encoding="utf-8")
        only_slow = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY="^unit-portal test_slow$", CHECK_SHARD="1/1")
        self.assertEqual(["unit-portal test_slow"], self.portal_jobs(only_slow))
        self.assertEqual(["test_slow"], ran.read_text(encoding="utf-8").split())
        self.assertNotIn("path gate", only_slow.stdout)

    def test_check_plan_only_is_check_only_and_check_only_wins(self) -> None:
        self.portal_tests("test_a", "test_slow")
        plan = self.run_check(CHECK_PLAN_ONLY="^unit-portal tiny$", CHECK_ONLY="^unit-portal test_slow$")
        self.assertEqual(["unit-portal test_slow"], self.portal_jobs(plan))
        none = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY="^unit-portal tiny$")
        self.assertEqual(["unit-portal tiny"], self.portal_jobs(none))

    def test_a_shard_writes_the_names_it_kept_and_a_job_never_sees_the_plan_variables(self) -> None:
        planned = self.s.repo / "planned.txt"
        done = self.run_check(CHECK_SHARD="1/2", CHECK_PLANNED_TO=str(planned))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(self.jobs(done), planned.read_text(encoding="utf-8").splitlines())
        self.assertTrue(self.jobs(done))
        self.s.write("tools/e.py", "import os\nprint('sees', [k for k in os.environ if k.startswith('CHECK_P')])\n")
        envy = self.run_check(
            CHECK_ONLY="",
            CHECK_PLAN_ONLY="^envy$",
            CHECK_PLANNED_TO=str(planned),
            STUB_STATIC=STATIC + "envy python3 tools/e.py\n",
        )
        self.assertIn("sees []\n", envy.stdout)
        self.assertEqual(["envy"], planned.read_text(encoding="utf-8").splitlines())
        bad = self.run_check(CHECK_PLANNED_TO=str(self.s.repo / "no/such/dir/p.txt"))
        self.assertEqual(2, bad.returncode)

    def test_a_seed_runs_each_unit_job_in_its_order_and_a_failure_names_the_replay(self) -> None:
        bad = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('order')\n"
        self.s.write("www/scripts/tests/test_order_bad.py", bad)
        self.addCleanup((self.s.repo / "www/scripts/tests/test_order_bad.py").unlink)
        only = "^unit-portal tiny$"
        done = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="7")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn(
            "unit order: seed 7; replay: python3 factory/ci/unit_batch.py --seed 7 www/scripts/tests", done.stdout
        )
        self.assertIn("test_order_bad.T.test_x", done.stdout, "a failure in a shared job names its test file")
        plain = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="x7")
        self.assertIn("CHECK_TEST_SEED=x7 is not a number", plain.stdout)
        self.assertNotIn("unit order:", plain.stdout)

    def test_a_tiny_file_that_ends_the_process_with_0_fails_the_job_and_names_the_files_it_hid(self) -> None:
        quit_early = (
            "import os\nimport unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        os._exit(0)\n"
        )
        fine = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
        self.s.write("www/scripts/tests/test_a_early.py", quit_early)
        self.s.write("www/scripts/tests/test_b_late.py", fine)
        for name in ("test_a_early", "test_b_late"):
            self.addCleanup((self.s.repo / f"www/scripts/tests/{name}.py").unlink)
        for seed in ("", "3"):
            with self.subTest(seed=seed):
                done = self.run_check(CHECK_ONLY="^unit-portal tiny$", CHECK_TEST_SEED=seed)
                self.assertEqual(1, done.returncode, done.stdout + done.stderr)
                self.assertIn("unit batch: FAILED: test_a_early: did not finish", done.stdout)
                if not seed:
                    self.assertIn("unit batch: FAILED: test_b_late: never started", done.stdout)

    def test_a_bad_shard_stops_the_run_before_any_job(self) -> None:
        done = self.run_check(CHECK_SHARD="4/2")
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertIn("STOP: factory/ci/shards.py pick 4/2 failed", done.stderr)
        self.assertEqual([], self.jobs(done))


if __name__ == "__main__":
    unittest.main()
