from __future__ import annotations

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

MARK = "(owner" + ", 2026-12-04)"
CALL = "the owner" + "'s call"

ROW = """[[ruling]]
id = "{id}"
date = "2026-12-04"
kind = "owner"
text = "{text}"
scope = "session"
enforcer = [{enforcer}]
motive = "owner"
reviewed = "a model that did not draft it"
accepted = "decision record D1"
{extra}
"""
PROVENANCE_LINES = ('reviewed = "a model that did not draft it"\n', 'accepted = "decision record D1"\n')


def bare(text: str, *keys: str) -> str:
    for line in PROVENANCE_LINES:
        if line.split(" ", 1)[0] in keys:
            text = text.replace(line, "")
    return text


DOMAINS = """no_domain = ["archive/**"]

[[domain]]
id = "wiring"
label = "Documents: docs"
paths = ["docs/**"]
publishes = []

[[domain]]
id = "agents"
label = "Factory: the rest"
paths = ["factory/**", "tests/**", ".claude/**", "wiki/**", "jmri/**", "external/**"]
publishes = []
"""


def row(rid: str = "R1", text: str = "A rule.", enforcer: str = '"check:demo"', extra: str = "") -> str:
    return ROW.format(id=rid, text=text, enforcer=enforcer, extra=extra)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        self.write("factory/pipeline/checks.toml", '[[step]]\nname = "demo"\n')
        self.write("tests/test_demo.py", "class Demo:\n    def test_one(self):\n        pass\n")
        self.write(".claude/hooks/guard.py", 'RULES = (("x", "push to main"),)\nPUBLISH = 1\n')
        self.write("wiki/decisions/ADR-001-demo.md", "# ADR\n")
        self.write("docs/page.md", "plain\n")
        self.write(CR.DOMAINS, DOMAINS)
        self.write(CR.REGISTRY, row())
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "base")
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


