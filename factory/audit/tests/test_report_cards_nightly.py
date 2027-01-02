"""The nightly report card run: archive/history/wiki/projects/rerail.md"""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_code as cc  # noqa: E402
import report_cards_nightly as nightly  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LAST_KEPT = "936a749528f6"
RUBRIC = cc.load_rubric()
TREE = nightly.Tree(ROOT, ROOT, "c" * 40)
DATA = {k: table[0][0] for tables in RUBRIC["data"].values() for k, table in tables.items()}
KEPT_FILES = ("scores.json", "breakdowns.json", "history-points.csv", "drops.csv")
EMPTY_UX: tuple[dict[str, object], ...] = ({"pages": []}, {"slices": {}})


def has_commit(ref: str) -> bool:
    done = subprocess.run(["git", "cat-file", "-e", f"{ref}^{{commit}}"], cwd=ROOT, capture_output=True, check=False)
    return done.returncode == 0


def fails(tree: nightly.Tree, rubric: object) -> tuple[dict, dict]:
    raise RuntimeError("broken")


class Golden(unittest.TestCase):
    @unittest.skipUnless(has_commit(LAST_KEPT), "a shallow clone without the last kept commit")
    def test_restored_grader_gives_the_last_kept_grade(self) -> None:
        card = cc.code_card(cc.commit_files(ROOT, LAST_KEPT, cc.ruff_binary(ROOT)), RUBRIC)
        self.assertEqual(card["grade_point"], 3.906)


