"""rerail W2b step 3: check.yml's narrow plan (select_checks) and what check.sh and the `check` job do with it."""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import tempfile
import textwrap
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
from test_check_yml_caches import jobs
from test_check_yml_plan import step

WEBSITE = ["www/css/ai.css", "www/index.html"]


def queue() -> list[str]:
    """Every name check.sh queues in CI, once."""
    return sc.queued_names(sc.everything("all"))


def only(paths: list[str]) -> str:
    return sc.only(sc.select(paths))


def kept(pattern: str, names: list[str]) -> list[str]:
    """What check.sh keeps of `names` for CHECK_ONLY=pattern."""
    return [n for n in names if re.search(pattern, n)]


class WebsitePlan(unittest.TestCase):
    def test_it_holds_every_portal_job_every_guard_and_every_enforcer_exactly_once(self) -> None:
        ran = kept(only(WEBSITE), queue())
        portal = {u.job for u in sc.units() if re.match(r"unit-portal( |$)", u.job)}
        self.assertGreater(len(portal), 3)
        enforcers = sc.jobs_of(sc.enforcer_tests())
        self.assertGreater(len(enforcers), 10)
        for name in sorted(portal | sc.guards() | enforcers | {"public-text"}):
            with self.subTest(job=name):
                self.assertEqual(1, ran.count(name), "a job missing or queued twice")
        self.assertEqual(len(ran), len(set(ran)))

    def test_it_holds_what_the_selection_names_and_nothing_else(self) -> None:
        got = sc.select(WEBSITE)
        ran = kept(only(WEBSITE), queue())
        self.assertEqual(sorted(sc.queued_names(got)), sorted(ran))
        self.assertIn("portal skipped in CI", ran)
        self.assertNotIn("portal", ran)

    def test_a_name_with_parentheses_or_dots_matches_only_itself(self) -> None:
        names = ["unit-guards layout-editor (test_a test_b)", "unit-guards layout-editor Xtest_a test_bX", "a.b", "axb"]
        self.assertEqual(["a.b"], kept("^(" + sc.ere("a.b") + ")$", names))
        self.assertEqual(names[:1], kept("^(" + sc.ere(names[0]) + ")$", names))


