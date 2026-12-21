"""make ready fast_checks: lane FC of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import contextlib
import dataclasses
import sys
import unittest
from collections.abc import Iterator, Sequence
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase, sh  # noqa: E402

import capacity  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402

RUFF = R.Step("ruff ratchet", ("sh", "-c", "echo 'E501 line too long'; exit 1"))
CEILING = R.Step("make static", ("sh", "-c", "echo 'factory-ceiling: 12 over 10'; exit 1"))
PASSES = R.Step("py sizes", ("true",))


def marker(path: Path, name: str) -> R.Step:
    return R.Step(name, (sys.executable, "-c", f"open({str(path)!r}, 'a').write({name!r} + '\\n')"))


class Ship(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.ran = self.tmp / "ran.txt"
        self.golden: list[str] = []

    def ship_with(self, checks: Sequence[R.Step], **over: object) -> object:
        self.change()
        return self.ship(
            checks=tuple(checks),
            golden=lambda repo, base, say: self.golden.append(base),
            **over,
        )

    def ran_steps(self) -> list[str]:
        return self.ran.read_text().splitlines() if self.ran.exists() else []

    def test_two_failing_fast_checks_warn_with_their_log_lines_and_ship(self) -> None:
        said: list[str] = []
        shipped = self.ship_with((RUFF, PASSES, CEILING), say=said.append)
        text = "\n".join(said)
        self.assertIn(
            "make ready warning: 2 fast check(s) failed (ruff ratchet failed (1):; make static failed (1):)", text
        )
        self.assertIn("E501 line too long", text)
        self.assertIn("factory-ceiling: 12 over 10", text)
        self.assertEqual(7, shipped.pr)  # type: ignore[attr-defined]

    def test_golden_still_runs_after_a_fast_failure(self) -> None:
        self.ship_with((RUFF,))
        self.assertEqual(1, len(self.golden))

    def test_a_failed_public_text_or_boundaries_step_stops_before_the_push(self) -> None:
        refuse = R.Step("boundaries", ("sh", "-c", "echo 'factory/x.py reaches jmri/'; exit 1"))
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_with((CEILING,), light=(refuse,))
        self.assertIn("factory/x.py reaches jmri/", str(caught.exception))
        self.assertEqual([], self.ran_steps())
        self.assertEqual([], self.golden)
        self.assertEqual([], self.remote_calls)
        self.assertEqual("", sh("git", "ls-remote", "origin", "agent/claude/topic", cwd=self.wt))

    def test_a_ux_page_failure_warns_and_the_light_step_runs(self) -> None:
        refuse = R.Step("ux changed pages", ("sh", "-c", "echo 'status/work fell 9.4 -> 9.3'; exit 1"))
        said: list[str] = []
        self.ship_with((PASSES,), ux_changed=refuse, light=(marker(self.ran, "public-text"),), say=said.append)
        self.assertIn("status/work fell 9.4 -> 9.3", "\n".join(said))
        self.assertEqual(["public-text"], self.ran_steps())

    def test_all_passing_runs_the_tests_golden_and_remote_as_before(self) -> None:
        shipped = self.ship_with((PASSES, marker(self.ran, "make static")), remote=True)
        self.assertEqual(["make static"], self.ran_steps())
        self.assertEqual(1, len(self.golden))
        self.assertEqual([shipped.log], self.remote_calls)  # type: ignore[attr-defined]


class SubStepRows(ReadyCase):
    """JOB 30b: every part of make ready's checks step that runs writes its own sub-step row."""

    def setUp(self) -> None:
        super().setUp()
        self.parts: list[str] = []

        @contextlib.contextmanager
        def substep(name: str) -> Iterator[None]:
            self.parts.append(name)
            yield

        self.substep = substep

    def ship_rows(self, **over: object) -> object:
        self.change()
        over = {"checks": (), "ux_changed": None, **over}
        return self.ship(substep=self.substep, golden=lambda repo, base, say: None, **over)

    def test_the_regenerate_step_its_commit_and_the_light_step_each_get_a_row(self) -> None:
        light = R.Step("public text", ("true",))
        self.ship_rows(regenerate=(R.Step("gen", ("python3", "-c", "open('gen.txt','w').write('x')"), ("gen.txt",)),),
                       light=(light,))  # fmt: skip
        self.assertEqual(["gen", "commit-regenerated", "public text"], self.parts)

    GEN = R.Step("gen", ("true",), only_if_changed="factory/agent/report_cards_v2.toml")
    UX = R.Step("ux changed pages", ("true",), only_if_changed="www/")

    def test_a_step_that_is_not_due_writes_no_row(self) -> None:
        self.ship_rows(regenerate=(self.GEN,), ux_changed=self.UX, light=())
        self.assertEqual([], self.parts)  # why: only a.txt changed; no output changed, so no regenerate commit either

    def test_a_due_step_writes_its_row(self) -> None:
        (self.wt / "www").mkdir()
        self.change("www/p.html", "x\n")
        self.ship_rows(regenerate=(self.GEN,), ux_changed=self.UX, light=(), files=("a.txt", "www/p.html"))
        self.assertEqual(["ux changed pages"], self.parts)

    def test_every_light_step_runs_in_its_row_and_a_failure_still_stops_the_push(self) -> None:
        bad = R.Step("public text", ("sh", "-c", "echo 'a name leaked'; exit 1"))
        later = marker(self.tmp / "ran.txt", "second")
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_rows(regenerate=(), light=(bad, later))
        self.assertIn("a name leaked", str(caught.exception))
        self.assertEqual(["public text", "second"], self.parts)
        self.assertTrue((self.tmp / "ran.txt").exists())  # why: the step after the failing one still ran

    def test_the_rows_land_in_the_checks_station_of_the_build_times_feed(self) -> None:
        sys.path.insert(0, str(hartlib.root.REPO_ROOT / "www/scripts"))
        self.addCleanup(sys.path.remove, str(hartlib.root.REPO_ROOT / "www/scripts"))
        import build_times_waits

        row = lambda name: ["2026-12-21T12:00:00", "ready-step", name, "3", "ok", "cold", "wt"]  # noqa: E731
        got = build_times_waits.station_steps([row(n) for n in ("public text", "ux changed pages", "commit-regenerated")])
        self.assertEqual({"public text", "ux changed pages", "commit-regenerated"}, set(got["checks"]))
        self.assertEqual({}, got["unit"])