class Scoring(unittest.TestCase):
    def score(self, card: str, collect: object) -> dict:
        with mock.patch.dict(nightly.COLLECT, {card: collect}):
            return nightly.score_card(card, TREE, RUBRIC)

    def test_full_data_scores_ten_and_drift_is_left_out(self) -> None:
        got = self.score("data", lambda t, r: (DATA, {}))
        self.assertEqual((got["value"], got["label"]), (10.0, "v2-repo"))
        self.assertNotIn("4 Drift", [a["area"] for a in got["breakdown"]["areas"]])

    def test_agent_experience_is_scored_only_on_all_six_measures(self) -> None:
        best = {k: table[0][0] for tables in RUBRIC["ax"].values() for k, table in tables.items()}
        self.assertEqual(len(best), 6)
        got = self.score("ax", lambda t, r: ({**best, "jobs_merged": 4}, {"errors": {"guards": "OSError"}}))
        self.assertEqual((got["value"], got["label"]), (10.0, "v5"))
        for name in best:
            short = {k: v for k, v in best.items() if k != name}
            with self.subTest(name):
                self.assertIsNone(self.score("ax", lambda t, r, short=short: (short, {}))["value"])

    def test_a_missing_measure_gives_no_value(self) -> None:
        short = {k: v for k, v in DATA.items() if k != "sidecars_pass_share"}
        got = self.score("data", lambda t, r: (short, {}))
        self.assertIsNone(got["value"])
        self.assertIn("sidecars_pass_share", got["breakdown"]["areas"][1]["not_measured"])

    def test_one_failing_card_leaves_the_others(self) -> None:
        cards = {"code": fails, "data": lambda t, r: (DATA, {})}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(nightly.COLLECT, cards):
            line = nightly.nightly(TREE, ["code", "data"], Path(tmp), "2026-01-01")
        self.assertIsNone(line["cards"]["code"]["value"])
        self.assertEqual(line["cards"]["data"]["value"], 10.0)

    def test_a_failing_data_part_keeps_the_other_figures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = nightly.Tree(ROOT, Path(tmp), "c" * 40)
            got, extra = nightly.data_measures(empty, RUBRIC)
        self.assertNotIn("kinds", got)
        self.assertTrue(extra["errors"])

    def test_a_ux_run_of_named_pages_is_no_score(self) -> None:
        with self.assertRaises(cc.MeasureError):
            nightly.ux_areas({"rubric": "ux-6", "slices": {"0": ["/"]}})

    def test_a_ux_run_that_kept_no_result_is_no_score(self) -> None:
        with mock.patch.object(nightly, "run_group", return_value="not cached: a page was not read\n"):
            got = self.score("ux", nightly.ux_measures)
        self.assertEqual((got["value"], got["label"]), (None, "v2-nightly"))

    def test_the_visitor_test_takes_the_place_of_the_two_old_areas(self) -> None:
        old = {k: 10.0 for tables in RUBRIC["ux"].values() for k in tables}
        backup = self.score("ux", lambda t, r: (old, {"errors": {"visitor": "MeasureError"}}))
        self.assertEqual((backup["value"], backup["label"]), (10.0, "v2-nightly"))
        # why: these tables give a share of 0 two points, as they do for the areas replaced
        got = self.score("ux", lambda t, r: ({**old, **dict.fromkeys(nightly.VISITOR, 0.0)}, {}))
        names = [a["area"] for a in got["breakdown"]["areas"]]
        self.assertEqual((got["value"], got["label"], len(names)), (8.4, "v3-visitor", 10))
        for area in nightly.VISITOR_REPLACES:
            self.assertIn(area, RUBRIC["ux"])
            self.assertNotIn(area, names)
        self.assertEqual({k for t in RUBRIC["ux_visitor"].values() for k in t}, set(nightly.VISITOR))

    def test_a_ux_run_without_pages_or_slices_is_no_score(self) -> None:
        facts = {"content_answered_share": 1, "audience_answered_share": 1}
        full = {"rubric": "ux-6", "slices": {"1": ["/"]}, "pages": ["/"], "areas": [], "facts": facts}
        self.assertEqual(nightly.ux_areas(full)["ux_pages"], 1)
        for empty in EMPTY_UX:
            with self.subTest(empty), self.assertRaises(cc.MeasureError):
                nightly.ux_areas({**full, **empty})

    def test_a_catalogue_without_rows_is_no_figure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "factory/data").mkdir(parents=True)
            Path(tmp, "factory/data/entities.csv").write_text("kind,key,master\n")
            self.assertRaises(cc.MeasureError, nightly.catalogue_measures, Path(tmp))

    def test_a_generated_and_field_pair_is_covered_by_its_shared_sidecar(self) -> None:
        def share(*files: str) -> float:
            with tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "factory/data").mkdir(parents=True)
                names = [f for f in files if not f.endswith(".columns.csv")]
                for f in files:
                    Path(tmp, "factory/data", f).write_text("")
                rows = "".join(f"k,id,factory/data/{n} (built)\n" for n in names)
                Path(tmp, "factory/data/entities.csv").write_text(f"kind,key,master\n{rows}")
                return nightly.catalogue_measures(Path(tmp))["csv_masters_with_sidecar_share"]

        self.assertEqual(share("d_generated.csv", "d_field.csv", "d.columns.csv", "e.csv", "e.columns.csv"), 1)
        self.assertEqual(share("d_generated.csv", "d_field.csv", "e.csv", "e.columns.csv"), 1 / 3)
        self.assertEqual(share("d_generated.csv", "d.columns.csv"), 0)

    def test_retired_keys_not_checked_are_no_figure(self) -> None:
        for note, want in (("history checked against c", 0), ("history not checked", None), ("1 not checked: a", None)):
            out = f"check_data: 2 of 2 sidecars pass\ncheck_data: retired keys: 0 problem(s); {note}\n"
            done = subprocess.CompletedProcess([], 0, stdout=out)
            with self.subTest(note), mock.patch.object(nightly.subprocess, "run", return_value=done):
                got = nightly.sidecar_measures(ROOT)
            self.assertEqual((got["sidecars_pass_share"], got.get("retired_key_problems")), (1, want))

    def test_the_line_keeps_no_error_text(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            got = self.score("code", fails)
        self.assertEqual(got["breakdown"]["errors"], {"code": "RuntimeError"})
        self.assertIn("broken", err.getvalue())

    def test_a_run_over_time_is_killed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(subprocess.TimeoutExpired):
            nightly.run_group(["sleep", "30"], Path(tmp), 1)


class Record(unittest.TestCase):
    def line(self, day: str, **cards: float) -> dict:
        return {"date": day, "commit": "c", "rubric": "r", "cards": {k: {"value": v} for k, v in cards.items()}}

    def test_a_second_run_that_night_replaces_and_never_doubles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            nightly.record(folder, self.line("2026-01-01", code=1.0))
            nightly.record(folder, self.line("2026-01-02", code=2.0, data=3.0))
            path = nightly.record(folder, self.line("2026-01-02", code=4.0))
            got = [json.loads(t) for t in path.read_text().splitlines()]
        self.assertEqual([g["date"] for g in got], ["2026-01-01", "2026-01-02"])
        self.assertEqual({k: v["value"] for k, v in got[1]["cards"].items()}, {"code": 4.0, "data": 3.0})

    def test_a_damaged_byte_survives(self) -> None:
        damaged = b'{"date": "2026-01-0\xff\x0b\r'
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / nightly.FILE).write_bytes(damaged + b"\n")
            path = nightly.record(Path(tmp), self.line("2026-01-01", code=1.0))
            self.assertEqual(path.read_bytes().split(b"\n")[0], damaged)

    def test_a_line_of_that_night_without_a_cards_table_is_damaged_and_the_night_is_written_new(self) -> None:
        for damaged in ('{"date": "2026-01-01"}', '{"date": "2026-01-01", "cards": null}'):
            with self.subTest(damaged), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / nightly.FILE).write_text(f"{damaged}\n")
                for value in (1.0, 2.0):
                    path = nightly.record(Path(tmp), self.line("2026-01-01", code=value))
                got = path.read_text().splitlines()
                self.assertEqual((got[0], len(got)), (damaged, 2))
                self.assertEqual(json.loads(got[1])["cards"], {"code": {"value": 2.0}})

    def test_the_old_points_are_not_written(self) -> None:
        kept = [ROOT / "docs/report-cards" / name for name in KEPT_FILES]
        before = [p.read_bytes() for p in kept]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(nightly.COLLECT, {"data": lambda t, r: (DATA, {})}):
            nightly.nightly(TREE, ["data"], Path(tmp), "2026-01-01")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [nightly.FILE])
        self.assertEqual([p.read_bytes() for p in kept], before)