class EverythingPlan(unittest.TestCase):
    def test_a_full_path_plans_no_only(self) -> None:
        for paths in (["factory/check.sh"], ["www/index.html", "tools/a.py"], [], ["newfolder/x.dat"]):
            with self.subTest(paths=paths):
                self.assertEqual("", only(paths))

    def run_main(self, text: str, out: Path, *args: str) -> int:
        with (
            mock.patch("sys.stdin", io.StringIO(text)),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            return sc.main(["-z", "--github-output", str(out), *args])

    def test_the_outputs_are_written_whole_and_only_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            self.assertEqual(0, self.run_main("www/css/ai.css\0www/index.html\0", out))
            lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
            self.assertEqual({"only", "names"}, set(lines))
            self.assertTrue(lines["only"].startswith("^(") and lines["only"].endswith(")$"))
            full = Path(tmp, "full")
            self.assertEqual(0, self.run_main("factory/check.sh\0", full))
            self.assertEqual("only=\nnames=\n", full.read_text(encoding="utf-8"))

    def test_a_selection_that_errors_writes_nothing_and_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            for err in (sc.SelectError("no GUARDS"), sc.path_kinds.KindError("bad row"), OSError("gone")):
                with self.subTest(err=err), mock.patch.object(sc, "select", side_effect=err):
                    self.assertEqual(2, self.run_main("www/index.html\0", out))
                    self.assertFalse(out.exists())

    def test_the_workflow_falls_back_to_everything(self) -> None:
        found = jobs()
        select = step(found["plan"], "select")
        self.assertIn("continue-on-error: true", select)
        self.assertIn("if: github.event_name == 'pull_request' && steps.kind.outputs.kind == 'full'", select)
        self.assertIn("git diff -z --name-status HEAD^1 HEAD", select)
        self.assertNotIn("--name-only", select)
        self.assertNotIn("--no-renames", select)
        self.assertIn("python3 factory/ci/select_checks.py -z --name-status --github-output", select)
        self.assertLess(select.index("[ -s "), select.index('>> "$GITHUB_OUTPUT"'), "empty output must write nothing")
        self.assertNotIn('--github-output "$GITHUB_OUTPUT"', select)
        checks = found["checks"]
        self.assertIn("CHECK_PLAN_ONLY: ${{ needs.plan.outputs.only }}", checks)
        self.assertNotRegex(checks, r"\n\s+CHECK_ONLY:")
        for old in ("gate_skip", "gate_keep", "CHECK_GATE", "path_gate"):
            self.assertNotIn(old, (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8"))


class MadeUpChangeSets(unittest.TestCase):
    """The history holds no change of one kind alone, so these are made up: the names select_checks returns
    that each must hold, and some it must not."""

    def assertPlan(self, paths: list[str], must: set[str], must_not: set[str]) -> None:
        got = sc.select(paths)
        names = set(sc.queued_names(got))
        self.assertFalse(got.everything, paths)
        self.assertEqual(set(), must - names, f"{paths} must select")
        self.assertEqual(set(), must_not & names, f"{paths} must not select")
        self.assertTrue(only(paths))
        self.assertEqual(set(), {"public-text", "ruff", "rulings"} - names, "what every kind runs")

    def test_website_a_stylesheet(self) -> None:
        self.assertPlan(
            ["www/css/ai.css"],
            {"portal skipped in CI", "unit-portal tiny", "unit-guards test_private_hosts"},
            {
                "crew-json",
                "unit-hart-ops",
                "unit-guards tiny",
                "unit-cats",
                "unit-wiring",
                "layout-runner",
                "panels-schematic",
            },
        )

    def test_website_the_crew_data_file(self) -> None:
        self.assertPlan(
            ["www/data/crew.json"],
            {"crew-json", "panels-schematic", "unit-hart-ops", "portal skipped in CI", "unit-portal tiny"},
            {"unit-cats", "unit-wiring", "layout-runner", "roster-locos"},
        )

    def test_ops_the_trains_master(self) -> None:
        self.assertPlan(
            ["ops/hart-ops/data/trains.csv"],
            {"hart-trains", "train-symbols", "data-schemas", "unit-hart-ops"},
            {
                "unit-portal tiny",
                "unit-cats",
                "unit-wiring",
                "layout-runner",
                "panels-tables",
            },
        )

    def test_ops_the_locos_master(self) -> None:
        self.assertPlan(
            ["ops/hart-ops/data/locos.csv"],
            {"loco-refs", "roster-locos", "fleet-gallery", "data-schemas", "unit-hart-ops"},
            {
                "unit-portal tiny",
                "unit-cats",
                "unit-wiring",
                "layout-runner",
            },
        )

    def test_layout_paths_run_everything(self) -> None:
        for paths in (["jmri/layouts/hart/output/tables.xml"], ["cats/hart_trains.csv"], ["www/css/ai.css", "cats/a"]):
            with self.subTest(paths=paths):
                self.assertTrue(sc.select(paths).everything)
                self.assertEqual("", only(paths))

    def test_both_sides_of_a_rename_and_a_mix_with_docs_stay_narrow(self) -> None:
        self.assertPlan(["www/css/ai.css", "www/css/ai-old.css"], {"unit-portal tiny"}, {"unit-cats"})
        self.assertPlan(
            ["wiki/projects/rerail.md", "www/css/ai.css"], {"unit-portal tiny", "docs-index"}, {"unit-cats"}
        )

    def test_one_code_path_makes_any_of_them_everything(self) -> None:
        for paths in (["www/css/ai.css", "www/scripts/x.py"], ["ops/hart-ops/data/trains.csv", "tools/a.sh"]):
            self.assertEqual("", only(paths), paths)


class RulingEnforcers(unittest.TestCase):
    def test_every_enforcer_test_file_exists_and_always_runs(self) -> None:
        files = sc.enforcer_tests()
        self.assertTrue(files)
        for f in files:
            with self.subTest(file=f):
                self.assertTrue((ROOT / f).is_file())
                self.assertTrue(sc.jobs_of([f]) <= sc.always()[1])

    def test_a_website_change_skips_the_deploy_and_layout_jobs_nothing_of_it_reads(self) -> None:
        got = sc.select(["www/css/ai.css"])
        for kind in ("unit-cats", "unit-wiring"):
            self.assertNotIn(kind, got.units)

    def test_every_step_a_ruling_names_runs_with_every_kind(self) -> None:
        steps = sc.enforcer_steps()
        self.assertIn("wiring-json", steps)
        for paths in (["www/css/ai.css"], ["ops/hart-ops/data/roads.csv"], ["wiki/projects/rerail.md"]):
            with self.subTest(paths=paths):
                got = sc.select(paths)
                self.assertLessEqual(
                    {"portal skipped in CI" if s == "portal" else s for s in steps}, set(sc.queued_names(got))
                )

    def test_a_ruling_step_that_is_no_step_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "wiki").mkdir()
            Path(tmp, sc.RULINGS).write_text('[[ruling]]\nenforcer = ["check:no-such-step"]\n', encoding="utf-8")
            with self.assertRaises(sc.SelectError):
                sc.enforcer_steps(Path(tmp))


def verdict_script() -> str:
    text = step(jobs()["check"], "The guards and the checks passed")
    run = text.split("        run: |\n", 1)[1]
    return textwrap.dedent(run).replace("${{ needs.plan.outputs.green_run }}", "7")


class CheckVerdict(unittest.TestCase):
    def verdict(self, kind: str, plan: str, checks: str, docs: str, guards: str = "success") -> int:
        env = {"KIND": kind, "PLAN": plan, "CHECKS": checks, "DOCS_LIGHT": docs, "GUARDS": guards}
        done = subprocess.run(
            ["bash", "-c", verdict_script()],
            env={"PATH": "/usr/bin:/bin", **env},
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode

    def test_the_checks_job_must_have_passed(self) -> None:
        self.assertEqual(0, self.verdict("full", "success", "success", "skipped"))
        for bad in ("failure", "skipped", "cancelled"):
            self.assertEqual(1, self.verdict("full", "success", bad, "skipped"), bad)
        self.assertEqual(1, self.verdict("full", "failure", "success", "skipped"))
        self.assertEqual(1, self.verdict("full", "success", "success", "success"))
        self.assertEqual(1, self.verdict("full", "success", "success", "skipped", guards="failure"))

    def test_the_docs_and_passed_paths_are_as_before(self) -> None:
        self.assertEqual(0, self.verdict("docs", "success", "skipped", "success"))
        self.assertEqual(1, self.verdict("docs", "success", "success", "skipped"))
        self.assertEqual(1, self.verdict("docs", "success", "skipped", "skipped"))
        self.assertEqual(0, self.verdict("passed", "success", "skipped", "skipped", guards="skipped"))
        self.assertEqual(1, self.verdict("passed", "failure", "skipped", "skipped", guards="skipped"))


def checked_out_queue(only: str) -> list[str]:
    """The jobs a narrowed run keeps: factory/check.sh itself, run as check.yml runs it, stopped before its jobs."""
    text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
    assert text.count("\nstart_jobs\ncollect\n") == 1, "check.sh's last lines moved"
    script = text.replace("\nstart_jobs\ncollect\n", "\nprintf 'queued:%s\\n' \"${names[@]}\"\nexit 0\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CHECK_", "GITHUB_", "HART_"))}
    env |= {"CI": "1", "CHECK_GUARDS": "elsewhere", "CHECK_PLAN_ONLY": only}
    done = subprocess.run(
        ["bash", "-c", script, str(ROOT / "factory/check.sh")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return re.findall(r"(?m)^queued:(.*)$", done.stdout)


class NarrowedQueue(unittest.TestCase):
    """The plan's own outputs and check.sh's own queue, together."""

    def outputs(self, path: str) -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            with mock.patch("sys.stdin", io.StringIO(f"M\0{path}\0")), redirect_stdout(io.StringIO()):
                self.assertEqual(0, sc.main(["-z", "--name-status", "--github-output", str(out)]))
            lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        return checked_out_queue(lines["only"]), lines["names"].split("\t")

    def test_check_sh_queues_exactly_the_names_the_plan_wrote(self) -> None:
        for path in ("www/css/ai.css", "ops/hart-ops/data/trains.csv"):
            with self.subTest(path=path):
                queued, selected = self.outputs(path)
                self.assertGreater(len(queued), 3)
                self.assertEqual(sorted(selected), sorted(queued))
                self.assertFalse(set(queued) & sc.guards(), "the checks job queues a guard")


class Checkouts(unittest.TestCase):
    def test_every_checkout_gives_up_a_stalled_fetch_and_nothing_else_does(self) -> None:
        text = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
        checkouts = [s for s in re.split(r"(?m)^      - ", text) if s.startswith("uses: actions/checkout@")]
        self.assertEqual(text.count("actions/checkout@"), len(checkouts))
        envs = [re.findall(r"(?m)^        env:.*\n((?:          .*\n)+)", checkout) for checkout in checkouts]
        for name, value in (("GIT_HTTP_LOW_SPEED_LIMIT", 1000), ("GIT_HTTP_LOW_SPEED_TIME", 30)):
            self.assertEqual(len(checkouts), text.count(name), name)
            for env in envs:
                self.assertIn(f"          {name}: {value}\n", "".join(env))


if __name__ == "__main__":
    unittest.main()
