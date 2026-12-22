"""make ready fast_checks: lane FC of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import contextlib
import sys
import unittest
from collections.abc import Iterator, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase, sh  # noqa: E402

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

    def ship_with(self, **over: object) -> object:
        self.change()
        return self.ship(
            golden=lambda repo, base, say: self.golden.append(base),
            **over,
        )

    def ran_steps(self) -> list[str]:
        return self.ran.read_text().splitlines() if self.ran.exists() else []

    def test_golden_still_runs_after_a_fast_failure(self) -> None:
        self.ship_with(ux_changed=RUFF)
        self.assertEqual(1, len(self.golden))

    def test_a_failed_public_text_or_boundaries_step_stops_before_the_push(self) -> None:
        refuse = R.Step("boundaries", ("sh", "-c", "echo 'factory/x.py reaches jmri/'; exit 1"))
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_with(light=(refuse,))
        self.assertIn("factory/x.py reaches jmri/", str(caught.exception))
        self.assertEqual([], self.ran_steps())
        self.assertEqual([], self.golden)
        self.assertEqual([], self.remote_calls)
        self.assertEqual("", sh("git", "ls-remote", "origin", "agent/claude/topic", cwd=self.wt))

    def test_a_ux_page_failure_warns_and_the_light_step_runs(self) -> None:
        refuse = R.Step("ux changed pages", ("sh", "-c", "echo 'status/work fell 9.4 -> 9.3'; exit 1"))
        said: list[str] = []
        self.ship_with(ux_changed=refuse, light=(marker(self.ran, "public-text"),), say=said.append)
        self.assertIn("status/work fell 9.4 -> 9.3", "\n".join(said))
        self.assertEqual(["public-text"], self.ran_steps())

    def test_all_passing_runs_the_tests_golden_and_remote_as_before(self) -> None:
        shipped = self.ship_with(light=(PASSES, marker(self.ran, "make static")), remote=True)
        self.assertEqual(["make static"], self.ran_steps())
        self.assertEqual(1, len(self.golden))
        self.assertEqual([shipped.log], self.remote_calls)  # type: ignore[attr-defined]


class SubStepRows(ReadyCase):
    # why: every part of make ready's checks step that runs writes its own sub-step row (JOB 30b)

    def setUp(self) -> None:
        super().setUp()
        self.parts: list[str] = []
        self.merges: list[str] = []  # why: the merge step's merge-main row (lane T6b); parts holds the checks step's

        @contextlib.contextmanager
        def substep(name: str) -> Iterator[None]:
            (self.merges if name == "merge-main" else self.parts).append(name)
            yield

        self.substep = substep

    def ship_rows(self, **over: object) -> object:
        self.change()
        over = {"ux_changed": None, **over}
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

    def test_the_merge_main_part_gets_one_row_of_its_own(self) -> None:
        self.ship_rows(regenerate=(), light=(R.Step("public text", ("true",)),))
        self.assertEqual(["merge-main"], self.merges)
        self.assertEqual(["public text"], self.parts)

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
        text = self.fast(ready_tools.Failures([""]), ux_changed=PASSES)
        self.assertIn("1 fast check(s) failed ((no message))", text)


class OnePlace(unittest.TestCase):
    # why: owner 12-20 Q4, each check in one place; CI holds ruff, mypy, the ratchets and the static jobs
    def test_make_ready_runs_no_check_ci_holds_and_keeps_r26(self) -> None:
        # why: lead 12-21; boundaries runs in CI's guards and on make land's merged tree, not here
        scripts = [s.argv[1] for s in ready_tools.LIGHT]
        self.assertEqual(["factory/audit/check_public_text.py"], scripts)
        self.assertFalse(hasattr(ready_tools.Tools(), "trim"), "no trim gate: habits is CI's notice")


if __name__ == "__main__":
    unittest.main()
