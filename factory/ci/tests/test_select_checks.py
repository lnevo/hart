"""factory/ci/select_checks.py: the checks a change can break, every name a real queued job, every job selectable."""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import select_checks as sc

CHECK_SH = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
GUARDS = "factory/audit/tests"
HOSTS = "tools/hosts/tests"
HART_OPS = "ops/hart-ops/tests"
PORTAL = "www/scripts/tests"


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.split("\0") if p]


def everything(ci: bool = False) -> tuple[frozenset[str], frozenset[str]]:
    return frozenset(sc.step_reads()), frozenset(u.job for u in sc.units(ci))


class Selects(unittest.TestCase):
    def assertRuns(self, path: str, tests: tuple[str, ...] = (), steps: tuple[str, ...] = ()) -> None:
        got = sc.select([path])
        self.assertFalse(got.everything, path)
        for step in steps:
            self.assertIn(step, got.steps, path)
        for test in tests:
            self.assertTrue((ROOT / test).is_file(), test)
            self.assertLessEqual(sc.jobs_of([test], False), got.units, f"{path} must run {test}")

    def test_the_site_crew_json_selects_its_check_and_both_ops_tests(self) -> None:
        self.assertRuns(
            "www/data/crew.json",
            (f"{HART_OPS}/test_crew_master.py", f"{HART_OPS}/test_dispatch_yard_sheets.py"),
            ("crew-json", "panels-schematic"),
        )
        self.assertIn("unit-hart-ops", sc.select(["www/data/crew.json"]).units)

    def test_the_ops_trains_master_selects_test_check_locos(self) -> None:
        self.assertRuns("ops/hart-ops/data/trains.csv", (f"{GUARDS}/test_check_locos.py",))

    def test_every_unit_extra_job_is_a_kind_and_a_test_file(self) -> None:
        sc.unit_decls.check_tables()
        keys = {u.key for u in sc.units(False)}
        self.assertEqual([], [k for k in (*sc.unit_decls.EXTRA, *sc.unit_decls.DOCS_K) if k not in keys])

    def test_each_reader_added_to_unit_extra_selects_its_test(self) -> None:
        for path, test in (
            ("www/css/ai.css", f"{GUARDS}/test_ai_css_print.py"),
            ("www/admin/vpn/index.html", f"{GUARDS}/test_passkey_sign_out.py"),
            ("www/remote/jobs.json", f"{GUARDS}/test_remote_portal.py"),
            ("www/library/lcos-sheets.html", f"{GUARDS}/test_lcos_head_rules_repo.py"),
            ("www/briefing/index.html", f"{GUARDS}/test_ux_facts.py"),
            ("www/option/index.html", f"{GUARDS}/test_static_page_share_image.py"),
            ("www/library/repository-guide.html", f"{GUARDS}/test_golden_renames.py"),
            ("docs/wiring/lcos/nodes/node-1.md", f"{GUARDS}/test_build_lcos_node_pages.py"),
        ):
            with self.subTest(path=path):
                self.assertRuns(path, (test,))

    def test_a_website_change_is_narrow_and_keeps_what_always_runs(self) -> None:
        got = sc.select(["www/css/ai.css"])
        self.assertNotIn("layout-runner", got.steps)
        self.assertNotIn("unit-hart-ops", got.units)
        steps, jobs = sc.always()
        self.assertLessEqual(steps, got.steps)
        self.assertLessEqual(jobs, got.units)
        self.assertLessEqual(sc.guards(), got.steps)
        self.assertEqual(9, len(sc.guards()))
        self.assertIn("public-text", got.steps)
        self.assertLessEqual(sc.jobs_of([f"{GUARDS}/test_private_hosts.py"], False), got.units)