class History(Repo):
    def test_a_removed_row_fails_unless_withdrawn(self) -> None:
        self.write(CR.REGISTRY, row("R2"))
        self.assertTrue(any("R1: removed" in p for p in self.problems()))
        self.write(
            CR.REGISTRY,
            row("R2") + '\n[[withdrawn]]\nid = "R1"\ndate = "2026-12-01"\n'
            'withdrawn = "2026-12-04"\ntext = "A rule."\nwhy = "gone"\n',
        )
        self.assertEqual(self.problems(), [])

    def test_an_enforcer_turned_to_judgment_fails(self) -> None:
        self.write(CR.REGISTRY, row(enforcer='"judgment"', extra='why = "no check"'))
        self.assertTrue(any("became judgment" in p for p in self.problems()))

    def test_a_number_needs_a_check_or_test(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2", "At most 3 things.", '"judgment"', 'why = "w"'))
        self.assertTrue(any("R2: its text holds a number" in p for p in self.problems()))
        self.write(CR.REGISTRY, row() + row("R2", "At most 3 things.", '"test:tests/test_demo.py::test_one"'))
        self.assertEqual(self.problems(), [])

    def test_a_cited_ruling_id_is_not_a_number(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2", "Except as R1 says.", '"judgment"', 'why = "w"'))
        self.assertEqual(self.problems(), [])

    def test_an_unchanged_row_with_a_number_is_not_failed_again(self) -> None:
        self.assertEqual(
            CR.numbers(
                [{"id": "R1", "text": "3", "enforcer": ["judgment"]}],
                [{"id": "R1", "text": "3", "enforcer": ["judgment"]}],
            ),
            [],
        )


class Provenance(Repo):
    def test_a_new_row_without_reviewed_or_accepted_fails(self) -> None:
        for keys in (("reviewed",), ("accepted",), ("reviewed", "accepted")):
            with self.subTest(keys=keys):
                self.write(CR.REGISTRY, row() + bare(row("R2"), *keys))
                found = self.problems()
                self.assertEqual(sorted(found), sorted(f"R2: a new row needs {k} ({CR.PROVENANCE[k]})" for k in keys))

    def test_a_new_row_with_both_passes(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2"))
        self.assertEqual(self.problems(), [])

    def test_a_row_already_at_the_base_needs_neither(self) -> None:
        self.write(CR.REGISTRY, bare(row(), "reviewed", "accepted"))
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "old row")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write(CR.REGISTRY, bare(row(), "reviewed", "accepted") + "\n")
        self.assertEqual(self.problems(), [])

    def test_a_reworded_row_without_the_fields_fails(self) -> None:
        self.write(CR.REGISTRY, bare(row(text="A reworded rule."), "reviewed", "accepted"))
        found = self.problems()
        self.assertEqual(sorted(found), sorted(f"R1: a reworded row needs {k} ({v})" for k, v in CR.PROVENANCE.items()))

    def test_a_pending_placeholder_fails(self) -> None:
        self.write(CR.REGISTRY, row() + bare(row("R2"), "reviewed") + 'reviewed = "PENDING-CREW-REVIEW"\n')
        found = self.problems()
        self.assertTrue(any(p.startswith("R2: reviewed is a placeholder") for p in found), found)

    def test_a_withdrawn_id_brought_back_needs_both(self) -> None:
        gone = (
            '\n[[withdrawn]]\nid = "R2"\ndate = "2026-12-01"\nwithdrawn = "2026-12-04"\ntext = "A rule."\nwhy = "w"\n'
        )
        found = CR.provenance(CR.parse(row() + gone, "x"), [{"id": "R2"}])
        self.assertEqual(sorted(found), sorted(f"R2: a new row needs {k} ({v})" for k, v in CR.PROVENANCE.items()))

    def test_an_empty_or_non_text_field_fails(self) -> None:
        for value in ('""', '"  "', "3", "[]"):
            with self.subTest(value=value):
                self.write(CR.REGISTRY, row() + bare(row("R2"), "reviewed") + f"reviewed = {value}\n")
                found = self.problems()
                self.assertTrue(any(p.startswith("R2: reviewed is text") for p in found), found)


class OwnerMarks(Repo):
    def test_a_new_mark_without_a_ruling_fails(self) -> None:
        self.write("docs/page.md", f"plain\nA new rule {MARK}.\n")
        found = self.problems()
        self.assertEqual(found, [f"docs/page.md:2: {CR.NO_RULING}"])

    def test_a_new_mark_in_a_data_csv_fails(self) -> None:
        self.write("jmri/layouts/hart/data/wiring.csv", "id,note\n1,plain\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "data")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write("jmri/layouts/hart/data/wiring.csv", f"id,note\n1,plain\n2,moved {MARK}\n")
        self.assertEqual(self.problems(), [f"jmri/layouts/hart/data/wiring.csv:3: {CR.NO_RULING}"])

    def test_the_mark_forms(self) -> None:
        for text in (MARK, CALL, "Owner" + ", 2026-11-16: x", "owner" + " ruling 47", "the owner" + " said so"):
            self.assertTrue(CR.MARK.search(text), text)
        for text in ("owner" + " rulings and safety rules", "the owner" + " may say", "Owner date"):
            self.assertFalse(CR.MARK.search(text), text)

    def test_a_mark_citing_a_ruling_passes(self) -> None:
        self.write("docs/page.md", f"plain\nA rule {MARK}, R1.\nIt is {CALL} (R1).\n")
        self.assertEqual(self.problems(), [])

    def test_a_superseded_or_unknown_ruling_does_not_count(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2", extra='superseded_by = "R1"'))
        self.write("docs/page.md", f"plain\nOld rule {MARK}, R2.\nOther {MARK}, R9.\n")
        found = self.problems()
        self.assertTrue(any("cites R2, superseded; cite R1" in p for p in found), found)
        self.assertTrue(any("page.md:3" in p and CR.NO_RULING in p for p in found), found)

    def test_an_edited_or_moved_line_keeps_its_old_mark(self) -> None:
        self.write("docs/page.md", f"plain\nOld wording {MARK}.\n")
        self.write("docs/other.md", f"Moved {MARK} line.\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "marks")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write("docs/page.md", f"plain\nNew wording {MARK}.\n")
        (self.root / "docs/other.md").unlink()
        self.write("docs/moved.md", f"Moved {MARK} line.\n")
        git(self.root, "add", "-A", "docs")
        self.assertEqual(self.problems(), [])

    def test_a_deleted_mark_in_another_hunk_does_not_cover_a_new_one(self) -> None:
        said = "the owner" + " said"
        self.write("docs/page.md", f"Per {said} earlier, the pin is 3.\n" + "filler\n" * 20 + "end\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "marks")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write("docs/page.md", "filler\n" * 20 + f"end\nPer {said}: never run X on Fridays.\n")
        self.assertEqual(self.problems(), [f"docs/page.md:22: {CR.NO_RULING}"])

    def test_a_reworded_mark_in_the_same_hunk_passes(self) -> None:
        self.write("docs/page.md", f"plain\nOld wording {MARK}.\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "marks")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write("docs/page.md", f"plain\nNew wording {MARK}.\n")
        self.assertEqual(self.problems(), [])

    def test_an_exact_move_to_another_file_passes(self) -> None:
        self.write("docs/page.md", f"plain\nMoved {MARK} line.\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "marks")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write("docs/page.md", "plain\n")
        self.write("docs/elsewhere.md", f"Moved {MARK} line.\n")
        git(self.root, "add", ".")
        self.assertEqual(self.problems(), [])

    def test_paths_with_a_space_or_non_ascii_are_read(self) -> None:
        for name in ("docs/two words.md", "docs/café.md", 'docs/a"quote.md'):
            self.write(name, f"A new rule {MARK}.\n")
        git(self.root, "add", ".")
        found = sorted(self.problems())
        self.assertEqual(
            found, sorted(f"{n}:1: {CR.NO_RULING}" for n in ("docs/two words.md", "docs/café.md", 'docs/a"quote.md'))
        )

    def test_new_path_unquotes_and_strips(self) -> None:
        self.assertEqual(CR.new_path("b/docs/two words.md\t"), "docs/two words.md")
        self.assertEqual(CR.new_path('"b/docs/caf\\303\\251.md"'), "docs/café.md")
        self.assertEqual(CR.new_path('"b/docs/a\\"q\\\\.md"'), 'docs/a"q\\.md')
        self.assertEqual(CR.new_path("/dev/null"), "")

    def test_registry_archive_and_done_pages_are_not_scanned(self) -> None:
        self.write("archive/old.md", f"{MARK}\n")
        self.write("wiki/projects/done.md", f"# Done\n\nStatus: done (2026-12-04)\n\n{MARK}\n")
        self.write("wiki/projects/live.md", f"# Live\n\nStatus: active\n\n{MARK}\n")
        self.write("docs/notes.txt", f"{MARK}\n")
        git(self.root, "add", ".")
        found = self.problems()
        self.assertEqual(found, [f"wiki/projects/live.md:5: {CR.NO_RULING}"])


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
