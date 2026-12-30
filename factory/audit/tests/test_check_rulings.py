from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repo_template import git_in as git

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_rulings as CR  # noqa: E402

ROW = """[[ruling]]
id = "{id}"
date = "2026-12-04"
kind = "owner"
text = "{text}"
scope = "session"
enforcer = [{enforcer}]
motive = "owner"
mark = "D1226-00aa"
{extra}
"""
MARK = 'mark = "D1226-00aa"\n'


def row(rid: str = "R1", text: str = "A rule.", enforcer: str = '"check:demo"', extra: str = "") -> str:
    return ROW.format(id=rid, text=text, enforcer=enforcer, extra=extra)


def gone(rid: str = "R90", text: str = "An old rule.", why: str = "dropped") -> str:
    return (
        f'[[withdrawn]]\nid = "{rid}"\ndate = "2026-12-01"\nwithdrawn = "2026-12-04"\n'
        f'text = "{text}"\nwhy = "{why}"\n{MARK}\n'
    )


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.records = self.root / ".git/decisions/answers.jsonl"
        env = mock.patch.dict(os.environ, {"HART_DECISIONS_FILE": str(self.records)})
        env.start()
        self.addCleanup(env.stop)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        self.write("factory/pipeline/checks.toml", '[[step]]\nname = "demo"\n')
        self.write("tests/test_demo.py", "class Demo:\n    def test_one(self):\n        pass\n")
        self.write(".claude/hooks/guard.py", 'RULES = (("x", "push to main"),)\nPUBLISH = 1\nNAME = \'force\'\n')
        self.write("wiki/decisions/ADR-001-demo.md", "# ADR\n")
        self.write("docs/page.md", "plain\n")
        self.write(CR.REGISTRY, row().replace(MARK, ""))
        self.write(CR.ARCHIVE, gone())
        self.commit("base")

    def commit(self, message: str) -> None:
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", message)
        self.base = git(self.root, "rev-parse", "HEAD")

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def problems(self) -> list[str]:
        return CR.problems(self.root, self.base)


class Enforcers(Repo):
    def test_a_missing_enforcer_fails(self) -> None:
        steps = {"demo"}
        for e in (
            "check:gone",
            "tool:docs/gone.md",
            "hook:.claude/hooks/guard.py:force-push",
            "hook:.claude/hooks/gone.py:x",
            "test:tests/test_demo.py::Demo::test_two",
            "test:tests/gone.py::x",
            "lint:x",
            "tool:",
            "hook:.claude/hooks/guard.py",
            "test:tests/test_demo.py",
        ):
            self.assertIsNotNone(CR.enforcer_problem(self.root, e, steps), e)


