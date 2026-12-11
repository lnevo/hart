from __future__ import annotations

import io
import os
import shutil
import subprocess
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
import rules  # noqa: E402
from test_check_rulings import ROW, Repo, git  # noqa: E402


def ruling(rid: str, scope: str, kind: str = "owner", enforcer: str = '"check:demo"', extra: str = "") -> str:
    text = ROW.format(id=rid, text=f"Rule {rid}.", enforcer=enforcer, extra=extra)
    return text.replace('scope = "session"', f"scope = {scope}").replace('kind = "owner"', f'kind = "{kind}"')


class Scope(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.write("archive/old.md", "old\n")
        git(self.root, "add", ".")

    def found(self, *rows: str) -> list[str]:
        self.write(CR.REGISTRY, "".join(rows))
        return self.problems()

    def test_all_is_for_safety_rows_and_the_three_owner_rows(self) -> None:
        self.assertEqual(self.found(ruling("R1", '"all"', "safety"), ruling("R21", '"all"')), [])
        self.assertEqual(self.found(ruling("R1", '"session"'), ruling("R42", '"all"'), ruling("R54", '"all"')), [])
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

    def test_a_glob_across_two_domains_fails_naming_them(self) -> None:
        found = self.found(ruling("R1", '["**/*.md"]'))
        self.assertTrue(
            any("R1: scope glob **/*.md spans" in p and "agents" in p and "wiring" in p for p in found), found
        )

    def test_a_glob_on_files_in_no_domain_fails(self) -> None:
        found = self.found(ruling("R1", '["archive/**"]'))
        self.assertTrue(any("R1: scope glob archive/** spans no_domain" in p for p in found), found)


class Dormant(Repo):
    def found(self, *rows: str) -> list[str]:
        self.write(CR.REGISTRY, "".join(rows))
        return self.problems()

    def judged(self, extra: str) -> str:
        return ruling("R1", '"session"', enforcer='"judgment"', extra='why = "w"\n' + extra)

    def setUp(self) -> None:
        super().setUp()
        self.write(CR.REGISTRY, self.judged(""))
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "judged")
        self.base = git(self.root, "rev-parse", "HEAD")

    def test_a_dormant_row_with_an_enforcer_passes(self) -> None:
        self.assertEqual(self.found(ruling("R2", '"session"', extra='state = "dormant"\n'), self.judged("")), [])

    def test_a_dormant_judgment_row_without_carried_by_is_refused(self) -> None:
        found = self.found(self.judged('state = "dormant"\n'))
        self.assertTrue(
            any("R1: dormant needs an enforcer that stops the act or a carried_by file" in p for p in found)
        )

    def test_carried_by_a_file_that_names_the_id_passes(self) -> None:
        self.write("docs/skill.md", "The steps carry R1.\n")
        self.assertEqual(self.found(self.judged('state = "dormant"\ncarried_by = ["docs/skill.md"]\n')), [])

    def test_carried_by_must_name_the_id_and_exist(self) -> None:
        self.write("docs/skill.md", "The steps carry R12.\n")
        found = self.found(self.judged('state = "dormant"\ncarried_by = ["docs/skill.md", "docs/gone.md"]\n'))
        self.assertIn("R1: carried_by docs/skill.md does not name R1", found)
        self.assertIn("R1: carried_by docs/gone.md is no file", found)
        found = self.found(self.judged('state = "dormant"\ncarried_by = "docs/skill.md"\n'))
        self.assertIn("R1: carried_by is a list of repo paths", found)

    def test_a_dormant_row_that_loses_its_enforcer_fails(self) -> None:
        found = self.found(
            self.judged(""), ruling("R2", '"session"', enforcer='"check:gone"', extra='state = "dormant"\n')
        )
        self.assertTrue(any("R2: no step gone" in p for p in found), found)

    def test_state_is_dormant_or_left_out(self) -> None:
        found = self.found(self.judged('state = "asleep"\n'))
        self.assertIn('R1: state is "dormant" or left out', found)


