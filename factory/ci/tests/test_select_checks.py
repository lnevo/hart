"""factory/ci/select_checks.py: the checks a change can break, every name a real queued job, every job selectable."""

from __future__ import annotations

import io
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

GUARDS = "factory/audit/tests"


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.split("\0") if p]


def everything() -> tuple[frozenset[str], frozenset[str]]:
    return frozenset(sc.step_reads()), frozenset(u.job for u in sc.units())


class Selects(unittest.TestCase):
    def test_the_site_crew_json_selects_its_checks(self) -> None:
        got = sc.select(["www/data/crew.json"])
        self.assertFalse(got.everything)
        self.assertLessEqual({"crew-json", "panels-schematic"}, got.steps)

    def test_a_website_change_is_narrow_and_keeps_what_always_runs(self) -> None:
        got = sc.select(["www/css/ai.css"])
        self.assertNotIn("layout-runner", got.steps)
        steps, jobs = sc.always()
        self.assertLessEqual(steps, got.steps)
        self.assertEqual(jobs, got.units)
        self.assertLessEqual(sc.guards(), got.steps)
        self.assertEqual(9, len(sc.guards()))
        self.assertIn("public-text", got.steps)
        self.assertLessEqual(sc.jobs_of([f"{GUARDS}/test_private_hosts.py"]), got.units)


class Everything(unittest.TestCase):
    def test_a_full_path_selects_everything(self) -> None:
        got = sc.select(["www/css/ai.css", "factory/check.sh"])
        self.assertTrue(got.everything)
        self.assertEqual(everything(), (got.steps, got.units))

    def test_an_empty_list_and_an_unmapped_path_select_everything(self) -> None:
        for paths in ([], ["", " "], ["newfolder/page.html"], ["www/index.html", "newfolder/deeper/data.csv"]):
            with self.subTest(paths=paths):
                got = sc.select(paths)
                self.assertTrue(got.everything)
                self.assertEqual(everything(), (got.steps, got.units))

    def test_the_website_and_ops_base_lists_are_what_the_plan_says(self) -> None:
        self.assertEqual(
            {"fleet-gallery", "archive-catalogue", "repo-guide", "layout-docs", "levels-page", "data-schemas"},
            sc.kind_base("website"),
        )
        self.assertEqual(
            {"roster-locos", "loco-refs", "train-symbols", "crew-json", "hart-trains", "fleet-gallery"}
            | {"archive-catalogue", "card-plugin-sync", "data-schemas"},
            sc.kind_base("ops"),
        )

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
        self.assertLessEqual(sc.kind_base("docs"), both.steps)

    def test_the_docs_base_is_the_docs_only_path(self) -> None:
        steps = sc.kind_base("docs")
        self.assertEqual(sc.docs_steps(), steps)
        self.assertLessEqual({"repo-guide", "jmri-additions", "docs-index", "public-text"}, steps)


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

    def test_ci_runs_only_the_kept_files(self) -> None:
        self.assertEqual(set(sc.kept()), {u.test for u in sc.units()})
        self.assertLessEqual({t.split("::")[0] for t in sc.ALWAYS_TESTS}, set(sc.kept()))
        hosts = "tools/hosts/tests"
        self.assertEqual(
            {
                f"{hosts}/test_deploy_gates.py::PiChangedSinceLastDeploy",
                f"{hosts}/test_deploy_gates_ship.py::LiveCheckoutRuns",
                f"{hosts}/test_deploy_gates_ship.py::OperatingFlagRefusal",
                f"{hosts}/test_deploy_gates_ship.py::StepsRunAlone",
            },
            set(sc.kept_lines()) - set(sc.kept()),
        )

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
                    self.assertIn(job, sc.declared_hits([path]))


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
        run = self.run_cli("www/data/crew.json\0", "-z")
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertIn("crew-json", run.stdout.splitlines())
        self.assertNotIn("layout-runner", run.stdout.splitlines())

    def names(self, text: str) -> list[str]:
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(text)), redirect_stdout(out):
            self.assertEqual(0, sc.main(["-z", "--name-status"]))
        return out.getvalue().splitlines()

    def test_only_edited_files_narrow_and_any_other_status_runs_everything(self) -> None:
        narrow = self.names("M\0www/css/ai.css\0M\0www/index.html\0")
        self.assertNotIn("layout-runner", narrow)
        every = set(sc.queued_names(sc.everything("all")))
        for text in (
            "A\0www/new.html\0",
            "D\0www/old.html\0",
            "T\0www/css/ai.css\0",
            "R100\0www/css/old.css\0www/css/ai.css\0",
            "C075\0www/css/old.css\0www/css/ai.css\0",
            "M\0www/css/ai.css\0A\0www/new.html\0",
            "",
        ):
            with self.subTest(text=text):
                self.assertEqual(every, set(self.names(text)))

    def test_a_status_list_that_does_not_parse_is_exit_2(self) -> None:
        for text in ("M\0", "M\0www/a.css\0A\0", "R100\0a.css\0", "X\0www/a.css\0"):
            with (
                self.subTest(text=text),
                mock.patch("sys.stdin", io.StringIO(text)),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(2, sc.main(["-z", "--name-status"]))
        self.assertEqual(2, self.run_cli("M\0", "-z", "--name-status").returncode, "the process's own exit code")

    def test_a_bad_call_is_exit_2(self) -> None:
        self.assertEqual(2, self.run_cli("", "--bad").returncode)


if __name__ == "__main__":
    unittest.main()
