"""factory/audit/trim_score.py, the repo-trim scoreboard: wiki/projects/repo-trim.md (T0)."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import trim_score as ts  # noqa: E402
import trim_since_f0  # noqa: E402

DOMAINS = textwrap.dedent(
    """\
    no_domain = ["archive/**"]

    [[domain]]
    id = "layout"
    label = "Layout"
    paths = ["jmri/**", "tools/hartlib/src/hartlib/layout/**"]
    publishes = ["tools/hartlib/src/hartlib/layout/a.py"]

    [[domain]]
    id = "factory"
    label = "Factory"
    paths = ["factory/**", "wiki/**", "AGENTS.md", "Makefile", ".claude/**"]
    publishes = []

    [[domain]]
    id = "control"
    label = "Control"
    paths = ["tools/hosts/**", "tools/other/**"]
    publishes = []

    [[domain]]
    id = "documents"
    label = "Documents"
    paths = ["docs/wiring/**", "docs/data/**"]
    publishes = []

    [[domain]]
    id = "core"
    label = "Core"
    paths = ["tools/hartlib/src/hartlib/*.py"]
    publishes = ["tools/hartlib/src/hartlib"]
    """
)
RULINGS = textwrap.dedent(
    """\
    [[ruling]]
    id = "R2"
    scope = "all"
    enforcer = ["test:factory/audit/tests/test_x.py::A"]

    [[ruling]]
    id = "R9"
    scope = "all"
    state = "dormant"

    [[ruling]]
    id = "R31"
    scope = ["jmri/**", "factory/**"]

    [[ruling]]
    id = "R48"
    scope = "jmri/**"
    state = "dormant"
    enforcer = ["test:factory/audit/tests/test_gone.py::B"]
    """
)
FILES = {
    "factory/pipeline/map/domains.toml": DOMAINS,
    "wiki/rulings.toml": RULINGS,
    "AGENTS.md": "one two three\n",
    "Makefile": "orient:\n\t@true\n",
    "factory/audit/boundaries_baseline.csv": "from,to,kind\ntools/hosts/x.py,jmri/a.py,path\nfactory/tests/t.py,jmri,path\n",
    "factory/audit/tests/test_x.py": "x = 1\nx = 2\nx = 3\n",
    "factory/agent/lanes.py": "x = 1\n" * 601,
    "factory/agent/work.py": "def git(x):\n    pass\n" + "y = 1\n" * 700,
    ".claude/hooks/h.py": "def main_checkout():\n    pass\n",
    "jmri/a.py": "z = 1\n",
    "jmri/layouts/hart/scripts/live.py": "import jmri\n",
    "jmri/layouts/hart/scripts/tool.py": "import json\n",
    "jmri/layouts/hart/scripts/run_live.sh": "true\n",
    "tools/hartlib/src/hartlib/layout/a.py": "a = 1\n",
    "tools/hartlib/src/hartlib/layout/b.py": "b = 1\n",
    "tools/hosts/x.py": "h = 1\n",
    "tools/hartlib/src/hartlib/root.py": "R = 1\n",
    "tools/hartlib/src/hartlib/film_pace.py": "F = 1\n",
    "tools/hosts/tests/test_boot.py": "import hartlib.root\n\n\nclass A:\n    def test_a(self):\n        pass\n",
    "tools/hosts/tests/test_foreign.py": "import hartlib.root\nimport hartlib.layout.a\n",
    "jmri/tests/test_dup.py": "def test_b():\n    pass\n",
    "tools/hosts/tests/test_dup.py": "def test_b():\n    pass\n",
    "tools/other/AGENTS.md": "four five\n",
    "docs/wiring/AGENTS.md": "six\n",
    "docs/data/entities.csv": "a\n",
    "archive/old.py": "o = 1\n" * 900,
}
RED = "proven-redundant tests left (T0 cache, less the mutant killers)"
GRACE = "kept as younger than the 60-day window (no catch, no ruling)"


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.cache = Path(tmp.name) / "cache"
        self.cache.mkdir()
        for rel, text in FILES.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        self.f = ts.load(self.root, self.cache)

    def values(self, c: ts.Criterion) -> dict[str, str]:
        return {i.name: i.value for i in c.items}


class Counts(Fixture):
    def test_lines_count_by_domain_and_leave_out_archive(self) -> None:
        self.assertEqual(ts.count_lines("a\nb"), 2)
        sums = ts.sums(self.f)
        self.assertEqual(sums["factory"], [601 + 702 + 2, 3])
        self.assertNotIn("no_domain", sums)

    def test_rules_count_active_global_rows_and_globs_that_cross_domains(self) -> None:
        got = self.values(ts.c1(self.f))
        self.assertEqual(got["active rows scoped all"], "1")
        self.assertEqual(got["scope globs that cross domains"], "0")
        self.assertEqual(got["make rules"], "no")
        self.assertEqual(got["rows a one-domain task prints (most)"], "2 (layout)")
        self.assertEqual(self.values(ts.c2(self.f))["state"], "R31 active, R48 dormant, R49 missing")

    def test_make_rules_is_found_in_a_domain_file_under_mk(self) -> None:
        (self.root / "factory/mk").mkdir(parents=True)
        (self.root / "factory/mk/status.mk").write_text("rules: ; @true\n", encoding="utf-8")
        subprocess.run(["git", "add", "factory/mk/status.mk"], cwd=self.root, check=True)
        self.assertEqual(self.values(ts.c1(ts.load(self.root, self.cache)))["make rules"], "yes")

    def test_a_glob_over_two_domains_is_a_crossing(self) -> None:
        self.assertEqual(ts.glob_domains(self.f, "tools/**"), {"layout", "control", "core"})

    def test_agent_docs_words_and_new_files(self) -> None:
        got = self.values(ts.c3(self.f))
        self.assertEqual(got["new files present"], "1 of 3")
        self.assertEqual(got["root plus largest domain file, words"], "5 (tools/other/AGENTS.md)")
        self.assertEqual(got["domains with an AGENTS.md"], "2 of 5")

    def test_a_test_that_imports_only_core_is_not_counted_and_a_foreign_one_is(self) -> None:
        name = "lines of test files importing only other domains (Core not counted)"
        self.assertEqual(self.values(ts.c4(self.f))[name], "2")
        self.assertEqual(ts.c4(self.f).items[0].target, "0 of 6,652")

    def test_site_or_data_modules_in_core_are_counted(self) -> None:
        self.assertEqual(self.values(ts.c8(self.f))["Site or data modules in Core"], "1")

    def test_fewer_tests_reads_coverage_when_its_signature_takes_it(self) -> None:
        self.assertEqual(ts.fewer_reading("def fewer_tests(now, was) -> list:\n"), "still counts tests")
        got = ts.fewer_reading("def fewer_tests(\n    now,\n    coverage=None,\n) -> list:\n")
        self.assertTrue(got.startswith("coverage not lower"), got)
        self.assertEqual(ts.fewer_reading(""), "fewer_tests not found")

    def test_crossings_from_tests_and_from_control_to_layout(self) -> None:
        got = self.values(ts.c5(self.f))
        self.assertEqual(got["baseline rows"], "2")
        self.assertEqual(got["rows starting in a test"], "1")
        self.assertEqual(got["rows from Control to Layout"], "1")
        self.assertEqual(got["rows with a reason"], "0 of 2")

    def test_size_helpers_seams_scripts_and_docs(self) -> None:
        self.assertEqual(self.values(ts.c9(self.f))["non-test files of 700+ lines"], "1")
        helpers = self.values(ts.c13(self.f))
        self.assertEqual(helpers["git() wrappers (factory/, .claude/hooks)"], "1, 0")
        self.assertEqual(helpers["main_checkout() copies (factory/, .claude/hooks)"], "0, 1")
        self.assertEqual(self.values(ts.c15(self.f))["seam-table files over 600 lines"], "1: lanes.py 601")
        self.assertEqual(ts.not_jython(self.f), ["jmri/layouts/hart/scripts/tool.py"])
        self.assertEqual(ts.layout_modules(self.f), ["tools/hartlib/src/hartlib/layout/a.py"])
        docs = self.values(ts.c17(self.f))
        self.assertEqual(docs["tracked files in docs/data"], "1")
        self.assertEqual(docs["Wiring paths outside docs/wiring, docs/ap, docs/benchwork"], "1")
        self.assertEqual(self.values(ts.c8(self.f))["files under tools/ outside Core and Control"], "2")

    def test_the_ceiling_check_is_yes_when_its_step_is_in_checks_toml(self) -> None:
        self.assertEqual(self.values(ts.c12(self.f))["ceiling check"], "no")
        steps = self.root / "factory/pipeline/checks.toml"
        steps.write_text(f'[[step]]\nname = "{ts.CEILING_STEP}"\n', encoding="utf-8")
        self.assertEqual(self.values(ts.c12(self.f))["ceiling check"], "yes")


class SinceF0(Fixture):
    GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x"]
    ADDED = "lines added since F0 with a reason row, capped at each file's growth"
    SCOPE = "F0-scope lines (Factory less the lines above)"
    REPORTED = "reason rows reported (file gone, or claim above real growth)"

    def setUp(self) -> None:
        super().setUp()
        subprocess.run(self.GIT, cwd=self.root, check=True)
        self.f0 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout
        # why: lanes.py grows 601 -> 604; new.py is 4 lines new since F0
        (self.root / "factory/agent/lanes.py").write_text("x = 1\n" * 604, encoding="utf-8")
        (self.root / "factory/agent/new.py").write_text("n = 1\n" * 4, encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)

    def since(self, *rows: str) -> ts.SinceF0 | None:
        text = ",".join(trim_since_f0.SINCE_COLUMNS) + "\n" + "".join(f"{r},repo-trim,why\n" for r in rows)
        (self.root / ts.SINCE_F0).write_text(text, encoding="utf-8")
        self.f = ts.load(self.root, self.cache)
        return ts.since_f0(self.f, self.f0.strip())

    def test_rows_that_match_the_real_growth_all_count(self) -> None:
        got = self.since("factory/agent/lanes.py,601,604", "factory/agent/new.py,0,4")
        self.assertEqual(got, ts.SinceF0(7, 2, ()))

    def test_a_claim_above_the_real_growth_is_capped_and_reported(self) -> None:
        got = self.since("factory/agent/lanes.py,590,604")
        self.assertEqual(got, ts.SinceF0(3, 1, ("factory/agent/lanes.py: claims +14, grew +3",)))

    def test_a_row_whose_file_is_gone_is_reported_and_counts_nothing(self) -> None:
        got = self.since("factory/agent/gone.py,0,50", "factory/agent/new.py,0,4")
        self.assertEqual(got, ts.SinceF0(4, 2, ("factory/agent/gone.py: gone",)))

    def test_a_row_outside_factory_code_or_with_a_bad_number_is_reported(self) -> None:
        got = self.since("jmri/a.py,0,1", "factory/audit/tests/test_x.py,0,3", "factory/agent/new.py,0,four")
        self.assertIsNotNone(got)
        assert got is not None
        self.assertEqual(got.counted, 0)
        self.assertEqual(len(got.reported), 3)
        self.assertIn("not a whole number", got.reported[2])

    def test_criterion_12_prints_lines_now_the_reasoned_lines_and_the_f0_scope(self) -> None:
        self.since("factory/agent/lanes.py,601,604", "factory/agent/new.py,0,4")
        with unittest.mock.patch.object(ts, "F0_COMMIT", self.f0.strip()):
            got = self.values(ts.c12(self.f))
        now = int(got["Factory non-test Python lines"].replace(",", ""))
        self.assertEqual(got[self.ADDED], "7 (2 rows)")
        self.assertEqual(got[self.SCOPE], f"{now - 7:,}")
        self.assertEqual(got[self.REPORTED], "none")

    def test_no_f0_commit_or_no_file_is_not_measured(self) -> None:
        self.since("factory/agent/new.py,0,4")
        self.assertIsNone(ts.since_f0(self.f, "0" * 40))
        (self.root / ts.SINCE_F0).unlink(missing_ok=True)
        self.assertIsNone(ts.since_f0(ts.load(self.root, self.cache), self.f0.strip()))
        self.assertEqual(self.values(ts.c12(self.f))[self.SCOPE], ts.NOT)


class SinceF0Rows(unittest.TestCase):
    def test_every_row_names_a_factory_non_test_python_file(self) -> None:
        man = ts.domains.load(hartlib.root.REPO_ROOT / "factory/pipeline/map/domains.toml")
        text = (hartlib.root.REPO_ROOT / ts.SINCE_F0).read_text(encoding="utf-8")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertTrue(rows)
        bad = [r["path"] for r in rows if not r["path"].endswith(".py") or ts.is_test(r["path"])]
        bad += [r["path"] for r in rows if man.owner(r["path"]) != ts.FACTORY]
        self.assertEqual(bad, [], f"rows in {ts.SINCE_F0} must name Factory non-test .py files")
        self.assertTrue(all(r["reason"].strip() and r["project"].strip() for r in rows))


class WorkState(Fixture):
    NAME = "orient, work and lanes read one work-state module"

    def read(self, files: dict[str, str]) -> str:
        for rel, text in files.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        return self.values(ts.c13(ts.load(self.root, self.cache)))[self.NAME]

    def test_no_module_is_no(self) -> None:
        self.assertEqual(self.values(ts.c13(self.f))[self.NAME], "no: factory/agent/work_state.py is missing")

    def test_three_readers_and_no_copy_is_yes(self) -> None:
        files = {
            ts.WORK_STATE: "def pr_lane(pr):\n    pass\n",
            "factory/repo/orient.py": "import work_state\n",
            "factory/status/work_projects.py": "def lane_of(pr):\n    import work_state\n",
            "factory/agent/lanes.py": "from work_state import pr_lane\n",
        }
        self.assertEqual(self.read(files), "yes")

    def test_a_renderer_that_does_not_import_it_or_keeps_a_copy_is_no(self) -> None:
        files = {
            ts.WORK_STATE: "def lane_states(prs):\n    pass\n",
            "factory/repo/orient.py": "import work_state\n\n\ndef lane_states(prs):\n    pass\n",
            "factory/status/work_github.py": "import work_state\n\n\ndef pull_requests():\n    pass\n",
        }
        want = "no: lanes does not import it; orient.py defines lane_states; work_github.py defines pull_requests"
        self.assertEqual(self.read(files), want)


class Cache(Fixture):
    def test_an_empty_cache_is_not_measured(self) -> None:
        self.assertEqual(self.values(ts.c6(self.f))[RED], ts.NOT)
        got = self.values(ts.c7(self.f))
        self.assertEqual(got["line coverage per domain (T0 run)"], ts.NOT)
        self.assertEqual(got["seeded-mutant kill set"], ts.NOT)
        self.assertEqual(got["ruling enforcer test files present"], "1 of 2")

    def test_the_t0_files_are_read(self) -> None:
        ids = ["test_boot.A.test_a", "test_boot.A.test_gone", "test_boot.A.test_k", "test_dup.test_b", "a"]
        (self.cache / "redundant.csv").write_text("test_id,domain\n" + "".join(f"{i},x\n" for i in ids), "utf-8")
        (self.cache / "redundant_killers.txt").write_text("test_boot.A.test_k\n", encoding="utf-8")
        (self.cache / "coverage.md").write_text(
            "| domain | s | c | % |\n|---|\n| layout | 10 | 7 | 70.0 | 1 |\n| no_domain | 5 | 0 | 0.0 | 0 |\n",
            encoding="utf-8",
        )
        mutants = {"mutants": [{"status": "killed"}, {"status": "survived"}]}
        (self.cache / "mutants-0.json").write_text(json.dumps(mutants), encoding="utf-8")
        self.assertEqual(
            self.values(ts.c6(self.f))[RED],
            "1 (5 listed, 1 kill a mutant, 2 gone); ambiguous module names, not counted: test_dup",
        )
        got = self.values(ts.c7(self.f))
        self.assertEqual(got["line coverage per domain (T0 run)"], "layout 70.0%")
        self.assertEqual(got["seeded-mutant kill set"], "1 of 2 killed (mutants-0.json)")

    def test_the_f0_catches_name_the_retire_candidates(self) -> None:
        name = "check steps with a catch in 60 days, a ruling, or younger than 60 days (F0 cache)"
        self.assertEqual(self.values(ts.c14(self.f))[name], ts.NOT)
        steps = (
            '[[step]]\nname = "a"\ncmd = ["python3", "x.py"]\n[[step]]\nname = "b"\ncmd = []\n[[step]]\nname = "c"\n'
        )
        (self.root / "factory/pipeline/checks.toml").write_text(steps, encoding="utf-8")
        (self.root / "wiki/rulings.toml").write_text(
            '[[ruling]]\nid = "R1"\nenforcer = ["check:c"]\n', encoding="utf-8"
        )
        f0 = self.cache.parent / "f0"
        f0.mkdir()
        (f0 / "catches.json").write_text(json.dumps({"steps": {"a": {"catches": 2}, "b": {"catches": 0}}}), "utf-8")
        got = self.values(ts.c14(self.f))
        self.assertEqual(got[name], "2 of 3")
        self.assertEqual(got["retire candidates (no catch, no ruling, older than 60 days)"], "b")
        self.assertEqual(got[GRACE], ts.NOT)

    def test_a_step_younger_than_the_window_is_kept_and_named(self) -> None:
        self.commit_steps()
        got = self.values(ts.c14(self.f))
        self.assertEqual(
            got["check steps with a catch in 60 days, a ruling, or younger than 60 days (F0 cache)"], "1 of 2"
        )
        self.assertEqual(got["retire candidates (no catch, no ruling, older than 60 days)"], "old")
        self.assertEqual(got[GRACE], "young")
        self.assertIn("re-measure 2027-01-25", ts.c14(self.f).items[2].target)

    def test_a_shallow_clone_dates_no_step(self) -> None:
        self.commit_steps()
        clone = self.root.parent / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.root.as_uri(), str(clone)], check=True)
        self.assertIsNone(ts.step_dates(clone))
        self.assertEqual(ts.step_dates(self.root), {"old": "2026-09-01", "young": "2026-12-01"})

    def commit_steps(self) -> None:
        # why: the old step entered check.sh before the window and checks.toml after it; the young one only after
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x"]
        steps = '[[step]]\nname = "old"\ncmd = ["python3", "jmri/a.py"]\n'
        steps += '[[step]]\nname = "young"\ncmd = ["python3", "jmri/a.py"]\n'
        for day, rel, text in (
            ("2026-09-01", "earlier/check.sh", "run old python3 jmri/a.py\n" + "true\n" * 20),
            ("2026-10-01", "factory/check.sh", None),
            ("2026-12-01", "factory/pipeline/checks.toml", steps),
        ):
            subprocess.run(["git", "reset", "-q"], cwd=self.root, check=True)
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                subprocess.run(["git", "mv", "earlier/check.sh", rel], cwd=self.root, check=True)
            else:
                (self.root / rel).write_text(text, encoding="utf-8")
                subprocess.run(["git", "add", rel], cwd=self.root, check=True)
            subprocess.run([*git, f"--date={day}T12:00:00"], cwd=self.root, check=True)
        self.f = ts.load(self.root, self.cache)
        f0 = self.cache.parent / "f0"
        f0.mkdir(exist_ok=True)
        catches = {"generated": "2026-12-11T13:31:35+00:00", "days": 60, "steps": {}}
        (f0 / "catches.json").write_text(json.dumps(catches), "utf-8")


class Main(Fixture):
    def test_it_prints_all_seventeen_criteria_each_with_a_target(self) -> None:
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ts.main(["--cache", str(self.cache)], root=self.root), 0)
        rows = out.getvalue().splitlines()
        heads = [row for row in rows if not row.startswith("    ")]
        self.assertEqual([int(h.split(".")[0]) for h in heads], list(range(1, 18)))
        self.assertTrue(all("(target: " in row for row in rows if row.startswith("    ")))
        self.assertIn("lines of test files importing only other domains (Core not counted): 2", out.getvalue())


if __name__ == "__main__":
    unittest.main()