class MakeRules(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.write("factory/a.py", "x = 1\n")
        self.write(
            CR.REGISTRY,
            ruling("R1", '"all"', "safety")
            + ruling("R2", '"all"', "safety", extra='state = "dormant"\n')
            + ruling("R3", '"session"')
            + ruling("R4", '["docs/**"]')
            + ruling("R5", '["docs/**"]', extra='state = "dormant"\n')
            + ruling("R6", '["factory/**"]'),
        )
        git(self.root, "add", ".")

    def run_rules(self, *argv: str) -> tuple[int, list[str]]:
        out = io.StringIO()
        code = rules.main(list(argv), out, self.root)
        return code, out.getvalue().splitlines()

    def ids(self, lines: list[str]) -> list[str]:
        return [line.split(" ")[1] for line in lines if line.startswith("- ")]

    def test_a_domain_gets_the_active_global_rows_and_its_own(self) -> None:
        code, lines = self.run_rules("--domain", "wiring")
        self.assertEqual((0, ["R1", "R4"]), (code, self.ids(lines)))
        self.assertTrue(lines[0].startswith("Rulings for DOMAIN=wiring: 2 active"), lines[0])
        self.assertFalse(any(line.startswith("Dormant") for line in lines))

    def test_a_domain_by_its_label_name(self) -> None:
        self.assertEqual(["R1", "R6"], self.ids(self.run_rules("--domain", "Factory")[1]))

    def test_all_adds_the_dormant_ids_that_apply(self) -> None:
        _, lines = self.run_rules("--domain", "wiring", "--all")
        self.assertEqual("Dormant (an enforcer or carried_by holds them): R2 R5", lines[-1])

    def test_a_file_or_a_folder_matches_the_globs(self) -> None:
        self.assertEqual(["R1", "R4"], self.ids(self.run_rules("--file", "docs/page.md")[1]))
        self.assertEqual(["R1", "R6"], self.ids(self.run_rules("--file", "factory/")[1]))
        self.assertEqual(["R1", "R4", "R6"], self.ids(self.run_rules("--file", "docs", "--file", "factory/new.py")[1]))

    def test_neither_gives_the_global_and_session_rows(self) -> None:
        self.assertEqual(["R1", "R3"], self.ids(self.run_rules()[1]))

    def test_make_variables_come_through_the_environment(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"FILE": "docs/page.md factory/a.py", "DOMAIN": "", "ALL": "1"}),
            mock.patch.object(sys, "argv", ["rules.py"]),
        ):
            self.assertEqual(0, rules.main(None, out, self.root))
        lines = out.getvalue().splitlines()
        self.assertEqual(["R1", "R4", "R6"], self.ids(lines))
        self.assertTrue(lines[-1].endswith("R2 R5"), lines[-1])

    def test_an_unknown_domain_stops_with_two_naming_the_ids(self) -> None:
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            self.assertEqual(2, self.run_rules("--domain", "nope")[0])
        self.assertIn("one of wiring, agents", err.getvalue())


class RealRegistry(unittest.TestCase):
    def test_the_repo_scopes_and_dormant_rows_pass(self) -> None:
        rows, _ = CR.parse((ROOT / CR.REGISTRY).read_text(encoding="utf-8"), CR.REGISTRY)
        self.assertEqual([p for r in rows for p in CR.scope_shape(r) + CR.dormancy(ROOT, r)], [])
        self.assertEqual(CR.scopes(rows, CR.Domains(ROOT)), [])

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_make_rules_prints_a_domain_and_its_dormant_ids(self) -> None:
        done = subprocess.run(
            ["make", "-s", "rules", "DOMAIN=layout", "ALL=1"], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(0, done.returncode, done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("Rulings for DOMAIN=layout:"), lines[0])
        self.assertIn("- R2 (safety):", done.stdout)
        self.assertTrue(lines[-1].startswith("Dormant"), lines[-1])
        self.assertNotIn("- R3 ", done.stdout)


if __name__ == "__main__":
    unittest.main()