class RunEvery(unittest.TestCase):
    def test_every_step_runs_and_failures_name_each(self) -> None:
        seen: list[str] = []
        with self.assertRaises(ready_tools.Failures) as caught:
            R.run_every(Path("."), [RUFF, PASSES, CEILING], set(), seen.append, seen.append)
        self.assertEqual(["ruff ratchet failed (1):", "make static failed (1):"],
                         [p.splitlines()[0] for p in caught.exception.parts])  # fmt: skip
        self.assertEqual(3, len(seen))  # why: one command line per step, the passing one included

    def test_a_missing_program_is_collected_with_its_step_name(self) -> None:
        gone = R.Step("gone", ("/nonexistent/fc-no-such-program",))
        with self.assertRaises(ready_tools.Failures) as caught:
            R.run_every(Path("."), [gone, RUFF], set(), lambda _: None, lambda _: None)
        heads = [p.splitlines()[0] for p in caught.exception.parts]
        self.assertTrue(heads[0].startswith("gone did not start:"), heads)
        self.assertEqual("ruff ratchet failed (1):", heads[1])


class Message(unittest.TestCase):
    def fast(self, raised: Exception, **over: object) -> str:
        def local(steps: Sequence[R.Step]) -> None:
            if steps:
                raise raised

        said: list[str] = []
        tools = ready_tools.Tools(**{"say": said.append, "light": (), "ux_changed": None, **over})  # type: ignore[arg-type]
        ready_github.fast_checks(Path("."), tools, set(), local)
        return "\n".join(said)

    def test_an_empty_failure_message_still_reads(self) -> None:
        text = self.fast(ready_tools.Failures([""]), checks=(), ux_changed=PASSES)
        self.assertIn("1 fast check(s) failed ((no message))", text)


class OnePlace(unittest.TestCase):
    # why: owner 12-20 Q4, each check in one place; CI holds ruff, mypy, the ratchets and the static jobs
    def test_make_ready_runs_no_check_ci_holds_and_keeps_r26(self) -> None:
        # why: lead 12-21; boundaries runs in CI's guards and on make land's merged tree, not here
        self.assertEqual((), ready_tools.CHECKS)
        self.assertEqual((), ready_tools.Tools().checks)
        scripts = [s.argv[1] for s in ready_tools.LIGHT]
        self.assertEqual(["factory/audit/check_public_text.py"], scripts)
        self.assertFalse(hasattr(ready_tools.Tools(), "trim"), "no trim gate: habits is CI's notice")


class NeverWindows(unittest.TestCase):
    # why: D1220-2b96 A; the fast checks and the changed tests run on the Mac at any load; only check.sh goes to Windows
    def setUp(self) -> None:
        def no_route(*_args: object, **_kw: object) -> int:
            raise AssertionError("a fast check or a test was routed to Windows")

        overloaded = capacity.Snapshot(cores=8, load1=30.0, load5=30.0, claude=0, max_agents=8, heavy_slots=1,
                                       heavy_busy=1)  # fmt: skip
        for patch in (
            mock.patch.object(capacity, "run_heavy_or_remote", no_route),
            mock.patch.object(capacity, "remote_snapshot", no_route),
            mock.patch.object(capacity, "snapshot", lambda *a, **k: overloaded),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.parts: list[str] = []

        @contextlib.contextmanager
        def substep(name: str) -> Iterator[None]:
            self.parts.append(name)
            yield

        self.tools = ready_tools.Tools(say=lambda _: None, light=(), ux_changed=None, substep=substep)

    def test_every_check_runs_here_with_a_sub_step_each_and_all_failures_show(self) -> None:
        local: list[list[str]] = []

        def every(steps: Sequence[R.Step]) -> None:
            local.append([s.name for s in steps])
            if steps[:1] == [RUFF]:
                raise ready_tools.Failures(["ruff ratchet failed (1):\nE501"])

        said: list[str] = []
        tools = dataclasses.replace(self.tools, checks=(RUFF, PASSES, CEILING), say=said.append)
        ready_github.fast_checks(Path("."), tools, set(), every)
        self.assertIn("1 fast check(s) failed (ruff ratchet failed (1):)", "\n".join(said))
        self.assertEqual([["ruff ratchet"], ["py sizes"], ["make static"]], local)
        self.assertEqual(["ruff ratchet", "py sizes", "make static"], self.parts)

    def test_the_changed_tests_run_here_and_stop_at_the_first_failure(self) -> None:
        local: list[str] = []

        def on_mac(steps: Sequence[R.Step]) -> None:
            local.extend(s.name for s in steps)
            raise R.ReadyError(f"{steps[0].name} failed (1):")

        steps = (R.Step("changed tests", ("false",)), R.Step("github parity", ("true",)))
        with self.assertRaises(R.ReadyError):
            ready_github.run_checks(Path("."), self.tools, steps, set(), on_mac)
        self.assertEqual((["changed tests"], ["changed tests"]), (local, self.parts))


if __name__ == "__main__":
    unittest.main()