STOPPED = """
import sys
sys.path[:0] = [sys.argv[1]]
import report_cards_nightly as nightly
hang = ["sh", "-c", f"echo $$ > {sys.argv[2]}/pid; sleep 60"]
nightly.run = lambda *a: ""
nightly.checkout_at = lambda repo, ref, into: nightly.Tree(repo, into.parent, "c" * 40)
nightly.COLLECT["ux"] = lambda tree, rubric: (nightly.run_group(hang, tree.checkout, 60), {})
sys.exit(nightly.main(["--only", "ux"]))
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_until(done: Callable[[], bool], seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        time.sleep(0.05)
    return done()


class Main(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        env = mock.patch.dict(os.environ, {"HART_REPORT_CARDS_CACHE": folder.name, "GIT_DIR": "/nowhere"})
        env.start()
        self.addCleanup(env.stop)

    def test_the_git_variables_of_the_caller_are_dropped(self) -> None:
        seen: list[str] = []

        def first(*_: object) -> str:
            seen.extend(k for k in os.environ if k.startswith("GIT_"))
            raise cc.MeasureError("stop here")

        with mock.patch.object(nightly, "run", side_effect=first) as git:
            self.assertEqual(nightly.main(["--only", "data"]), 2)
        git.assert_called_once()
        self.assertEqual(seen, [])

    def test_a_second_run_says_so_and_ends(self) -> None:
        line = {"commit": "c", "cards": {}}
        runs, second = [], []

        def body(*_: object) -> dict:
            runs.append(1)
            if len(runs) == 1:
                second.append(nightly.main(["--only", "data"]))
            return line

        err = io.StringIO()
        with (
            mock.patch.object(nightly, "run", return_value=""),
            mock.patch.object(nightly, "checkout_at", return_value=TREE),
            mock.patch.object(nightly, "nightly", side_effect=body),
            contextlib.redirect_stderr(err),
        ):
            self.assertEqual(nightly.main(["--only", "data"]), 0)
            self.assertEqual((len(runs), second), (1, [2]))
            self.assertIn("another run", err.getvalue())
            self.assertEqual(nightly.main(["--only", "data"]), 0)

    @unittest.skipUnless(os.name == "posix", "no SIGTERM to a process group here")
    def test_sigterm_kills_the_group_and_removes_the_clone(self) -> None:
        temp = self.folder / "temp"
        temp.mkdir()
        cmd = [sys.executable, "-c", STOPPED, str(ROOT / "factory/agent"), str(self.folder)]
        env = {**os.environ, "TMPDIR": str(temp), "PYTHONPATH": str(ROOT / "tools/hartlib/src")}
        pid = self.folder / "pid"
        with subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
            self.assertTrue(wait_until(lambda: pid.is_file() and bool(pid.read_text().strip())))
            child = int(pid.read_text())
            proc.terminate()
            proc.wait(20)
        try:
            self.assertTrue(wait_until(lambda: not alive(child), 2))
            self.assertEqual(list(temp.iterdir()), [])
        finally:
            if alive(child):
                os.killpg(child, signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
