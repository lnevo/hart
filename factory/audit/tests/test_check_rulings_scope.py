from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/audit/tests", "factory/agent")
import check_rulings as CR  # noqa: E402
from test_check_rulings import ROW, Repo, git  # noqa: E402


def ruling(rid: str, scope: str, kind: str = "owner", enforcer: str = '"check:demo"', extra: str = "") -> str:
    text = ROW.format(id=rid, text=f"Rule {rid}.", enforcer=enforcer, extra=extra)
    return text.replace('scope = "session"', f"scope = {scope}").replace('kind = "owner"', f'kind = "{kind}"')


class Scope(Repo):
    def found(self, *rows: str) -> list[str]:
        self.write(CR.REGISTRY, "".join(rows))
        return self.problems()

    def test_all_is_for_safety_rows_and_the_one_owner_row(self) -> None:
        self.assertEqual(self.found(ruling("R1", '"all"', "safety"), ruling("R21", '"all"')), [])
        found = self.found(ruling("R1", '"session"'), ruling("R42", '"all"'))
        self.assertTrue(any('R42: scope "all" is for safety rows and R21' in p for p in found), found)
        found = self.found(ruling("R1", '"all"'))
        self.assertTrue(any('R1: scope "all" is for safety rows' in p for p in found), found)

    def test_scope_is_all_session_or_a_list_of_globs(self) -> None:
        for scope in ('"docs/**"', "[]", '"elsewhere"', "[3]"):
            with self.subTest(scope=scope):
                found = self.found(ruling("R1", scope))
                self.assertTrue(any('R1: scope is "all", "session" or a list of globs' in p for p in found), found)
        self.assertEqual(self.found(ruling("R1", '["docs/**", "factory/**"]')), [])

    def test_a_glob_that_matches_no_tracked_file_fails(self) -> None:
        found = self.found(ruling("R1", '["www/**"]'))
        self.assertTrue(any("R1: scope glob www/** matches no tracked file" in p for p in found), found)


class Keys(Repo):
    def test_a_key_no_row_uses_is_refused(self) -> None:
        for key, value in (("state", '"dormant"'), ("carried_by", '["docs/page.md"]'), ("superseded_by", '"R1"')):
            with self.subTest(key=key):
                self.write(CR.REGISTRY, ruling("R1", '"session"', extra=f"{key} = {value}\n"))
                self.assertEqual(self.problems(), [f"R1: unknown key {key}"])


class Submodules(Repo):
    def setUp(self) -> None:
        super().setUp()
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{self.base},external/sub")

    def test_a_glob_inside_a_gitlink_matches_the_gitlink(self) -> None:
        where = CR.Tracked(self.root)
        self.assertEqual(["external/sub"], where.gitlinks)
        for glob in ("external/sub", "external/sub/**", "external/su*/**", "external/sub/lcos/**"):
            with self.subTest(glob=glob):
                self.assertEqual(["external/sub"], where.hits(glob))
        self.assertEqual([], where.hits("external/other/**"))
        self.assertEqual([], where.hits("external/su"))


class ScopeDrift(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.write("docs/only.md", "x\n")
        self.write(CR.REGISTRY, ruling("R1", '["docs/only.md"]'))
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "scoped")
        self.base = git(self.root, "rev-parse", "HEAD")
        git(self.root, "rm", "-q", "docs/only.md")

    def test_a_deletion_that_empties_a_glob_warns_until_the_registry_changes(self) -> None:
        found, warned = CR.report(self.root, self.base)
        self.assertEqual([], found)
        self.assertEqual(["R1: scope glob docs/only.md matches no tracked file"], warned)
        self.write(CR.REGISTRY, ruling("R1", '["docs/only.md"]', extra='gap = "g"\n'))
        found, warned = CR.report(self.root, self.base)
        self.assertIn("R1: scope glob docs/only.md matches no tracked file", found)
        self.assertEqual([], warned)

    def test_other_line_endings_are_no_edit_of_the_registry(self) -> None:
        path = self.root / CR.REGISTRY
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(([], ["R1: scope glob docs/only.md matches no tracked file"]), CR.report(self.root, self.base))

    def test_main_prints_the_warning_and_passes(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(CR, "ROOT", self.root),
            mock.patch.object(CR, "resolve", return_value=self.base),
            mock.patch.object(sys, "stdout", out),
        ):
            self.assertEqual(0, CR.main())
        self.assertIn("WARN R1: scope glob docs/only.md matches no tracked file", out.getvalue())


if __name__ == "__main__":
    unittest.main()