class Everything(unittest.TestCase):
    def test_a_full_path_selects_everything(self) -> None:
        for ci in (False, True):
            got = sc.select(["www/css/ai.css", "factory/check.sh"], ci)
            self.assertTrue(got.everything)
            self.assertEqual(everything(ci), (got.steps, got.units | got.skip))
            own = {u.job for u in sc.units(ci) if u.key in sc.unit_decls.OWN}
            self.assertEqual(own - {"unit-guards test_ci_shards"}, got.skip, "only what reads check.sh stays")

    def test_an_empty_list_and_an_unmapped_path_select_everything(self) -> None:
        for paths in ([], ["", " "], ["newfolder/page.html"], ["www/index.html", "newfolder/deeper/data.csv"]):
            with self.subTest(paths=paths):
                got = sc.select(paths)
                self.assertTrue(got.everything)
                self.assertEqual(everything(), (got.steps, got.units))

    def test_the_website_and_ops_base_lists_are_what_the_plan_says(self) -> None:
        site_steps, site_jobs = sc.kind_base("website")
        self.assertEqual(
            {"fleet-gallery", "archive-catalogue", "repo-guide", "layout-docs", "levels-page", "data-schemas"},
            site_steps,
        )
        self.assertEqual({u.job for u in sc.units() if u.job.split(" ")[0] == "unit-portal"}, site_jobs)
        self.assertGreater(len(site_jobs), 3)
        steps, jobs = sc.kind_base("ops")
        self.assertEqual(
            {"roster-locos", "loco-refs", "train-symbols", "crew-json", "hart-trains", "fleet-gallery"}
            | {"archive-catalogue", "card-plugin-sync", "data-schemas"},
            steps,
        )
        self.assertEqual({"unit-hart-ops"}, jobs)

    def test_a_kind_base_row_that_names_nothing_is_refused(self) -> None:
        saved = sc.BASE_CSV
        with tempfile.TemporaryDirectory() as tmp:
            sc.BASE_CSV = Path(tmp, "base.csv")
            sc.BASE_CSV.write_text("kind,job\nwebsite,no-such-step\n", encoding="utf-8")
            try:
                with self.assertRaises(sc.SelectError):
                    sc.kind_base("website")
            finally:
                sc.BASE_CSV = saved

    def test_a_path_is_never_trimmed(self) -> None:
        self.assertTrue(sc.select(["www/css/ai.css", "   "]).everything)
        self.assertTrue(sc.select(["www/css/ai.css", " www/css/ai.css"]).everything)
        self.assertFalse(sc.select(["www/css/ai.css", ""]).everything)


class Mixed(unittest.TestCase):
    def test_a_docs_and_website_change_is_the_union_of_both(self) -> None:
        docs, site = ["wiki/projects/rerail.md"], ["www/css/ai.css"]
        both, a, b = sc.select(docs + site), sc.select(docs), sc.select(site)
        self.assertFalse(both.everything)
        self.assertEqual(a.steps | b.steps, both.steps)
        self.assertEqual(a.units | b.units, both.units)
        self.assertLessEqual(sc.kind_base("docs")[0], both.steps)
        self.assertLessEqual(sc.kind_base("website")[1], both.units)
        self.assertLessEqual(sc.kind_base("docs")[1], both.units)

    def test_the_docs_base_is_the_docs_only_path(self) -> None:
        steps, jobs = sc.kind_base("docs")
        self.assertEqual(sc.docs_steps(), steps & sc.docs_steps())
        self.assertLessEqual({"repo-guide", "jmri-additions", "docs-index", "public-text"}, steps)
        self.assertTrue(jobs)
        self.assertLessEqual(sc.jobs_of([f"{GUARDS}/test_check_docs_only.py"], False), jobs)


