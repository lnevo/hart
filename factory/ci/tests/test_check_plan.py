"""rerail W2b step 3: check.yml's plan (select_checks.plan) and what the shards and the `check` job do with it."""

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
import shards
import unit_decls
from test_check_yml_caches import jobs
from test_check_yml_plan import step

WEBSITE = ["www/css/ai.css", "www/index.html"]


def queue(ci: bool = True) -> list[str]:
    """Every name check.sh queues in CI, once."""
    return sc.queued_names(sc.everything(ci, "all"), ci)


def kept(only: str, names: list[str]) -> list[str]:
    """What check.sh keeps of `names` for CHECK_ONLY=only, then for CHECK_SHARD=1/1."""
    named = [n for n in names if re.search(only, n)]
    return [named[k] for k in shards.pick("1/1", named)]


class OneShardWebsitePlan(unittest.TestCase):
    def test_it_holds_every_portal_job_every_guard_and_every_enforcer_exactly_once(self) -> None:
        plan = sc.plan(WEBSITE, ci=True)
        self.assertEqual(1, plan.shards)
        ran = kept(plan.only, queue())
        portal = {u.job for u in sc.units(True) if re.match(r"unit-portal( |$)", u.job)}
        self.assertGreater(len(portal), 3)
        enforcers = sc.jobs_of(sc.enforcer_tests(), True)
        self.assertGreater(len(enforcers), 10)
        for name in sorted(portal | sc.guards() | enforcers | {"public-text"}):
            with self.subTest(job=name):
                self.assertEqual(1, ran.count(name), "a job missing or queued twice")
        self.assertEqual(len(ran), len(set(ran)))

    def test_it_holds_what_the_selection_names_and_nothing_else(self) -> None:
        got = sc.select(WEBSITE, True)
        ran = kept(sc.plan(WEBSITE, True).only, queue())
        self.assertEqual(sorted(sc.queued_names(got, True)), sorted(ran))
        self.assertIn("portal skipped in CI", ran)
        self.assertNotIn("portal", ran)

    def test_a_name_with_parentheses_or_dots_matches_only_itself(self) -> None:
        names = ["unit-guards layout-editor (test_a test_b)", "unit-guards layout-editor Xtest_a test_bX", "a.b", "axb"]
        self.assertEqual(["a.b"], kept("^(" + sc.ere("a.b") + ")$", names))
        self.assertEqual(names[:1], kept("^(" + sc.ere(names[0]) + ")$", names))


