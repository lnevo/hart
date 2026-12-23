"""factory/ci/shards.py and check.sh's CHECK_SHARD: every queued job runs on exactly one shard (a job with no measured
seconds included), the panels jobs together on shard 1, and the merges the `check` job makes refuse a split that went
wrong."""

from __future__ import annotations

import io
import json
import os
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


def measured() -> list[str]:
    """The job names of the measured run, in its queue order, and two jobs added since (no seconds)."""
    names = [
        line.rpartition("\t")[0]
        for line in shards.WEIGHTS.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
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
        for names, count, why in (
            (["a", "b\tc"], 2, "holds a tab"),
            (["a", ""], 2, "is empty"),
            (["a", "b", "c"], 2, "3 job names for 2 queued jobs"),
        ):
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


class LabelTest(unittest.TestCase):
    def test_jobs_group_by_suite_in_plain_words(self) -> None:
        for name, group in (
            ("panels-schematic", "panels"),
            ("unit-hosts test_deploy_gates.WhatShipsWhere", "hosts tests"),
            ("unit-guards test_pipeline_map", "audit tests"),
            ("unit-guards layout-editor (test_build_layout_le test_le_cutover)", "audit tests"),
            ("unit-schematic test_build_panels", "schematic tests"),
            ("unit-portal", "portal tests"),
            ("unit-jmri test_x", "jmri tests"),
            ("unit-new test_brand_new", "new tests"),
            ("public-text", "static checks"),
            ("portal skipped in CI", "static checks"),
        ):
            with self.subTest(name=name):
                self.assertEqual(group, shards.group_of(name))

    def test_each_shard_names_what_it_alone_runs_then_its_heaviest(self) -> None:
        weights = {
            "panels-a": 20.0,
            "panels-b": 5.0,
            "unit-hosts a": 30.0,
            "unit-hosts b": 30.0,
            "unit-portal": 15.0,
            "unit-mimic": 2.0,
            "lint": 3.0,
        }
        self.assertEqual(
            [
                {"shard": 1, "label": "panels, hosts tests"},
                {"shard": 2, "label": "portal tests, hosts tests, static checks"},
            ],
            shards.labels(2, weights),
        )
        self.assertEqual(["hosts tests, panels, portal tests"], [e["label"] for e in shards.labels(1, weights)])
        self.assertEqual("no measured jobs", shards.labels(3, {"a": 1.0})[2]["label"])

    def test_the_measured_run_gives_three_distinct_labels_panels_on_one(self) -> None:
        got = shards.labels(3, shards.read_weights())
        self.assertEqual([1, 2, 3], [e["shard"] for e in got])
        labels = [e["label"] for e in got]
        self.assertEqual(3, len(set(labels)), labels)
        self.assertIn("panels", labels[0].split(", "), labels)
        self.assertNotIn("panels", ", ".join(labels[1:]), labels)
        for label in labels:
            self.assertRegex(label, r"^[A-Za-z -]+(, [A-Za-z -]+){0,2}$")

    def test_the_command_line_prints_the_matrix_include_json(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, shards.main(["labels"]))
        self.assertEqual(shards.labels(3, shards.read_weights()), json.loads(out.getvalue()))
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(2, shards.main(["labels", "4"]))
        self.assertIn("labels for 4 shards: give 1 to 3", err.getvalue())


class LabelDriftTest(unittest.TestCase):
    WEIGHTS: ClassVar[dict[str, float]] = {"unit-hosts a": 30.0, "unit-portal": 20.0, "unit-hosts b": 10.0}

    def test_labels_split_the_queue_when_given_one(self) -> None:
        self.assertEqual(
            ["hosts tests", "portal tests, hosts tests"], [e["label"] for e in shards.labels(2, self.WEIGHTS)]
        )
        queue = [*self.WEIGHTS, "unit-cats"]
        self.assertEqual(
            ["hosts tests, cats tests", "portal tests, hosts tests"],
            [e["label"] for e in shards.labels(2, self.WEIGHTS, queue)],
        )

    def test_drift_names_the_unlisted_and_the_gone_jobs(self) -> None:
        queue = ["unit-hosts a", "unit-portal", "unit-cats", "unit-cats x", "unit-cats y"]
        planned = shards.labels(2, self.WEIGHTS)[1]["label"]
        got = shards.label_drift("2/2", queue, self.WEIGHTS, planned)
        self.assertIsNotNone(got)
        self.assertEqual(
            "::warning::shard 2/2 runs portal tests, cats tests, not the 'portal tests, hosts tests' its job name "
            "says: shard_weights.tsv has 3 queued jobs not in it (unit-cats, unit-cats x, unit-cats y) and 1 jobs "
            "check.sh no longer queues (unit-hosts b); add or remove those rows",
            got,
        )

    def test_no_warning_when_the_labels_agree_or_there_is_none(self) -> None:
        queue = list(self.WEIGHTS)
        for i, e in enumerate(shards.labels(2, self.WEIGHTS), 1):
            with self.subTest(shard=i):
                self.assertIsNone(shards.label_drift(f"{i}/2", queue, self.WEIGHTS, e["label"]))
                self.assertIsNone(shards.label_drift(f"{i}/2", queue + ["unit-new t"], self.WEIGHTS, ""))

    def test_pick_warns_on_stderr_and_prints_the_same_places(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            names = Path(tmp) / "names"
            queue = [*shards.read_weights(), "unit-new test_a", "unit-new test_b"]
            names.write_text("".join(f"{m}\n" for m in queue), encoding="utf-8")
            runs = []
            for label in ("", "a label no split gives"):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, {shards.LABEL_ENV: label}), redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(0, shards.main(["pick", "2/3", str(names), "--count", str(len(queue))]))
                runs.append((out.getvalue(), err.getvalue()))
        self.assertEqual(runs[0][0], runs[1][0], "the label changed the split")
        self.assertEqual("", runs[0][1])
        self.assertIn("::warning::shard 2/3 runs ", runs[1][1])
        self.assertIn("not the 'a label no split gives'", runs[1][1])
        self.assertIn("2 queued jobs not in it (unit-new test_a, unit-new test_b)", runs[1][1])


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

    def test_the_command_line_says_why_and_exits_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(2, shards.main(["pick", "5/3", str(self.write("n", "x\n"))]))
        self.assertIn("shards.py pick: CHECK_SHARD=5/3", err.getvalue())


def log_line(shard: str, text: str) -> str:
    return f"check shard {shard}: panels, hosts tests\tUNKNOWN STEP\t2026-12-14T19:02:55.5432040Z {text}"


class WeightsTest(unittest.TestCase):
    LOGS: ClassVar[dict[str, str]] = {
        "101": "\n".join(
            [
                log_line("1/3", "--- unit-portal (100s)"),
                log_line("1/3", "##[group]unit-portal (100s, passed)"),
                log_line("2/3", "--- unit-hosts test_a.B (7s)"),
                log_line("2/3", "--- unit-hosts test_c FAILED (90s)"),
                "check\tUNKNOWN STEP\t2026-12-14T19:02:55Z --- unit-cats (50s)",
            ]
        ),
        "102": log_line("3/3", "--- unit-portal (120s)") + "\n" + log_line("3/3", "--- unit-hosts test_a.B (8s)"),
        "103": log_line("2/3", "--- unit-portal (130s)"),
    }

    def test_each_job_gets_its_median_over_the_runs_failed_and_other_jobs_left_out(self) -> None:
        self.assertEqual({"unit-hosts test_a.B": 8.0, "unit-portal": 120.0}, shards.measured_weights(self.LOGS))

    def test_a_log_with_no_job_time_is_refused(self) -> None:
        with self.assertRaisesRegex(shards.ShardError, "run 104: no shard job time"):
            shards.measured_weights({**self.LOGS, "104": log_line("1/3", "--- no job to run")})

    def test_the_command_line_writes_a_file_read_weights_reads_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for run, text in self.LOGS.items():
                (Path(tmp) / f"{run}.log").write_text(text, encoding="utf-8")
                files.append(str(Path(tmp) / f"{run}.log"))
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(0, shards.main(["weights", *files]))
            tsv = Path(tmp) / "w.tsv"
            tsv.write_text(out.getvalue(), encoding="utf-8")
            self.assertEqual(shards.measured_weights(self.LOGS), shards.read_weights(tsv))
        self.assertIn("median over 3 passed `check` runs (101, 102, 103; 128 s over 2 jobs)", out.getvalue())

    def test_the_tracked_file_is_what_weights_wrote(self) -> None:
        head = shards.WEIGHTS.read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(head, r"^# check\.sh job seconds .* written by `shards\.py weights`\.$")


class CheckShShardTest(unittest.TestCase):
    """check.sh with CHECK_SHARD in a scratch repo (test_pipeline_manifest.scratch_check_sh) and the real shards.py."""

    tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    s: ClassVar[Any]  # test_check_docs_only.Scratch

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))
        for rel in ("factory/ci/shards.py", "factory/ci/shard_weights.tsv"):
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

    def test_a_label_the_queue_does_not_give_is_a_warning_not_a_failure(self) -> None:
        done = self.run_check(CHECK_SHARD="1/2", CHECK_SHARD_LABEL="not this shard's label")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("::warning::shard 1/2 runs ", done.stderr)
        self.assertEqual("ALL PASSED", done.stdout.splitlines()[-1])

    def test_unit_portal_is_one_job_per_file_spread_over_the_shards(self) -> None:
        test = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
        for name in ("test_a", "test_b", "test_c"):
            self.s.write(f"www/scripts/tests/{name}.py", test)
            self.addCleanup((self.s.repo / f"www/scripts/tests/{name}.py").unlink)
        only = "^unit-portal "
        whole = self.run_check(CHECK_ONLY=only)
        self.assertEqual(0, whole.returncode, whole.stdout + whole.stderr)
        ran = re.findall(r"(?m)^--- (unit-portal \S+) \(\d+s\)$", whole.stdout)
        self.assertEqual(["unit-portal test_a", "unit-portal test_b", "unit-portal test_c"], sorted(ran))
        every = []
        for i in (1, 2):
            done = self.run_check(CHECK_ONLY=only, CHECK_SHARD=f"{i}/2")
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            every += re.findall(r"(?m)^--- (unit-portal \S+) \(\d+s\)$", done.stdout)
        self.assertEqual(sorted(ran), sorted(every))

    def test_the_per_file_portal_jobs_take_the_kinds_path_gate_verdict(self) -> None:
        test = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
        for name in ("test_a", "test_b"):
            self.s.write(f"www/scripts/tests/{name}.py", test)
            self.addCleanup((self.s.repo / f"www/scripts/tests/{name}.py").unlink)
        portal = r"(?m)^--- (unit-portal \S+) \(\d+s\)$"
        skipped = self.run_check(CHECK_ONLY="^unit-portal ", CHECK_GATE_SKIP="unit-portal")
        self.assertEqual([], re.findall(portal, skipped.stdout))
        self.assertIn("unit-portal test_a", skipped.stdout.split("path gate skipped", 1)[1])
        kept = self.run_check(
            CHECK_ONLY="^unit-portal ", CHECK_GATE_SKIP="unit-portal", CHECK_GATE_KEEP="www/scripts/tests/test_b.py"
        )
        self.assertEqual(["unit-portal test_b"], re.findall(portal, kept.stdout))
        ran = self.run_check(CHECK_ONLY="^unit-portal ", CHECK_GATE_SKIP="unit-hosts")
        self.assertEqual(["unit-portal test_a", "unit-portal test_b"], sorted(re.findall(portal, ran.stdout)))

    def test_a_seed_runs_each_unit_job_in_its_order_and_a_failure_names_the_replay(self) -> None:
        self.s.write("factory/ci/unit_order.py", (ROOT / "factory/ci/unit_order.py").read_text(encoding="utf-8"))
        bad = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('order')\n"
        self.s.write("www/scripts/tests/test_order_bad.py", bad)
        self.addCleanup((self.s.repo / "www/scripts/tests/test_order_bad.py").unlink)
        only = "^unit-portal test_order_bad$"
        done = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="7")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit order: seed 7; replay: python3 factory/ci/unit_order.py --seed 7 discover", done.stdout)
        plain = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="x7")
        self.assertIn("CHECK_TEST_SEED=x7 is not a number", plain.stdout)
        self.assertNotIn("unit order:", plain.stdout)

    def test_the_plan_jobs_map_draw_verdict_replaces_the_gate(self) -> None:
        test = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
        self.s.write("factory/audit/tests/test_pipeline_map_draw.py", test)
        self.s.write("factory/ci/map_draw_gate.py", "print('the gate ran here')\nraise SystemExit(3)\n")
        only = "^unit-guards test_pipeline_map_draw"
        given = self.run_check(CHECK_ONLY=only, CHECK_MAP_DRAW="0:the derived graph differs")
        self.assertEqual(0, given.returncode, given.stdout + given.stderr)
        self.assertRegex(given.stdout, r"(?m)^--- unit-guards test_pipeline_map_draw \(\d+s\)$")
        skip = self.run_check(CHECK_ONLY=only, CHECK_MAP_DRAW="3:the derived graph equals the base's")
        self.assertIn("skipped: the derived graph equals the base's (the plan job's verdict)", skip.stdout)
        for odd in ("", "run", "1:no"):
            done = self.run_check(CHECK_ONLY=only, CHECK_MAP_DRAW=odd)
            self.assertIn("skipped: the gate ran here", done.stdout, odd)

    def test_a_bad_shard_stops_the_run_before_any_job(self) -> None:
        done = self.run_check(CHECK_SHARD="4/2")
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertIn("STOP: factory/ci/shards.py pick 4/2 failed", done.stderr)
        self.assertEqual([], self.jobs(done))


if __name__ == "__main__":
    unittest.main()
