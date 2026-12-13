"""Faults on main scored by cause (agent_outcomes.py): wiki/projects/repo-trim.md, lane CC."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import agent_outcomes as ao  # noqa: E402
import report_cards_recent as recent  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

Seen = ao.Seen
NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
TEST = "test:test_agent_docs_growth.GrowthTests.test_no_base_cannot_pass"
# why: the failure annotations of red main runs 48254200063 and 49015818942, as GitHub gave them
SHARD_NOTES = [
    {"annotation_level": "failure", "title": "", "message": "Process completed with exit code 1."},
    {
        "annotation_level": "failure",
        "title": "check.sh job unit-guards test_agent_docs_growth failed",
        "message": "FAIL: test_no_base_cannot_pass (test_agent_docs_growth.GrowthTests.test_no_base_cannot_pass)\n"
        "Traceback (most recent call last):\nFAILED (failures=1)",
    },
    {"annotation_level": "warning", "title": "", "message": "FAIL: test_w (mod.C.test_w) is only a warning"},
]
GUARD_NOTES = [{"annotation_level": "failure", "title": "guard habits failed", "message": 'its log is under "--- x"'}]
SHARD = {"name": "check shard 2/3: jmri tests, hosts tests, audit tests", "steps": ["Run ./factory/check.sh"]}
ROLLUP = {"name": "check", "steps": ["The guards and every shard passed"]}


def red(at: str, sha: str, *keys: str, infra: bool = False) -> ao.Seen:
    return Seen(f"2026-12-{at}Z", sha, dict.fromkeys(keys, infra))


def green(at: str, sha: str) -> ao.Seen:
    return Seen(f"2026-12-{at}Z", sha, None)


def ledger(*seen: ao.Seen, proven: bool = True) -> dict:
    return ao.ledger(seen, lambda *_a: proven)


class Keys(unittest.TestCase):
    def test_a_failed_test_gives_its_dotted_id_and_warnings_are_left_out(self) -> None:
        self.assertEqual(ao.job_keys(SHARD, SHARD_NOTES, True), {TEST: False})

    def test_an_older_python_that_prints_only_the_class_gets_the_test_name_added(self) -> None:
        notes = [{"annotation_level": "failure", "message": "ERROR: test_x (pkg.mod.Case)"}]
        self.assertEqual(ao.job_keys(SHARD, notes, False), {"test:pkg.mod.Case.test_x": False})

    def test_a_guard_failure_gives_the_guard_by_title_or_by_its_log_line(self) -> None:
        self.assertEqual(ao.job_keys({"name": "guards"}, GUARD_NOTES, False), {"guard:habits": False})
        notes = [{"annotation_level": "failure", "message": "--- py-sizes FAILED (2s)"}]
        self.assertEqual(ao.job_keys({"name": "guards"}, notes, False), {"guard:py-sizes": False})

    def test_anything_else_is_the_job_without_its_shard_and_the_failed_step(self) -> None:
        got = ao.job_keys(SHARD, SHARD_NOTES[:1], False)
        self.assertEqual(got, {"step:check shard/Run ./factory/check.sh": False})
        setup = {"name": "check shard 1/3", "steps": ["Run actions/checkout@abc", "Set up job"]}
        got = ao.job_keys(setup, [], False)
        self.assertEqual(got, {"step:check shard/Run actions/checkout@abc": True, "step:check shard/Set up job": True})

    def test_the_check_jobs_roll_up_adds_no_key_beside_another_failed_job(self) -> None:
        self.assertEqual(ao.job_keys(ROLLUP, [], True), {})
        self.assertEqual(ao.job_keys(ROLLUP, [], False), {"step:check/The guards and every shard passed": False})


class Ledger(unittest.TestCase):
    def test_a_fault_is_open_until_a_later_green_run_proves_it_fixed(self) -> None:
        state = ledger(red("09T07:46:45", "c6ed", TEST), green("09T09:00:00", "aaaa"), proven=False)
        self.assertEqual(ao.fault_measures(state, NOW, 7)["main_red_open"], 1)
        state = ledger(red("09T07:46:45", "c6ed", TEST), green("09T11:48:16", "67ff"))
        self.assertEqual((state[TEST].open, state[TEST].closed), ("", [("2026-12-09T11:48:16Z", "fixed")]))
        self.assertEqual(
            ao.fault_measures(state, NOW, 7), {"main_red_open": 0, "main_red_recurrences": 0, "main_red_loops": 0}
        )

    def test_a_green_rerun_of_the_failed_commit_is_a_flake_and_a_second_fail_a_recurrence(self) -> None:
        state = ledger(red("12T10:00:00", "aaaa", TEST), green("12T10:30:00", "aaaa"), proven=False)
        self.assertEqual(state[TEST].closed, [("2026-12-12T10:30:00Z", "flake")])
        state = ledger(
            red("12T10:00:00", "aaaa", TEST),
            green("12T10:30:00", "aaaa"),
            red("12T18:00:00", "bbbb", TEST),
            proven=False,
        )
        self.assertEqual((state[TEST].open, state[TEST].recurred), ("bbbb", ["2026-12-12T18:00:00Z"]))

    def test_a_recurrence_the_same_day_counts_and_scores_worse_than_a_new_fault(self) -> None:
        state = ledger(red("13T08:00:00", "aaaa", TEST), green("13T09:00:00", "bbbb"), red("13T10:00:00", "cccc", TEST))
        got = ao.fault_measures(state, NOW, 7)
        self.assertEqual((got["main_red_open"], got["main_red_recurrences"]), (1, 1))
        new = ao.fault_measures(ledger(red("13T10:00:00", "cccc", TEST)), NOW, 7)
        self.assertEqual((new["main_red_open"], new["main_red_recurrences"]), (1, 0))

    def test_two_recurrences_in_20_days_are_a_loop_that_takes_the_bands_bottom(self) -> None:
        seen = [red("01T08:00:00", "a1", TEST), green("01T09:00:00", "a2"), red("02T08:00:00", "a3", TEST)]
        seen += [green("02T09:00:00", "a4"), red("03T08:00:00", "a5", TEST), green("03T09:00:00", "a6")]
        got = ao.fault_measures(ledger(*seen), NOW, 7)
        self.assertEqual(got, {"main_red_open": 0, "main_red_recurrences": 2, "main_red_loops": 1})

    def test_several_causes_in_one_red_run_close_each_on_its_own(self) -> None:
        both = Seen("2026-12-12T10:00:00Z", "aaaa", {TEST: False, "guard:habits": False})
        state = ao.ledger([both, green("12T11:00:00", "bbbb")], lambda key, *_a: key == TEST)
        self.assertEqual(sorted(k for k, st in state.items() if st.open), ["guard:habits"])

    def test_an_accept_row_closes_the_key_and_a_later_fail_is_a_recurrence(self) -> None:
        seen = [red("12T10:00:00", "aaaa", "step:check/Light checks"), Seen("2026-12-12T23:59:59Z", "", None, "x")]
        self.assertTrue(ledger(*seen, proven=False)["step:check/Light checks"].open)
        seen[1] = seen[1]._replace(accept="step:check/Light checks")
        state = ledger(*seen, red("13T01:00:00", "bbbb", "step:check/Light checks"), proven=False)
        self.assertEqual(state["step:check/Light checks"].recurred, ["2026-12-13T01:00:00Z"])

    def test_a_fault_still_open_is_carried_past_the_runs_read_and_closes_only_once_proven(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kept = Path(tmp) / "open.json"
            ao.write_open(kept, ledger(red("01T08:00:00", "aaaa", "step:check/Light checks"), proven=False))
            carried = ao.read_open(kept)
            self.assertEqual(carried, [red("01T08:00:00", "aaaa", "step:check/Light checks")])
            state = ledger(*carried, green("13T08:00:00", "bbbb"), proven=False)
            self.assertEqual(ao.fault_measures(state, NOW, 7)["main_red_open"], 1)
            ao.write_open(kept, ledger(*carried, green("13T08:00:00", "bbbb")))
            self.assertEqual(ao.read_open(kept), [])


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


class Proof(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        self.write("factory/ci/guards.sh", "GUARDS=(ruff habits action-pins)\n")
        self.write("pkg/tests/test_mod.py", "class Case:\n    def test_x(self):\n        pass\n")
        self.failed = self.commit("fail")

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def commit(self, msg: str) -> str:
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", msg)
        return git(self.root, "rev-parse", "HEAD")

    def proven(self, key: str, green: str, failed: str | None = None) -> bool:
        return ao.proven(self.root, key, False, failed or self.failed, green)

    def test_a_test_key_closes_on_a_later_green_commit_that_still_holds_the_test(self) -> None:
        green = self.commit("fix")
        self.assertTrue(self.proven("test:test_mod.Case.test_x", green))
        self.write("pkg/tests/test_mod.py", "class Case:\n    def test_y(self):\n        pass\n")
        gone = self.commit("delete the test")
        self.assertFalse(self.proven("test:test_mod.Case.test_x", gone))

    def test_a_test_module_that_failed_to_import_closes_once_the_module_is_in_the_green_tree(self) -> None:
        notes = [{"annotation_level": "failure", "message": "ERROR: test_mod (unittest.loader._FailedTest.test_mod)"}]
        (key,) = ao.job_keys(SHARD, notes, False)
        self.assertEqual(key, "test:unittest.loader._FailedTest.test_mod")
        self.assertTrue(self.proven(key, self.commit("fix the import")))
        self.assertFalse(self.proven("test:unittest.loader._FailedTest.test_gone", self.commit("other")))
        self.assertFalse(self.proven("test:one.dot", self.commit("short key")))

    def test_a_green_run_of_an_older_commit_proves_nothing(self) -> None:
        later = self.commit("later")
        self.assertFalse(self.proven("test:test_mod.Case.test_x", self.failed, later))

    def test_a_delta_guard_closes_only_on_a_commit_that_touches_it_or_its_test(self) -> None:
        self.write("README", "other work\n")
        plain = self.commit("other work")
        self.assertFalse(self.proven("guard:habits", plain))
        self.write("pkg/tests/test_check_yml_trim.py", "# a push to main leaves habits out\n")
        fixed = self.commit("fix habits on push")
        self.assertTrue(self.proven("guard:habits", fixed))
        self.assertFalse(self.proven("guard:retired", fixed))

    def test_a_non_delta_guard_closes_while_it_is_still_a_guard(self) -> None:
        green = self.commit("fix")
        self.assertTrue(self.proven("guard:action-pins", green))
        self.write("factory/ci/guards.sh", "GUARDS=(ruff habits)\n")
        self.assertFalse(self.proven("guard:action-pins", self.commit("guard removed")))

    def test_a_step_key_has_no_reproducing_test_so_green_runs_never_close_it(self) -> None:
        green = self.commit("fix")
        self.assertFalse(self.proven("step:check shard/Run ./factory/check.sh", green))
        self.assertTrue(ao.proven(self.root, "step:check shard/Set up job", True, self.failed, green))


class Shared(unittest.TestCase):
    def test_the_loop_window_is_the_recent_figures_lookback(self) -> None:
        self.assertEqual(ao.LOOP_DAYS, recent.LOOKBACK_DAYS)

    def test_the_rubric_scores_the_new_measures_and_no_longer_scores_red_days_or_review_findings(self) -> None:
        import tomllib

        rubric = tomllib.loads((Path(m2.__file__).with_name("report_cards_v2.toml")).read_text(encoding="utf-8"))
        scored = {k for card in rubric.values() for area in card.values() if isinstance(area, dict) for k in area}
        self.assertLessEqual({"main_red_open", "main_red_recurrences", "allowed_on_retry_share", m2.REVOKES}, scored)
        self.assertFalse(scored & {"main_red_days", "false_block_share", "findings_confirmed_share"})


if __name__ == "__main__":
    unittest.main()