class EverythingPlan(unittest.TestCase):
    def test_a_full_path_plans_three_shards_and_no_only(self) -> None:
        for paths in (["factory/check.sh"], ["www/index.html", "tools/a.py"], [], ["newfolder/x.dat"]):
            with self.subTest(paths=paths):
                skip = "\t".join(sorted(sc.select(paths, True).skip))
                self.assertEqual(sc.Plan(3, "", skip), sc.plan(paths, True))

    def run_main(self, text: str, out: Path, *args: str) -> int:
        with (
            mock.patch("sys.stdin", io.StringIO(text)),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            return sc.main(["-z", "--ci", "--github-output", str(out), *args])

    def test_the_outputs_are_written_whole_and_only_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            self.assertEqual(0, self.run_main("www/css/ai.css\0www/index.html\0", out))
            lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
            self.assertEqual(
                {"shards": "1", "matrix": "[1]", "skip": ""}, {k: lines[k] for k in lines if k not in ("only", "names")}
            )
            self.assertTrue(lines["only"].startswith("^(") and lines["only"].endswith(")$"))
            full = Path(tmp, "full")
            self.assertEqual(0, self.run_main("factory/check.sh\0", full))
            skip = "\t".join(sorted(sc.select(["factory/check.sh"], True).skip))
            self.assertEqual(
                f"shards=3\nmatrix=[1, 2, 3]\nskip={skip}\nonly=\nnames=\n", full.read_text(encoding="utf-8")
            )

    def test_a_selection_that_errors_writes_nothing_and_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            for err in (sc.SelectError("no GUARDS"), sc.path_kinds.KindError("bad row"), OSError("gone")):
                with self.subTest(err=err), mock.patch.object(sc, "select", side_effect=err):
                    self.assertEqual(2, self.run_main("www/index.html\0", out))
                    self.assertFalse(out.exists())

    def test_the_workflow_falls_back_to_everything_on_three_shards(self) -> None:
        found = jobs()
        select = step(found["plan"], "select")
        self.assertIn("continue-on-error: true", select)
        self.assertIn("if: github.event_name == 'pull_request' && steps.kind.outputs.kind == 'full'", select)
        self.assertIn("git diff -z --name-status HEAD^1 HEAD", select)
        self.assertNotIn("--name-only", select)
        self.assertNotIn("--no-renames", select)
        self.assertIn("python3 factory/ci/select_checks.py -z --name-status --ci --github-output", select)
        self.assertLess(select.index("[ -s "), select.index('>> "$GITHUB_OUTPUT"'), "empty output must write nothing")
        self.assertNotIn('--github-output "$GITHUB_OUTPUT"', select)
        shard = found["shard"]
        self.assertIn("shard: ${{ fromJSON(needs.plan.outputs.matrix || '[1,2,3]') }}", shard)
        self.assertIn('name: "check shard ${{ matrix.shard }}/${{ needs.plan.outputs.shards || 3 }}"', shard)
        self.assertIn("CHECK_SHARD: ${{ matrix.shard }}/${{ needs.plan.outputs.shards || 3 }}", shard)
        self.assertIn("CHECK_PLAN_ONLY: ${{ needs.plan.outputs.only }}", shard)
        self.assertIn("CHECK_PLAN_SKIP: ${{ needs.plan.outputs.skip }}", shard)
        self.assertIn("HART_PUBLIC_TEXT_BASE: ${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}", shard)
        self.assertNotRegex(shard, r"\n\s+CHECK_ONLY:")
        for old in ("gate_skip", "gate_keep", "CHECK_GATE", "path_gate"):
            self.assertNotIn(old, (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8"))


class MadeUpChangeSets(unittest.TestCase):
    """The history holds no change of one kind alone, so these are made up: the names select_checks returns with
    ci=True that each must hold, and some it must not."""

    def assertPlan(self, paths: list[str], must: set[str], must_not: set[str]) -> None:
        got = sc.select(paths, True)
        names = set(sc.queued_names(got, True))
        self.assertFalse(got.everything, paths)
        self.assertEqual(set(), must - names, f"{paths} must select")
        self.assertEqual(set(), must_not & names, f"{paths} must not select")
        self.assertEqual(1, sc.plan(paths, True).shards)
        self.assertEqual(set(), {"public-text", "ruff", "rulings"} - names, "what every kind runs")

    def test_website_a_stylesheet(self) -> None:
        self.assertPlan(
            ["www/css/ai.css"],
            {"portal skipped in CI", "unit-portal tiny", "unit-guards tiny"},
            {
                "crew-json",
                "unit-hart-ops",
                "unit-jmri-scripts",
                "unit-cats",
                "unit-wiring",
                "unit-anyrail",
                "layout-runner",
                "panels-schematic",
            },
        )

    def test_website_the_crew_data_file(self) -> None:
        self.assertPlan(
            ["www/data/crew.json"],
            {"crew-json", "panels-schematic", "unit-hart-ops", "portal skipped in CI", "unit-portal tiny"},
            {"unit-jmri-scripts", "unit-cats", "unit-wiring", "unit-anyrail", "layout-runner", "roster-locos"},
        )

    def test_ops_the_trains_master(self) -> None:
        self.assertPlan(
            ["ops/hart-ops/data/trains.csv"],
            {"hart-trains", "train-symbols", "data-schemas", "unit-hart-ops", "unit-guards test_check_locos"},
            {
                "unit-portal tiny",
                "unit-jmri-scripts",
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
                "unit-jmri-scripts",
                "unit-cats",
                "unit-wiring",
                "unit-anyrail",
                "layout-runner",
            },
        )

    def test_layout_paths_run_everything_on_three_shards(self) -> None:
        for paths in (["jmri/layouts/hart/output/tables.xml"], ["cats/hart_trains.csv"], ["www/css/ai.css", "cats/a"]):
            with self.subTest(paths=paths):
                self.assertTrue(sc.select(paths, True).everything)
                self.assertEqual((3, ""), (sc.plan(paths, True).shards, sc.plan(paths, True).only))

    def test_the_ops_roads_list_runs_the_fleet_gallery_test(self) -> None:
        got = sc.select(["ops/hart-ops/data/roads.csv"], True)
        self.assertFalse(got.everything)
        self.assertLessEqual(sc.jobs_of(["factory/audit/tests/test_check_fleet_gallery.py"], True), got.units)

    def test_both_sides_of_a_rename_and_a_mix_with_docs_stay_narrow(self) -> None:
        self.assertPlan(["www/css/ai.css", "www/css/ai-old.css"], {"unit-portal tiny"}, {"unit-cats"})
        self.assertPlan(
            ["wiki/projects/rerail.md", "www/css/ai.css"], {"unit-portal tiny", "docs-index"}, {"unit-cats"}
        )

    def test_one_code_path_makes_any_of_them_everything(self) -> None:
        for paths in (["www/css/ai.css", "www/scripts/x.py"], ["ops/hart-ops/data/trains.csv", "tools/a.sh"]):
            self.assertEqual(3, sc.plan(paths, True).shards, paths)


class RulingEnforcers(unittest.TestCase):
    def test_every_enforcer_test_file_exists_and_always_runs(self) -> None:
        files = sc.enforcer_tests()
        self.assertTrue(files)
        for f in files:
            with self.subTest(file=f):
                self.assertTrue((ROOT / f).is_file())
                self.assertTrue(sc.jobs_of([f], True) <= sc.always(True)[1])

    def test_unit_hosts_keeps_every_code_pattern_but_factory(self) -> None:
        hosts = unit_decls.BY_KIND["unit-hosts"]
        dropped = [p for p in unit_decls.CODE if p not in hosts and not p.startswith("factory/")]
        self.assertEqual([], dropped, "a unit_decls.CODE pattern is missing from unit-hosts in unit_reads.csv")

    def test_a_website_change_skips_the_deploy_and_layout_jobs_nothing_of_it_reads(self) -> None:
        got = sc.select(["www/css/ai.css"], True)
        for kind in ("unit-jmri-scripts", "unit-cats", "unit-wiring", "unit-anyrail"):
            self.assertNotIn(kind, got.units)

    def test_every_step_a_ruling_names_runs_with_every_kind(self) -> None:
        steps = sc.enforcer_steps()
        self.assertIn("wiring-json", steps)
        for paths in (["www/css/ai.css"], ["ops/hart-ops/data/roads.csv"], ["wiki/projects/rerail.md"]):
            with self.subTest(paths=paths):
                got = sc.select(paths, True)
                self.assertLessEqual(
                    {"portal skipped in CI" if s == "portal" else s for s in steps}, set(sc.queued_names(got, True))
                )

    def test_a_ruling_step_that_is_no_step_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "wiki").mkdir()
            Path(tmp, sc.RULINGS).write_text('[[ruling]]\nenforcer = ["check:no-such-step"]\n', encoding="utf-8")
            with self.assertRaises(sc.SelectError):
                sc.enforcer_steps(Path(tmp))


def verdict_script() -> str:
    text = step(jobs()["check"], "The guards and every shard passed")
    run = text.split("        run: |\n", 1)[1]
    return textwrap.dedent(run).replace("${{ needs.plan.outputs.green_run }}", "7")


def merge_script() -> str:
    run = step(jobs()["check"], "results").split("        run: |\n", 1)[1]
    return textwrap.dedent(run)


class CheckVerdict(unittest.TestCase):
    def verdict(self, kind: str, plan: str, shard: str, docs: str, count: int, guards: str = "success") -> int:
        env = {"KIND": kind, "PLAN": plan, "SHARDS": shard, "DOCS_LIGHT": docs, "GUARDS": guards}
        done = subprocess.run(
            ["bash", "-c", verdict_script()],
            env={"PATH": "/usr/bin:/bin", **env, "SHARD_COUNT": str(count)},
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode == 0 and kind == "full":
            self.assertIn(f"all {count} planned shard(s) passed", done.stdout)
        return done.returncode

    def test_one_shard_or_three_every_planned_shard_must_have_passed(self) -> None:
        for count in (1, 3):
            with self.subTest(count=count):
                self.assertEqual(0, self.verdict("full", "success", "success", "skipped", count))
                for bad in ("failure", "skipped", "cancelled"):
                    self.assertEqual(1, self.verdict("full", "success", bad, "skipped", count), bad)
                self.assertEqual(1, self.verdict("full", "failure", "success", "skipped", count))
                self.assertEqual(1, self.verdict("full", "success", "success", "success", count))
                self.assertEqual(1, self.verdict("full", "success", "success", "skipped", count, guards="failure"))

    def test_the_docs_and_passed_paths_are_as_before(self) -> None:
        self.assertEqual(0, self.verdict("docs", "success", "skipped", "success", 3))
        self.assertEqual(1, self.verdict("docs", "success", "success", "skipped", 3))
        self.assertEqual(1, self.verdict("docs", "success", "skipped", "skipped", 3))
        self.assertEqual(0, self.verdict("passed", "success", "skipped", "skipped", 3, guards="skipped"))
        self.assertEqual(1, self.verdict("passed", "failure", "skipped", "skipped", 3, guards="skipped"))

    def merge(
        self,
        count: int,
        planned: dict[int, list[str]],
        results: dict[int, list[str]],
        selected: list[str] | None = None,
    ) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            for i in results:
                # why: as actions/download-artifact does: a folder per artifact, but none for a lone one
                d = Path(tmp, "shard-results", *([f"check-results-{i}"] if len(results) > 1 else []))
                d.mkdir(parents=True)
                (d / "check-planned.txt").write_text("".join(f"{n}\n" for n in planned[i]), encoding="utf-8")
                (d / "check-results.tsv").write_text("".join(f"{n}\tpassed\n" for n in results[i]), encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": tmp, "SHARD_COUNT": str(count)}
            env["SELECTED"] = "\t".join(selected) if selected is not None else ""
            script = merge_script().replace("python3 factory/ci/shards.py", f"python3 {ROOT}/factory/ci/shards.py")
            done = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=False)
            if done.returncode == 0:
                self.assertEqual(
                    sum(map(len, results.values())), len(Path(tmp, "check-results.tsv").read_text().split("\n")) - 1
                )
            return done.returncode

    def test_the_join_reads_as_many_shards_as_the_plan_says_and_holds_them_to_their_plan(self) -> None:
        one = {1: ["a", "b", "c"]}
        self.assertEqual(0, self.merge(1, one, one))
        self.assertNotEqual(0, self.merge(1, one, {1: ["a", "c"]}), "a dropped result in a non-empty shard")
        three = {1: ["a", "b"], 2: ["c"], 3: ["d", "e"]}
        self.assertEqual(0, self.merge(3, three, three))
        self.assertNotEqual(0, self.merge(3, three, {**three, 3: ["d"]}))
        self.assertNotEqual(0, self.merge(3, one, one), "two of three shards left no results")

    def test_the_join_holds_a_narrowed_run_to_the_names_the_selection_wrote(self) -> None:
        one = {1: ["a", "b"]}
        self.assertEqual(0, self.merge(1, one, one, ["a", "b"]))
        self.assertNotEqual(0, self.merge(1, one, one, ["a", "b", "typo"]), "a selected name no queued job matched")
        self.assertNotEqual(0, self.merge(1, one, one, ["a"]), "a result nobody selected")
        self.assertEqual(0, self.merge(1, one, one), "the full path has no selection")

    def test_the_plan_hands_the_selected_names_to_the_join(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            with (
                mock.patch("sys.stdin", io.StringIO("M\0www/css/ai.css\0")),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(0, sc.main(["-z", "--name-status", "--ci", "--github-output", str(out)]))
            lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
            selected = sc.queued_names(sc.select(["www/css/ai.css"], True), True)
            self.assertEqual([n for n in selected if n not in sc.guards()], lines["names"].split("\t"))
        self.assertIn("names: ${{ steps.select.outputs.names }}", (ROOT / ".github/workflows/check.yml").read_text())
        self.assertIn("SELECTED: ${{ needs.plan.outputs.names }}", step(jobs()["check"], "results"))
        self.assertIn("--selected", merge_script())


def checked_out_queue(only: str) -> list[str]:
    """The jobs a narrowed shard keeps: factory/check.sh itself, run as check.yml runs it, stopped before its jobs."""
    text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
    assert text.count("\nstart_jobs\ncollect\n") == 1, "check.sh's last lines moved"
    script = text.replace("\nstart_jobs\ncollect\n", "\nexit 0\n")
    with tempfile.TemporaryDirectory() as tmp:
        planned = Path(tmp, "planned")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CHECK_", "GITHUB_", "HART_"))}
        env |= {"CI": "1", "CHECK_SHARD": "1/1", "CHECK_GUARDS": "elsewhere", "CHECK_PLAN_ONLY": only}
        env["CHECK_PLANNED_TO"] = str(planned)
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
        return planned.read_text(encoding="utf-8").splitlines()


class NarrowedMerge(unittest.TestCase):
    """The plan's own outputs, check.sh's own queue and check.yml's own merge step, together."""

    def outputs(self, path: str) -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            with mock.patch("sys.stdin", io.StringIO(f"M\0{path}\0")), redirect_stdout(io.StringIO()):
                self.assertEqual(0, sc.main(["-z", "--name-status", "--ci", "--github-output", str(out)]))
            lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        return checked_out_queue(lines["only"]), lines["names"].split("\t")

    def test_a_pass_of_every_queued_job_is_green_and_a_missing_result_is_not(self) -> None:
        merge = CheckVerdict().merge
        for path in ("www/css/ai.css", "ops/hart-ops/data/trains.csv"):
            with self.subTest(path=path):
                queued, selected = self.outputs(path)
                self.assertGreater(len(queued), 3)
                self.assertFalse(set(queued) & sc.guards(), "a shard queues a guard")
                self.assertEqual(0, merge(1, {1: queued}, {1: queued}, selected))
                self.assertNotEqual(0, merge(1, {1: queued}, {1: queued[1:]}, selected), "a result is missing")
                self.assertNotEqual(0, merge(1, {1: queued[1:]}, {1: queued[1:]}, selected), "a job never queued")


class CheckoutsAndTheWeightsJob(unittest.TestCase):
    def test_every_checkout_gives_up_a_stalled_fetch_and_nothing_else_does(self) -> None:
        text = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
        checkouts = [s for s in re.split(r"(?m)^      - ", text) if s.startswith("uses: actions/checkout@")]
        self.assertEqual(text.count("actions/checkout@"), len(checkouts))
        envs = [re.findall(r"(?m)^        env:.*\n((?:          .*\n)+)", checkout) for checkout in checkouts]
        for name, value in (("GIT_HTTP_LOW_SPEED_LIMIT", 1000), ("GIT_HTTP_LOW_SPEED_TIME", 30)):
            self.assertEqual(len(checkouts), text.count(name), name)
            for env in envs:
                self.assertIn(f"          {name}: {value}\n", "".join(env))

    def test_the_weights_job_gates_nothing_and_reads_only(self) -> None:
        found = jobs()
        job = found["shard-weights"]
        self.assertIn("\n    continue-on-error: true\n", job)
        self.assertIn("    permissions:\n      contents: read\n      actions: read\n", job)
        self.assertNotIn(": write", job)


if __name__ == "__main__":
    unittest.main()