class Names(unittest.TestCase):
    def test_every_step_is_a_job_the_manifest_queues(self) -> None:
        out = subprocess.run(
            [sys.executable, str(ROOT / "factory/pipeline/manifest.py"), "jobs", "check"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        queued = {line.split(" ", 1)[0] for line in out.splitlines() if line}
        self.assertEqual(queued, set(sc.step_reads()))
        base = {j for jobs in sc.base_rows().values() for j in jobs}
        self.assertLessEqual(sc.always()[0] | (base & queued), queued)

    def test_every_unit_job_is_one_check_sh_queues(self) -> None:
        files = set(re.findall(r"^\s*unit_files (unit-[\w-]+) (\S+)", CHECK_SH, re.M))
        folders = set(re.findall(r"^\s*unit_folder (unit-[\w-]+) ", CHECK_SH, re.M))
        literal = set(re.findall(r'^\s*unit "?(unit-[\w-]+(?: [a-z_]\w*)?)\b[^\n]*?discover', CHECK_SH, re.M))
        literal |= set(re.findall(r"^\s*unit (unit-mimic) ", CHECK_SH, re.M)) | {"unit-hart-ops"}
        literal.discard(sc.JMRI)
        kind_folder = dict(files)
        for ci in (False, True):
            names = {u.job for u in sc.units(ci)}
            self.assertLessEqual(literal | {k for k in folders if k != sc.JMRI or ci}, names, f"ci={ci}")
            self.assertEqual(ci, sc.JMRI in names, "unit-jmri is one job in CI and one per file elsewhere")
            for u in sc.units(ci):
                kind, _, rest = u.job.partition(" ")
                with self.subTest(job=u.job, ci=ci):
                    if u.job in literal | folders:
                        continue
                    self.assertTrue(kind in kind_folder or (kind == sc.JMRI and not ci), u.job)
                    self.assertTrue(all((ROOT / test).is_file() for test in u.tests), u.job)
                    if rest != "tiny" and not rest.startswith("layout-editor"):
                        self.assertEqual((Path(u.tests[0]).stem,), (rest.split(".")[0],), u.job)

    def test_tiny_jobs_hold_the_files_no_solo_line_names(self) -> None:
        solo = sc._solo()
        for u in sc.units():
            if u.job.endswith(" tiny"):
                self.assertNotIn(u.key, solo, u.job)
                self.assertNotIn(Path(u.tests[0]).name, sc._words("SLOW"), u.job)
        self.assertTrue(any(u.job == "unit-guards tiny" for u in sc.units()))

    def test_a_bad_kind_table_is_refused(self) -> None:
        saved = sc.BASE_CSV
        try:
            sc.BASE_CSV = ROOT / "factory/ci/path_kinds.csv"
            with self.assertRaises(sc.SelectError):
                sc.base_rows()
        finally:
            sc.BASE_CSV = saved


class Reachable(unittest.TestCase):
    files: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.files = tracked()
        cls.first_under: dict[str, str | None] = {}

    def a_file_under(self, reads: tuple[str, ...]) -> str | None:
        for pattern in reads:
            if pattern not in self.first_under:
                self.first_under[pattern] = next((f for f in self.files if sc.manifest.covers(pattern, f)), None)
            if self.first_under[pattern]:
                return self.first_under[pattern]
        return None

    def test_every_manifest_step_is_selected_by_a_path_of_its_own_declaration(self) -> None:
        always_steps = sc.always()[0]
        for job, reads in sc.step_reads().items():
            with self.subTest(step=job):
                path = self.a_file_under(reads)
                if path is None:
                    self.assertIn(job, always_steps, f"{job}: no tracked file matches its declaration")
                else:
                    self.assertIn(job, sc.declared_hits([path])[0])

    def test_every_unit_job_is_selected_by_a_path_of_its_own_declaration(self) -> None:
        for ci in (False, True):
            for u in sc.units(ci):
                with self.subTest(job=u.job, ci=ci):
                    path = self.a_file_under(u.reads)
                    self.assertIsNotNone(path, f"{u.job}: no tracked file matches its declaration")
                    self.assertIn(u.job, sc.declared_hits([path or ""], ci)[1])


class Cli(unittest.TestCase):
    def run_cli(self, text: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "factory/ci/select_checks.py"), *args],
            input=text,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_it_prints_the_selection_one_name_per_line(self) -> None:
        run = self.run_cli("www/data/crew.json\n")
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("crew-json", run.stdout.splitlines())
        self.assertIn("unit-hart-ops", run.stdout.splitlines())
        run = self.run_cli("www/data/crew.json\0", "-z", "--ci")
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("crew-json", run.stdout.splitlines())
        self.assertNotIn("unit-cats", run.stdout.splitlines())

    def names(self, text: str) -> list[str]:
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(text)), redirect_stdout(out):
            self.assertEqual(0, sc.main(["-z", "--name-status", "--ci"]))
        return out.getvalue().splitlines()

    def test_only_edited_files_narrow_and_any_other_status_runs_everything(self) -> None:
        narrow = self.names("M\0www/css/ai.css\0M\0www/index.html\0")
        self.assertNotIn("unit-cats", narrow)
        for text in (
            "",
            "A\0www/new.html\0",
            "D\0www/old.html\0",
            "T\0www/css/ai.css\0",
            "R100\0www/css/old.css\0www/css/ai.css\0",
            "C075\0www/css/old.css\0www/css/ai.css\0",
            "M\0www/css/ai.css\0A\0www/new.html\0",
        ):
            with self.subTest(text=text):
                every = set(sc.queued_names(sc.everything(True, "all", ["www/new.html"] if text else []), True))
                self.assertEqual(every, set(self.names(text)))

    def test_a_status_list_that_does_not_parse_is_exit_2(self) -> None:
        for text in ("M\0", "M\0www/a.css\0A\0", "R100\0a.css\0", "X\0www/a.css\0"):
            with (
                self.subTest(text=text),
                mock.patch("sys.stdin", io.StringIO(text)),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(2, sc.main(["-z", "--name-status", "--ci"]))
        self.assertEqual(
            2, self.run_cli("M\0", "-z", "--name-status", "--ci").returncode, "the process's own exit code"
        )

    def test_a_bad_call_is_exit_2(self) -> None:
        self.assertEqual(2, self.run_cli("", "--bad").returncode)


if __name__ == "__main__":
    unittest.main()
