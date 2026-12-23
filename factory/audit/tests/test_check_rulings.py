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

ROW = """[[ruling]]
id = "{id}"
date = "2026-12-04"
kind = "owner"
text = "{text}"
scope = "session"
enforcer = [{enforcer}]
motive = "owner"
{extra}
"""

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

    def test_a_new_row_needs_no_review_record_and_no_owner_mark_scan_runs(self) -> None:
        self.write(CR.REGISTRY, row() + row("R2", "At most 3 things.", '"judgment"', 'why = "w"'))
        self.write("docs/page.md", "plain\nthe owner said so\n")
        self.assertEqual(self.problems(), [])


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
