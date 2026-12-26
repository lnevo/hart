from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_rulings as CR  # noqa: E402
import ratchet_base  # noqa: E402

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


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        self.start()

    def start(self) -> None:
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
    def test_each_kind_of_enforcer_is_found(self) -> None:
        steps = {"demo"}
        for e in (
            "check:demo",
            "tool:docs/page.md",
            "hook:.claude/hooks/guard.py:push to main",
            "hook:.claude/hooks/guard.py:PUBLISH",
            "hook:.claude/hooks/guard.py:force",
            "test:tests/test_demo.py::Demo::test_one",
            "judgment",
        ):
            self.assertIsNone(CR.enforcer_problem(self.root, e, steps), e)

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

    def test_a_row_naming_a_missing_step_or_adr_fails(self) -> None:
        self.write(CR.REGISTRY, row(enforcer='"check:gone"', extra='adr = "ADR-009"'))
        found = self.problems()
        self.assertTrue(any("no step gone" in p for p in found), found)
        self.assertTrue(any("ADR-009" in p for p in found), found)

    def test_judgment_needs_why(self) -> None:
        self.write(CR.REGISTRY, row(enforcer='"judgment"'))
        self.assertTrue(any("needs why" in p for p in self.problems()))


class Shape(Repo):
    def test_each_field_of_a_live_row_is_checked(self) -> None:
        good = row(extra='adr = "ADR-001"\ngap = "g"\nwhy = "w"')
        self.write(CR.REGISTRY, good)
        self.assertEqual(self.problems(), [])
        for old, new, want in (
            ('id = "R1"', 'id = "R1x"', "R1x: an id is R and a number"),
            ('"2026-12-04"', '"2026-12-04 late"', "R1: date is YYYY-MM-DD"),
            ('kind = "owner"', 'kind = "habit"', "R1: kind is one of safety, owner"),
            ('["check:demo"]', '"check:demo"', "R1: enforcer is a list"),
            ('text = "A rule."', "", "R1: no text"),
            ('motive = "owner"', "", "R1: no motive"),
            ('"ADR-001"', '"ADR-0011"', "R1: adr is ADR-NNN"),
            ('scope = "session"', 'scope = [""]', 'R1: scope is "all", "session" or a list of globs'),
            ('scope = "session"', 'scope = ["docs/page"]', "R1: scope glob docs/page matches no tracked file"),
        ):
            with self.subTest(new=new):
                self.write(CR.REGISTRY, good.replace(old, new))
                self.assertIn(want, self.problems())

    def test_each_field_of_an_archived_row_is_checked(self) -> None:
        for key in ("id", "date", "withdrawn", "text", "why"):
            with self.subTest(key=key):
                lines = [x for x in gone("R91").splitlines() if not x.startswith(f"{key} =")]
                self.write(CR.ARCHIVE, gone() + "\n".join(lines))
                self.assertIn(f"withdrawn {'?' if key == 'id' else 'R91'}: no {key}", self.problems())
        self.write(CR.ARCHIVE, gone() + gone("R91").replace("2026-12-04", "2026-12-04 late"))
        self.assertEqual(self.problems(), ["withdrawn R91: withdrawn is the date, YYYY-MM-DD"])

    def test_a_broken_checks_file_fails(self) -> None:
        self.write(CR.CHECKS, "[[step]\n")
        with self.assertRaisesRegex(CR.RulingsError, CR.CHECKS):
            self.problems()

    def test_main_fails_on_a_finding_and_passes_without_one(self) -> None:
        for text, code, line in ((row(), 0, "OK: "), (row("R2"), 1, "FAIL R1: removed")):
            self.write(CR.REGISTRY, text)
            with (
                self.subTest(code=code),
                mock.patch.object(CR, "ROOT", self.root),
                mock.patch.dict(os.environ, {ratchet_base.ENV: self.base}),
                mock.patch("sys.stdout", io.StringIO()) as out,
            ):
                self.assertEqual(CR.main(), code)
                self.assertTrue(out.getvalue().startswith(line), out.getvalue())
                self.assertEqual("OK: " in out.getvalue(), code == 0)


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

    def test_the_mark_is_looked_up_where_the_records_are(self) -> None:
        self.write(CR.REGISTRY, self.old + row("R2"))
        for name, text, want in (
            (None, "", []),
            ("answers.jsonl", '{"id": "D1226-00bb"}\n', ["R2: no decision D1226-00aa in the records"]),
            ("picks.jsonl", '{"id": "D1226-00aa"}\n', []),
        ):
            with (
                self.subTest(name),
                mock.patch.object(CR, "ROOT", self.root),
                mock.patch.object(CR, "resolve", return_value=self.base),
                mock.patch("sys.stdout", io.StringIO()) as out,
            ):
                if name:
                    self.write(f".git/decisions/{name}", text)
                self.assertEqual(self.problems(), want)
                self.assertEqual(CR.main(), 1 if want else 0)
                self.assertEqual("the mark was not looked up" in out.getvalue(), name is None)
        self.write(".git/decisions/answers.jsonl", "{torn\n")
        with self.assertRaisesRegex(CR.RulingsError, "cannot read the decision records in answers.jsonl"):
            self.problems()


