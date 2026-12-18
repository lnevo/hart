import io
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402
import gh_gate  # noqa: E402
import lane_truth  # noqa: E402
import step_timer  # noqa: E402
import work_projects  # noqa: E402

OFFLINE = "error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com\n"


class GhGate(unittest.TestCase):
    def setUp(self) -> None:
        gh_gate.reset()
        self.addCleanup(gh_gate.reset)

    def fake(self, code: int = 0, err: str = "", raises: BaseException | None = None):
        calls: list[list[str]] = []

        def real(cmd, *_a, **_kw):
            calls.append(cmd)
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(cmd, code, "[]", err)

        return calls, real

    def test_a_failed_connect_stops_every_later_gh_call(self) -> None:
        calls, real = self.fake(1, OFFLINE)
        self.assertEqual(gh_gate.run(["gh", "pr", "list"], real=real).returncode, 1)
        self.assertIn("error connecting", gh_gate.down())
        with self.assertRaises(gh_gate.GitHubDown):
            gh_gate.run(["gh", "run", "list"], real=real)
        self.assertEqual(len(calls), 1)
        self.assertIsInstance(gh_gate.GitHubDown("x"), subprocess.SubprocessError)

    def test_check_true_and_timeouts_mark_github_down(self) -> None:
        _c, real = self.fake(raises=subprocess.CalledProcessError(1, ["gh"], "", OFFLINE))
        with self.assertRaises(subprocess.CalledProcessError):
            gh_gate.run(["gh", "api", "x"], real=real, check=True)
        self.assertTrue(gh_gate.down())
        gh_gate.reset()
        _c, real = self.fake(raises=subprocess.TimeoutExpired(["gh"], 90))
        with self.assertRaises(subprocess.TimeoutExpired):
            gh_gate.run(["gh", "api", "x"], real=real)
        self.assertTrue(gh_gate.down())

    def test_an_answer_from_github_is_not_an_outage(self) -> None:
        calls, real = self.fake(1, "HTTP 404: Not Found (https://api.github.com/repos/x)")
        gh_gate.run(["gh", "api", "x"], real=real)
        gh_gate.run(["gh", "api", "y"], real=real)
        self.assertEqual((gh_gate.down(), len(calls)), ("", 2))

    def test_other_commands_pass_through_even_when_github_is_down(self) -> None:
        gh_gate.mark_down("test")
        calls, real = self.fake()
        gh_gate.run(["git", "show", "x"], real=real)
        gh_gate.run("gh pr list", real=real)  # why: a shell string is not a gh argv; only argv lists are gated
        self.assertEqual(len(calls), 2)

    def test_the_probe_marks_github_down_when_no_connection_opens(self) -> None:
        def refuse(_target, timeout):
            raise OSError("timed out")

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(gh_gate.probe(connect=refuse, timeout=0.1))
        self.assertIn("api.github.com:443", gh_gate.down())

    def test_the_probe_passes_and_leaves_github_up(self) -> None:
        conn = mock.MagicMock()
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(gh_gate.probe(connect=lambda _t, timeout: conn))
        conn.close.assert_called_once()
        self.assertEqual(gh_gate.down(), "")

    def test_with_a_proxy_the_probe_does_not_connect(self) -> None:
        connect = mock.MagicMock(side_effect=OSError("no"))
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.invalid:3128"}):
            self.assertTrue(gh_gate.probe(connect=connect))
        connect.assert_not_called()


class Steps(unittest.TestCase):
    def test_one_line_per_step_and_a_total(self) -> None:
        ticks = iter([0.0, 1.0, 3.5, 4.0, 4.25, 10.0])
        out = io.StringIO()
        steps = step_timer.Steps("status build", out, clock=lambda: next(ticks))
        with steps.step("work"):
            pass
        with self.assertRaises(ValueError), steps.step("news"):
            raise ValueError("boom")
        steps.total()
        self.assertEqual(
            out.getvalue().splitlines(),
            ["status build: step work 2.50s", "status build: step news 0.25s", "status build: total 10.00s"],
        )


class BuildEnv(unittest.TestCase):
    def setUp(self) -> None:
        gh_gate.reset()
        self.addCleanup(gh_gate.reset)

    def test_the_rerun_takes_the_outer_runs_verdict_without_probing(self) -> None:
        with (
            mock.patch.dict(os.environ, {build.GH_DOWN_ENV: "outer said so"}),
            mock.patch.object(build.gh_gate, "probe") as probe,
        ):
            build.github_verdict()
        probe.assert_not_called()
        self.assertEqual(gh_gate.down(), "outer said so")

    def test_no_fetch_when_the_outer_run_fetched_or_github_is_down(self) -> None:
        with mock.patch.object(build, "git") as git, mock.patch.dict(os.environ, {build.FETCHED_ENV: "1"}):
            build.fetch_if_due()
        git.assert_not_called()
        gh_gate.mark_down("test")
        with mock.patch.object(build, "git") as git, mock.patch.dict(os.environ, {}, clear=True):
            build.fetch_if_due()
        git.assert_not_called()


class LaneNoteIndex(unittest.TestCase):
    def test_the_index_keeps_exactly_what_gh_own_keeps_from_every_pr(self) -> None:
        named = {1: ("p", "L1"), 2: ("p", "l1"), 3: ("q", "L1"), 6: ("p", "L2")}
        prs = [
            {"number": 1, "state": "OPEN", "headRefName": "x"},
            {"number": 2, "state": "MERGED", "headRefName": "y"},
            {"number": 3, "state": "OPEN", "headRefName": "z"},
            {"number": 4, "state": "CLOSED", "headRefName": "b-l1"},
            {"number": 5, "state": "CLOSED", "headRefName": "other"},
            {"number": 6, "state": "CLOSED", "headRefName": "w"},
            {"number": 7, "state": "OPEN", "headRefName": "b-l2"},
        ]
        with mock.patch.object(work_projects, "lane_of", side_effect=lambda pr: named.get(pr["number"])):
            b = work_projects.ProjectBuilder([], prs, {}, {}, [])
            b.branch_lane = {"b-l1": ("p", "L1"), "b-l2": ("p", "L2")}
            for key in (("p", "L1"), ("p", "L2"), ("q", "l1"), ("r", "x")):
                for numbers in (set(), {5}, {5, 6, 99}):
                    want = lane_truth.gh_own(prs, key, b.branch_lane, numbers, work_projects.lane_of)
                    got = lane_truth.gh_own(b.near(key, numbers), key, b.branch_lane, numbers, b.named)
                    self.assertEqual(got, want, (key, numbers))


if __name__ == "__main__":
    unittest.main()
