"""make land's merged-tree guards and the friction series: wiki/projects/clean-merges.md (CM-1)."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import HEAD, LAND, FakeGitHub  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import events  # noqa: E402
import land_conflict  # noqa: E402
import merge_flow  # noqa: E402
import ready_github  # noqa: E402
from ready_text import PrView  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
NUMBER = 12
GUARDS_SH = """#!/usr/bin/env bash
if [[ -e branch.txt ]]; then
  echo "--- other (0s)"; echo "--- new-limit FAILED (0s)"; echo "FAIL branch.txt:1: over the new limit"
  echo "guards FAILED: new-limit"; exit 1
fi
echo "--- new-limit (0s)"; echo "guards passed: new-limit"
"""
# why: guards.sh's CHECK_ONLY and --names, with a ruff that fails
RUFF_GUARDS_SH = """#!/usr/bin/env bash
GUARDS=(ruff habits rulings)
if [[ -n "${CHECK_ONLY:-}" ]]; then
  only=(); for n in "${GUARDS[@]}"; do [[ ! "$n" =~ $CHECK_ONLY ]] || only+=("$n"); done; GUARDS=("${only[@]}")
fi
if [[ "${1:-}" == --names ]]; then printf '%s\\n' "${GUARDS[@]}"; exit 0; fi
code=0
for n in "${GUARDS[@]}"; do
  if [[ $n == ruff ]]; then echo "--- ruff FAILED (0s)"; code=1; else echo "--- $n (0s)"; fi