class History(Repo):
    def test_a_removed_row_fails_unless_archived_with_its_date_and_where_it_went(self) -> None:
        self.write(CR.REGISTRY, row("R2"))
        self.assertEqual(self.problems(), [f"R1: removed; move it to {CR.ARCHIVE} with the date"])
        self.write(CR.ARCHIVE, gone() + gone("R1"))
        self.assertEqual(self.problems(), [])
        self.write(CR.ARCHIVE, gone() + '[[withdrawn]]\nid = "R1"\ndate = "2026-12-01"\ntext = "A rule."\n')
        found = self.problems()
        for want in ("no withdrawn", "no why", "withdrawn is the date, YYYY-MM-DD"):
            self.assertIn(f"withdrawn R1: {want}", found)

    def test_an_enforcer_turned_to_judgment_fails(self) -> None:
        self.write(CR.REGISTRY, row(enforcer='"judgment"', extra='why = "no check"'))
        self.assertTrue(any("became judgment" in p for p in self.problems()))
        self.commit("a judgment row")
        self.assertEqual(self.problems(), [])

    def test_a_new_row_needs_no_review_record_and_no_owner_mark_scan_runs(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2", "At most 3 things.", '"judgment"', 'why = "w"'))
        self.write("docs/page.md", "plain\nthe owner said so\n")
        self.assertEqual(self.problems(), [])


class Marks(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.old = row(enforcer='"check:demo", "tool:docs/page.md"', extra='why = "w"')
        self.write(CR.REGISTRY, self.old)
        self.commit("a marked row")

    def test_a_weaker_or_reworded_rule_needs_a_new_mark(self) -> None:
        want = "{}: needs a new mark, the id of the owner's decision"
        for name, a, b in (
            ("kind", 'kind = "owner"', 'kind = "safety"'),
            ("text", "A rule.", "Another rule."),
            ("scope", '"session"', '["docs/**"]'),
            ("fewer", ', "tool:docs/page.md"', ""),
            ("judgment", '"check:demo", "tool:docs/page.md"', '"judgment", "judgment"'),
        ):
            with self.subTest(name):
                self.write(CR.REGISTRY, self.old.replace(a, b))
                self.assertIn(want.format("R1"), self.problems())
                self.write(CR.REGISTRY, self.old.replace(a, b).replace("00aa", "00bb"))
                self.assertNotIn(want.format("R1"), self.problems())
        self.write(CR.REGISTRY, self.old + row("R2").replace(MARK, ""))
        self.assertEqual(self.problems(), [want.format("R2")])
        self.write(CR.REGISTRY, row("R2"))
        self.write(CR.ARCHIVE, gone() + gone("R1"))
        self.assertEqual(self.problems(), [want.format("R1")])

    def test_a_renamed_enforcer_needs_no_mark(self) -> None:
        self.write(CR.REGISTRY, self.old.replace("docs/page.md", "tests/test_demo.py"))
        self.assertEqual(self.problems(), [])

    def test_a_mark_has_the_form_of_a_decision_id(self) -> None:
        self.write(CR.REGISTRY, self.old + row("R2").replace("00aa", "00AA"))
        self.assertEqual(self.problems(), ["R2: mark is D0000-0000 in form"])

    def test_the_mark_is_looked_up_where_the_answers_are(self) -> None:
        self.write(CR.REGISTRY, self.old + row("R2"))
        missing = ["R2: no decision D1226-00aa in the records"]
        for step, name, text, want in (
            ("no records", None, "", []),
            ("picks only", "picks.jsonl", '{"id": "D1226-00bb"}\n', []),
            ("answers without it", "answers.jsonl", '{torn\n{"id": 7}\n', missing),
            ("torn line beside it", "answers.jsonl", '{torn\n{"id": "D1226-00aa"}\n', []),
        ):
            with (
                self.subTest(step),
                mock.patch.object(CR, "ROOT", self.root),
                mock.patch.object(CR, "resolve", return_value=self.base),
                mock.patch("sys.stdout", io.StringIO()) as out,
            ):
                if name:
                    self.write(f".git/decisions/{name}", text)
                self.assertEqual(self.problems(), want)
                self.assertEqual(CR.main(), 1 if want else 0)
                self.assertEqual("the mark was not looked up" in out.getvalue(), name != "answers.jsonl" and not want)


class Archive(Repo):
    def test_an_id_is_used_once_across_both_files(self) -> None:
        self.write(CR.REGISTRY, row() + row("R90"))
        self.assertEqual(self.problems(), ["R90: used more than once"])
        self.write(CR.REGISTRY, row())
        self.write(CR.ARCHIVE, gone() + gone("R1"))
        self.assertEqual(self.problems(), ["R1: used more than once"])
        self.write(CR.ARCHIVE, gone() + gone())
        self.assertEqual(self.problems(), ["R90: used more than once"])

    def test_an_archived_row_never_changes_or_goes(self) -> None:
        for text, want in (
            (gone(text="A new text."), "changed in"),
            (gone(why="merged into R1"), "changed in"),
            (gone().replace("2026-12-01", "2026-12-02"), "changed in"),
            (gone().replace("2026-12-04", "2026-12-05"), "changed in"),
            (gone("R91"), "removed from"),
        ):
            with self.subTest(text=text):
                self.write(CR.ARCHIVE, text)
                self.assertEqual(self.problems(), [f"withdrawn R90: {want} {CR.ARCHIVE}"])

    def test_a_row_that_moves_in_does_not_cover_one_that_goes(self) -> None:
        self.write(CR.REGISTRY, row("R2"))
        self.write(CR.ARCHIVE, gone("R1"))
        self.assertEqual(self.problems(), [f"withdrawn R90: removed from {CR.ARCHIVE}"])


if __name__ == "__main__":
    unittest.main()