class Archive(Repo):
    def test_the_move_passes_against_a_base_with_the_rows_in_the_registry(self) -> None:
        git(self.root, "rm", "-q", CR.ARCHIVE)
        self.write(CR.REGISTRY, row() + gone("R90") + gone("R91"))
        self.commit("before the move")
        self.write(CR.REGISTRY, row())
        self.write(CR.ARCHIVE, gone("R90") + gone("R91"))
        self.assertEqual(self.problems(), [])
        self.write(CR.ARCHIVE, gone("R91", "Another rule."))
        want = [f"withdrawn R90: removed from {CR.ARCHIVE}", f"withdrawn R91: changed in {CR.ARCHIVE}"]
        self.assertEqual(self.problems(), want)

    def test_a_base_without_the_registry_has_no_rows_to_keep(self) -> None:
        git(self.root, "rm", "-q", CR.REGISTRY)
        self.commit("no registry")
        self.write(CR.REGISTRY, row("R2"))
        self.assertEqual(self.problems(), [])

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

    def test_an_archived_rule_does_not_come_back(self) -> None:
        self.write(CR.REGISTRY, row() + row("R90"))
        self.write(CR.ARCHIVE, gone("R91"))
        self.assertEqual(self.problems(), [f"withdrawn R90: removed from {CR.ARCHIVE}"])

    def test_a_missing_or_broken_archive_fails(self) -> None:
        path = self.root / CR.ARCHIVE
        for data in (None, b"[[withdrawn]\n", b"\xff\n", row("R2").encode()):
            with self.subTest(data=data):
                path.unlink(missing_ok=True)
                if data is not None:
                    path.write_bytes(data)
                with self.assertRaisesRegex(CR.RulingsError, CR.ARCHIVE):
                    self.problems()
                with (
                    mock.patch.object(CR, "ROOT", self.root),
                    mock.patch.dict(os.environ, {ratchet_base.ENV: self.base}),
                    mock.patch("sys.stdout", io.StringIO()) as out,
                ):
                    self.assertEqual(CR.main(), 1)
                self.assertIn("FAIL ", out.getvalue())
                self.assertIn(CR.ARCHIVE, out.getvalue())

    def test_an_unreadable_file_at_the_base_fails(self) -> None:
        for rel, good in ((CR.REGISTRY, row()), (CR.ARCHIVE, gone())):
            for name in ("bytes", "toml", "folder", "object"):
                with self.subTest(rel=rel, name=name):
                    self.start()
                    path = self.root / rel
                    if name == "object":
                        blob = git(self.root, "rev-parse", f"HEAD:{rel}")
                        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
                    elif name == "folder":
                        git(self.root, "rm", "-q", rel)
                        self.write(f"{rel}/x", "x\n")
                        self.commit("a folder in its place")
                        git(self.root, "rm", "-q", "-r", rel)
                    else:
                        path.write_bytes(b"# \xff\n" + good.encode() if name == "bytes" else b"[[ruling]\n")
                        self.commit("a broken file")
                    self.write(rel, good)
                    with self.assertRaisesRegex(CR.RulingsError, rel):
                        self.problems()

    def test_an_archive_with_no_rows_fails_now_and_at_the_base(self) -> None:
        self.write(CR.ARCHIVE, "# no rows\n")
        with self.assertRaisesRegex(CR.RulingsError, rf"{CR.ARCHIVE}: no \[\[withdrawn\]\] row"):
            self.problems()
        self.commit("an archive with no rows")
        self.write(CR.ARCHIVE, gone())
        with self.assertRaisesRegex(CR.RulingsError, rf"{CR.ARCHIVE} at {self.base[:12]}: no \[\[withdrawn\]\] row"):
            self.problems()

    def test_the_registry_takes_no_withdrawn_row(self) -> None:
        self.write(CR.REGISTRY, row() + gone("R91"))
        with self.assertRaisesRegex(CR.RulingsError, r"unknown tables \['withdrawn'\]"):
            self.problems()


class Base(Repo):
    def test_check_base_names_the_commit(self) -> None:
        with mock.patch.dict(os.environ, {ratchet_base.ENV: "HEAD"}):
            self.assertEqual(ratchet_base.resolve(self.root), self.base)

    def test_no_base_is_an_error(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != ratchet_base.ENV}
        with mock.patch.dict(os.environ, env, clear=True), self.assertRaises(ratchet_base.BaseError):
            ratchet_base.resolve(self.root)
        with mock.patch.dict(os.environ, {ratchet_base.ENV: "no-such-ref"}):
            with self.assertRaises(ratchet_base.BaseError):
                ratchet_base.resolve(self.root)

    def test_texts_reads_a_file_after_a_directory(self) -> None:
        found = ratchet_base.texts(self.root, self.base, ["docs", "docs/page.md", "gone.md"])
        self.assertEqual(found, {"docs": None, "docs/page.md": "plain\n", "gone.md": None})

    def test_main_stops_with_two_when_no_base(self) -> None:
        with mock.patch.object(CR, "ROOT", self.root), mock.patch.dict(os.environ, {ratchet_base.ENV: "no-such-ref"}):
            self.assertEqual(CR.main(), 2)


if __name__ == "__main__":
    unittest.main()