done
exit $code
"""


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def friction(folder: Path) -> list[dict[str, Any]]:
    return list(events.read(date.min, events.friction_dir(folder)))


class MergedTree(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, self.up, self.repo = self.tmp / "origin.git", self.tmp / "up", self.tmp / "repo"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        sh("git", "clone", "-q", str(origin), str(self.up), cwd=self.tmp)
        for repo in (self.up,):
            sh("git", "config", "user.email", "t@example.invalid", cwd=repo)
            sh("git", "config", "user.name", "t", cwd=repo)
        sh("git", "checkout", "-q", "-b", "main", cwd=self.up)
        self.put("factory/ci/guards.sh", "#!/usr/bin/env bash\necho 'guards passed: none'\n")
        self.put("a.txt", "one\n")
        sh("git", "push", "-q", "-u", "origin", "main", cwd=self.up)
        sh("git", "clone", "-q", str(origin), str(self.repo), cwd=self.tmp)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.repo)
        sh("git", "config", "user.name", "t", cwd=self.repo)

    def put(self, rel: str, text: str) -> None:
        (self.up / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.up / rel).write_text(text, encoding="utf-8")
        sh("git", "add", rel, cwd=self.up)
        sh("git", "commit", "-q", "-m", rel, cwd=self.up)

    def branch(self, rel: str, text: str) -> str:
        sh("git", "checkout", "-q", "-b", "topic", "main", cwd=self.up)
        self.put(rel, text)
        head = sh("git", "rev-parse", "HEAD", cwd=self.up)
        sh("git", "push", "-q", "origin", f"HEAD:refs/pull/{NUMBER}/head", cwd=self.up)
        sh("git", "checkout", "-q", "main", cwd=self.up)
        return head

    def main_moves(self, rel: str, text: str) -> None:
        self.put(rel, text)
        sh("git", "push", "-q", "origin", "main", cwd=self.up)

    def check(self) -> Any:
        return land_conflict.MergedCheck(land_conflict.git_in(self.repo), folder=self.tmp / "merged")

    def test_a_guard_main_added_fails_only_on_the_merged_tree(self) -> None:
        head = self.branch("branch.txt", "mine\n")
        self.main_moves("factory/ci/guards.sh", GUARDS_SH)
        got = self.check()(NUMBER, head)
        self.assertFalse(got.ok, got)
        self.assertEqual(got.failed, ("new-limit",))
        self.assertIn(f"guard(s) failed on the merge of {head[:12]} with origin/main at", got.why)
        self.assertIn("new-limit (log: ", got.why)
        self.assertIn(").\n  FAIL branch.txt:1: over the new limit\nIn the PR's worktree", got.why)
        self.assertNotIn("conflicts with main", got.why, "merge_flow would count it as a collision")
        sh("git", "fetch", "-q", "origin", cwd=self.repo)
        alone = self.tmp / "alone"
        sh("git", "worktree", "add", "-q", "--detach", str(alone), head, cwd=self.repo)
        self.assertEqual(subprocess.run(["bash", "factory/ci/guards.sh"], cwd=alone, capture_output=True).returncode, 0)

    def test_a_clean_merged_tree_passes_and_leaves_no_worktree(self) -> None:
        head = self.branch("other.txt", "mine\n")
        self.main_moves("factory/ci/guards.sh", GUARDS_SH)
        got = self.check()(NUMBER, head)
        self.assertTrue(got.ok, got.why)
        self.assertNotIn(str(self.tmp / "merged"), sh("git", "worktree", "list", cwd=self.repo))
        self.assertFalse((self.tmp / "merged" / f"pr-{NUMBER}").exists())

    def test_a_merge_tree_conflict_fails_closed(self) -> None:
        head = self.branch("a.txt", "branch\n")
        self.main_moves("a.txt", "main\n")
        got = self.check()(NUMBER, head)
        self.assertFalse(got.ok)
        self.assertIn("did not give a clean tree: a.txt", got.why)

    def test_a_failed_fetch_fails_closed(self) -> None:
        head = self.branch("other.txt", "mine\n")
        sh("git", "remote", "set-url", "origin", str(self.tmp / "gone.git"), cwd=self.repo)
        got = self.check()(NUMBER, head)
        self.assertFalse(got.ok)
        self.assertIn("the guards could not run", got.why)

    def test_guards_that_fail_with_no_name_still_refuse(self) -> None:
        head = self.branch("other.txt", "mine\n")
        check = land_conflict.MergedCheck(
            land_conflict.git_in(self.repo), guards=lambda *_: 2, folder=self.tmp / "merged"
        )
        got = check(NUMBER, head)
        self.assertFalse(got.ok)
        self.assertIn("none named, guards.sh exit 2", got.why)

    def ruff_run(self, **over: Any) -> tuple[Any, str]:
        self.main_moves("factory/ci/guards.sh", RUFF_GUARDS_SH)
        head = self.branch("other.txt", "mine\n")
        check = land_conflict.MergedCheck(land_conflict.git_in(self.repo), folder=self.tmp / "merged", **over)
        got = check(NUMBER, head)
        return got, Path(got.log).read_text(encoding="utf-8") if got.log and Path(got.log).exists() else ""

    def test_ruff_is_left_to_ci_and_the_other_guards_run(self) -> None:
        # why: owner 12-21; ruff errors fail in CI only, so a ruff finding never stops make land
        got, log = self.ruff_run()
        self.assertTrue(got.ok, got.why)
        self.assertNotIn("--- ruff", log)
        self.assertIn("--- rulings (0s)", log)
        self.assertIn("ruff: not run on the merged tree; its errors fail in CI only", got.note)

    def test_a_guard_list_that_does_not_come_runs_every_guard(self) -> None:
        got, log = self.ruff_run(only=lambda *_: "")
        self.assertFalse(got.ok)
        self.assertEqual(got.failed, ("ruff",))

    def test_a_tree_a_ci_guards_run_passed_is_not_checked_again(self) -> None:
        # why: owner 12-20 Q4; the guards rerun at make land only when main moved after the PR's CI run
        seen: list[str] = []
        got, log = self.ruff_run(passed=lambda tree: seen.append(tree) or "CI run 42", only=lambda *_: "")
        self.assertTrue(got.ok, got.why)
        self.assertFalse(got.ran)
        self.assertEqual("", log, "no guard ran")
        self.assertIn("CI run 42 passed them on this merged tree", got.note)
        self.assertEqual(1, len(seen))
        self.assertEqual(40, len(seen[0]), "the merged tree's hash")

    def test_a_tree_no_ci_run_passed_runs_the_guards(self) -> None:
        got, _ = self.ruff_run(passed=lambda tree: "", only=lambda *_: "")
        self.assertFalse(got.ok)
        self.assertTrue(got.ran)
        self.assertEqual(got.failed, ("ruff",))


class GuardsPassed(unittest.TestCase):
    def lookup(self, code: int, out: str) -> tuple[str, list[str]]:
        argv: list[str] = []

        def fake(cmd: Any, **_kw: Any) -> subprocess.CompletedProcess[str]:
            argv.extend(cmd)
            return subprocess.CompletedProcess(cmd, code, out, "")

        with mock.patch.object(land_conflict.subprocess, "run", fake):
            return land_conflict.guards_passed("a" * 40), argv

    def test_a_run_from_this_repository_skips_the_guards(self) -> None:
        said, argv = self.lookup(0, "123\n")
        self.assertEqual("CI run 123", said)
        self.assertIn("name=guards-tree-" + "a" * 40, " ".join(argv))
        self.assertIn("head_repository_id == .workflow_run.repository_id", " ".join(argv), "never a fork's run")
        self.assertIn("(.expired | not)", " ".join(argv))

    def test_no_artifact_a_failed_lookup_or_an_odd_answer_runs_them(self) -> None:
        for code, out in ((0, ""), (1, "123"), (0, "not-a-run")):
            with self.subTest(code=code, out=out):
                self.assertEqual("", self.lookup(code, out)[0])

    def test_a_lookup_that_cannot_start_runs_them(self) -> None:
        with mock.patch.object(land_conflict.subprocess, "run", side_effect=OSError("no gh")):
            self.assertEqual("", land_conflict.guards_passed("a" * 40))


class LanderGate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"HART_LAND_LOGS": str(self.tmp / "land")})
        env.start()
        self.addCleanup(env.stop)
        self.asked: list[tuple[int, str, str]] = []

    def run_land(self, gh: FakeGitHub, result: Any) -> tuple[int, str]:
        def check(number: int, head: str, body: str) -> Any:
            self.asked.append((number, head, body))
            return result

        lnd = land_case.lander(gh, events=True, events_folder=self.tmp / "events", merged_check=check)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lnd.land(NUMBER, watch_main=False)
        return code, buf.getvalue()

    def test_a_failed_guard_refuses_to_arm_and_names_the_guard(self) -> None:
        gh = FakeGitHub()
        why = "guard(s) failed on the merge of aaaaaaaaaaaa with origin/main at cccccccccccc: boundaries (log: x)"
        code, out = self.run_land(gh, land_conflict.GuardRun(False, why, ("boundaries",)))
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(f"STOP: {why}. Nothing was merged.", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        self.assertEqual(self.asked[0][:2], (NUMBER, HEAD))
        got = friction(self.tmp / "events")
        self.assertEqual([(e["kind"], e["sub"], e["pr"], e["guards"]) for e in got],
                         [("friction", "merged_tree", NUMBER, "boundaries")])  # fmt: skip

    def test_a_clean_merged_tree_arms(self) -> None:
        gh = FakeGitHub()
        code, out = self.run_land(gh, land_conflict.GuardRun(True, seconds=21))
        self.assertEqual(code, 0, out)
        self.assertIn("guards passed on the merge of aaaaaaaaaaaa with origin/main (21 s)", out)
        self.assertIsNotNone(gh.merge_call())
        self.assertEqual(friction(self.tmp / "events"), [])

    def test_a_tree_ci_passed_is_said_and_arms_with_no_guards_passed_line(self) -> None:
        gh = FakeGitHub()
        note = "guards: not run again; CI run 42 passed them on this merged tree cccccccccccc (main has not moved)"
        code, out = self.run_land(gh, land_conflict.GuardRun(True, note=note, ran=False))
        self.assertEqual(code, 0, out)
        self.assertIn(note, out)
        self.assertNotIn("guards passed on the merge", out)
        self.assertIsNotNone(gh.merge_call())

    def test_each_merged_tree_check_writes_a_land_row_ran_or_hit(self) -> None:
        log = self.tmp / "timings.tsv"
        with mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": str(log), "HART_TIMINGS_HOST": ""}):
            self.run_land(FakeGitHub(), land_conflict.GuardRun(True, seconds=21))
            self.run_land(FakeGitHub(), land_conflict.GuardRun(True, note="x", ran=False))
            self.run_land(FakeGitHub(), land_conflict.GuardRun(False, "guard(s) failed", ("boundaries",), seconds=9))
        rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines() if "\tmerged-tree\t" in r]
        got = [(r[1], r[3], r[4], r[5], r[10]) for r in rows]
        want = [("land", "21", "ok", "ran", f"pr={NUMBER}"), ("land", "0", "ok", "hit", f"pr={NUMBER}")]
        self.assertEqual(got, [*want, ("land", "9", "failed", "ran", f"pr={NUMBER}")])

    def test_ruff_left_to_ci_is_said_and_auto_merge_still_waits_on_check(self) -> None:
        gh = FakeGitHub()
        note = "ruff: not run on the merged tree; its errors fail in CI only"
        code, out = self.run_land(gh, land_conflict.GuardRun(True, note=note))
        self.assertEqual(code, 0, out)
        self.assertIn(note, out)
        call = gh.merge_call()
        self.assertIsNotNone(call)
        self.assertIn("--auto", call, "GitHub merges only once check, which needs the guards job, passes")

    def test_main_red_writes_one_friction_event(self) -> None:
        gh = FakeGitHub(main_conclusion="failure")
        code, out = self.run_land(gh, land_conflict.GuardRun(True))
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual([e["sub"] for e in friction(self.tmp / "events")], ["main_red"])
        self.assertEqual(self.asked, [], "a red main stops before the merged-tree guards")

    def test_a_failed_check_writes_one_friction_event(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": land_case.check("COMPLETED", "FAILURE")}])
        code, out = self.run_land(gh, land_conflict.GuardRun(True))
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        got = friction(self.tmp / "events")
        self.assertEqual([(e["sub"], e["pr"]) for e in got], [("check_failed", NUMBER)], out)


class FrictionSeries(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_each_kind_writes_one_event_in_its_own_folder(self) -> None:
        for sub in events.FRICTION_KINDS:
            events.friction(sub, f"{sub} seen", pr=7, folder=self.tmp)
        got = friction(self.tmp)
        self.assertEqual([(e["kind"], e["sub"], e["pr"]) for e in got],
                         [("friction", s, 7) for s in events.FRICTION_KINDS])  # fmt: skip
        self.assertTrue(all(e["at"] for e in got))
        self.assertEqual(list(events.read(date.min, self.tmp)), [], "the portal's log never sees them")

    def test_once_writes_one_event_per_pr(self) -> None:
        for _ in range(3):
            events.friction("check_failed", "x", pr=7, folder=self.tmp, once=True)
        events.friction("check_failed", "x", pr=8, folder=self.tmp, once=True)
        self.assertEqual([e["pr"] for e in friction(self.tmp)], [7, 8])

    def test_an_unknown_kind_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            events.friction("other", folder=self.tmp)

    def test_events_off_writes_nothing(self) -> None:
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            self.assertIsNone(events.friction("conflict", "x"))

    def test_an_unwritable_folder_is_no_error(self) -> None:
        (self.tmp / "file").write_text("x")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(events.friction("conflict", "x", folder=self.tmp / "file"))
        self.assertIn("friction not written", err.getvalue())

    def test_make_ready_records_a_prs_failed_check_once(self) -> None:
        view = PrView(7, "u", "OPEN", "agent/claude/x", oid="a" * 40, check="FAILURE")
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.tmp)}):
            ready_github.check_friction(view)
            ready_github.check_friction(view)
            ready_github.check_friction(view._replace(check="SUCCESS", number=8))
            ready_github.check_friction(view._replace(state="MERGED", number=9))
        self.assertEqual([(e["sub"], e["pr"]) for e in friction(self.tmp)], [("check_failed", 7)])

    def test_the_check_conclusion_is_read_from_the_rollup(self) -> None:
        rollup = [{"name": "guards", "conclusion": "SUCCESS"}, {"name": "check", "conclusion": "FAILURE"}]
        self.assertEqual(ready_github.check_conclusion(rollup), "FAILURE")
        self.assertEqual(ready_github.check_conclusion(None), "")

    def test_friction_events_leave_the_clean_merge_rows_unchanged(self) -> None:
        day = date(2026, 12, 8)
        merged = [{"number": n, "title": "w", "headRefName": f"b{n}", "mergedAt": "2026-12-08T15:00:00Z",
                   "url": "u", "mergeCommit": {"oid": f"{n:040x}"}} for n in (1, 2)]  # fmt: skip
        land = {"at": "2026-12-08T10:00:00-05:00", "kind": "land", "pr": 1, "exit": 1,
                "text": "STOP: PR #1 conflicts with main: merge origin/main"}  # fmt: skip
        for sub in events.FRICTION_KINDS:
            events.friction(sub, f"STOP: PR #2 conflicts with main ({sub})", pr=2, folder=self.tmp)
        noisy = [land, *friction(self.tmp)]
        _, plain = merge_flow.build([land], [], merged, [], day, 14)
        _, with_friction = merge_flow.build(noisy, [], merged, [], day, 14)
        self.assertEqual(with_friction["days"], plain["days"])
        self.assertEqual((plain["days"][-1]["merges"], plain["days"][-1]["clean"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
