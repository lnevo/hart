from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status")
import ctx_trial  # noqa: E402

NOW = datetime.fromisoformat("2026-12-14T12:00:00-05:00")


def runner(out: str, calls: list):
    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    return run


class CtxTrialCacheTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.cache = self.dir / "ctx.json"
        self.script = self.dir / "ctx_measure.py"
        self.script.write_text("")

    def seed(self, at: datetime, rows=None):
        self.cache.write_text(json.dumps({"fetched": at.isoformat(), "rows": rows or [{"day": "2026-12-10"}]}))

    def test_a_missing_field_reads_as_zero(self):
        row = ctx_trial.day_row({"day": "2026-12-10", "turns": 5, "cost": 9.0})
        self.assertEqual((row["big_turns"], row["cold"], row["compactions"], row["tokens"]), (0, 0, 0, 0))
        self.assertEqual(row["turns"], 5)

    def test_a_fresh_cache_is_not_rerun(self):
        self.seed(NOW - timedelta(minutes=10))
        calls: list = []
        got = ctx_trial.refresh(NOW, self.cache, self.script, runner("", calls))
        self.assertEqual(calls, [])
        self.assertEqual(got["rows"][0]["day"], "2026-12-10")

    def test_a_stale_cache_is_rerun_to_tomorrow_and_saved(self):
        self.seed(NOW - timedelta(minutes=31))
        calls: list = []
        got = ctx_trial.refresh(NOW, self.cache, self.script, runner('{"day":"2026-12-11","turns":3}\n', calls))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2:], ["--since", "2026-12-10", "--until", "2026-12-15", "--daily"])
        self.assertEqual(got["rows"][0]["turns"], 3)
        self.assertEqual(json.loads(self.cache.read_text())["rows"][0]["day"], "2026-12-11")

    def test_a_failed_run_keeps_the_old_cache(self):
        self.seed(NOW - timedelta(hours=2))

        def boom(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 1)

        got = ctx_trial.refresh(NOW, self.cache, self.script, boom)
        self.assertEqual(got["rows"][0]["day"], "2026-12-10")
        self.assertEqual(json.loads(self.cache.read_text())["rows"][0]["day"], "2026-12-10")

    def test_bad_output_keeps_the_old_cache(self):
        self.seed(NOW - timedelta(hours=2))
        got = ctx_trial.refresh(NOW, self.cache, self.script, runner("{not json\n", []))
        self.assertEqual(got["rows"][0]["day"], "2026-12-10")

    def test_no_script_means_no_run_and_no_data_when_there_is_no_cache(self):
        got = ctx_trial.block(NOW, True, self.cache, self.dir / "absent.py")
        self.assertEqual(got["rows"], [])
        self.assertEqual(
            (got["baseline_from"], got["baseline_to"], got["trial"]), ("2026-12-10", "2026-12-13", "2026-12-15")
        )

    def test_a_no_sample_build_only_reads_the_cache(self):
        self.seed(NOW - timedelta(hours=5))
        got = ctx_trial.block(NOW, False, self.cache, self.script)
        self.assertEqual(got["rows"][0]["day"], "2026-12-10")


def ready(at: str, code: int) -> dict:
    return {"at": at, "kind": "ready", "exit": code, "branch": "agent/claude/x"}


class ProcessRowsTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.log = self.dir / "session-events.log"
        self.log.write_text(
            "2026-12-12T08:00:00-05:00\tbc113925\thart-6e\tnew\n"
            "2026-12-12T09:00:00-05:00\tc9bba60d\thart-10\tcleared\n"
            "not a line\n"
            "2026-12-14T09:00:00-05:00\tc9bba60d\thart-10\tcleared\n"
            "2026-12-14T23:30:00-05:00\tc9bba60d\thart-10\tcleared\n"
        )

    def rows(self, evs, log=None):
        got = ctx_trial.process_rows(evs, log or self.log, NOW.date())
        return {r["day"]: r for r in got}

    def test_every_day_from_the_baseline_to_today_has_a_row(self):
        self.assertEqual(list(self.rows([])), [f"2026-12-{d}" for d in range(10, 15)])

    def test_clears_count_per_local_day_and_days_before_the_log_are_none(self):
        rows = self.rows([])
        self.assertEqual([rows[d]["clears"] for d in sorted(rows)], [None, None, 1, 0, 2])

    def test_no_clears_log_means_no_clears_recorded(self):
        rows = self.rows([], self.dir / "absent.log")
        self.assertTrue(all(r["clears"] is None for r in rows.values()))

    def test_ready_runs_split_by_exit_and_days_before_the_first_run_are_none(self):
        evs = [
            ready("2026-12-13T10:00:00-05:00", 0),
            ready("2026-12-14T10:00:00-05:00", 0),
            ready("2026-12-14T11:00:00-05:00", 1),
            ready("2026-12-14T12:00:00-05:00", 2),
            {"at": "2026-12-11T10:00:00-05:00", "kind": "remote", "exit": 0},
        ]
        rows = self.rows(evs)
        self.assertEqual((rows["2026-12-12"]["ready_ok"], rows["2026-12-12"]["ready_fail"]), (None, None))
        self.assertEqual((rows["2026-12-13"]["ready_ok"], rows["2026-12-13"]["ready_fail"]), (1, 0))
        self.assertEqual((rows["2026-12-14"]["ready_ok"], rows["2026-12-14"]["ready_fail"]), (1, 2))


class CtxRowsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_ratios_use_summed_numerators_and_a_missing_day_is_zero(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,f1:String,REPO:'',out:()=>''};"
            + js
            + ";const T={baseline_from:'2026-12-10',baseline_to:'2026-12-11',trial:'2026-12-15',rows:["
            "{day:'2026-12-10',turns:10,cost:100,tokens:2000000,big_turns:5,big_cost:80,cold:2},"
            "{day:'2026-12-12',turns:10,cost:300,tokens:1000000}]};"
            "console.log(JSON.stringify(window.Work.ctxRows(T,'2026-12-12')))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        rows = {r["day"]: r for r in got["rows"]}
        self.assertEqual(list(rows), ["2026-12-10", "2026-12-11", "2026-12-12"])
        self.assertEqual(rows["2026-12-10"]["pctTurns"], 50)
        self.assertEqual(rows["2026-12-10"]["pctCost"], 80)
        self.assertEqual(rows["2026-12-11"]["turns"], 0)
        self.assertIsNone(rows["2026-12-11"]["pctTurns"], "no turns, no point")
        self.assertEqual(rows["2026-12-12"]["pctTurns"], 0, "a missing big_turns reads as 0")
        self.assertTrue(rows["2026-12-12"]["partial"])
        self.assertEqual(got["days"], 2)
        self.assertEqual(got["base"]["pctTurns"], 50, "5 of 10 turns over the two baseline days")
        self.assertEqual(got["base"]["cold"], 1, "mean of 2 and 0")
        self.assertEqual(got["base"]["tokensM"], 1)


if __name__ == "__main__":
    unittest.main()
