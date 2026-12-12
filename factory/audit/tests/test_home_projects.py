"""make home-projects: wiki/home.md's Active projects line from the project pages (clean-merges, CM-5b)."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import home_projects as hp  # noqa: E402

HOME = "# Home\n\n| a | b |\n\n**Active projects:** [Old](projects/old.md)  \n**Open work**\n- hand-written\n"


def page(title: str, status: str) -> str:
    return f"# {title}\n\nStatus: {status}\nLead: hart-1, since 2026-12-11 20:00\n\nGoal: x\n"


class Pages(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / hp.PROJECTS).mkdir(parents=True)
        (self.root / hp.HOME).write_text(HOME, encoding="utf-8")
        self.add("repo-trim", page("Repo trim (2026-12-11)", "active"))
        self.add("car-cards", page("Car cards optimize (2026-12-12)", "active (one lane at a time)"))
        self.add("lcos", page("LCOS standard as code", "paused (2026-12-05, by the owner)"))

    def add(self, slug: str, text: str) -> None:
        (self.root / hp.PROJECTS / f"{slug}.md").write_text(text, encoding="utf-8")

    def home(self) -> str:
        return (self.root / hp.HOME).read_text(encoding="utf-8")

    def test_active_pages_are_linked_oldest_title_date_first_and_the_date_is_dropped(self) -> None:
        self.assertEqual(
            "**Active projects:** [Repo trim](projects/repo-trim.md) · [Car cards optimize](projects/car-cards.md)",
            hp.line(self.root),
        )

    def test_a_new_active_page_is_added_in_date_order_and_an_undated_one_goes_last(self) -> None:
        self.add("clean-merges", page("Clean merges (2026-12-11)", "active"))
        self.add("ad-hoc", page("Ad hoc", "active"))
        names = [link.split("]")[0][1:] for link in hp.links(self.root)]
        self.assertEqual(["Clean merges", "Repo trim", "Car cards optimize", "Ad hoc"], names)

    def test_a_closed_or_paused_page_drops_out(self) -> None:
        self.add("repo-trim", page("Repo trim (2026-12-11)", "done (2026-12-12)"))
        self.assertEqual("**Active projects:** [Car cards optimize](projects/car-cards.md)", hp.line(self.root))
        self.add("car-cards", page("Car cards optimize (2026-12-12)", "watching (until 2026-12-23)"))
        self.assertEqual("**Active projects:** none", hp.line(self.root))

    def test_the_writer_rewrites_only_that_line_and_keeps_its_line_break(self) -> None:
        self.assertTrue(hp.write(self.root))
        want = HOME.replace(
            "[Old](projects/old.md)",
            "[Repo trim](projects/repo-trim.md) · [Car cards optimize](projects/car-cards.md)",
        )
        self.assertEqual(want, self.home())
        self.assertFalse(hp.write(self.root))

    def test_the_check_fails_on_drift_names_the_command_and_passes_once_written(self) -> None:
        problems = hp.check(self.root)
        self.assertIn("run make home-projects", problems[0])
        self.assertIn("  have: **Active projects:** [Old](projects/old.md)", problems)
        hp.write(self.root)
        self.assertEqual([], hp.check(self.root))

    def test_a_home_page_with_no_line_fails_the_check_and_stops_the_writer(self) -> None:
        (self.root / hp.HOME).write_text("# Home\n", encoding="utf-8")
        self.assertIn("has no line starting **Active projects:**", hp.check(self.root)[0])
        with self.assertRaises(hp.HomeError):
            hp.write(self.root)

    def test_check_exits_1_and_prints_the_fix(self) -> None:
        err = io.StringIO()
        with mock.patch.object(hp, "ROOT", self.root), contextlib.redirect_stderr(err):
            code = hp.main(["--check"])
            self.assertEqual(1, code)
            self.assertIn("make home-projects", err.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                hp.main([])
            self.assertEqual(0, hp.main(["--check"]))


if __name__ == "__main__":
    unittest.main()
