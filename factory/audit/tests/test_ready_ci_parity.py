"""make ready's steps against CI's checks, lane F16 of wiki/projects/process-followups.md (ready_ci_skips.toml)."""

from __future__ import annotations

import fnmatch
import functools
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT as ROOT  # noqa: E402
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import ready_tools  # noqa: E402
from ready_case import R, ReadyCase  # noqa: E402

WORKFLOW = ROOT / ".github/workflows/check.yml"
CI_JOBS = ("guards", "report-cards", "trim", "trim-measure", "habits", "shard", "check")
JOB = re.compile(r"^  ([\w-]+):\s*$")
SCRIPT = re.compile(r"(?<![\w/.-])(?:\./)?((?:factory|tools|jmri|www|ops|cats)/[\w./-]+\.(?:py|sh))")
COMMENT = re.compile(r"(^|\s)#\s.*$")
CHECK_SH = "factory/check.sh"
# why: these run check.sh's own jobs, or a subset of them, through the same manifest and unit lists
RUNS_CHECK_SH_JOBS = (CHECK_SH, "factory/ci/docs_checks.sh", "factory/ci/light_checks.sh")
GUARDS_SH = "factory/ci/guards.sh"
# why: check.yml scripts in those jobs that give no verdict, each with what it does
NOT_CHECKS = {
    "factory/audit/check_ruff.py": "--pin prints the ruff version pip installs",
    "jmri/build/schematic/build_panels.sh": "warms the schematic cache; `|| echo` drops its verdict",
    "factory/ci/shards.py": "merges the shards' job results into one list",
}
# why: check.sh queues `later "portal skipped in CI" true` in place of the portal step when CI is set
NOT_IN_CI = {"portal": 'later "portal skipped in CI" true'}
# why: the Makefile's static target drops the panels jobs this way
STATIC_SOURCE = "grep -v '^panels-'"


def job_texts(text: str) -> dict[str, str]:
    jobs: dict[str, list[str]] = {}
    inside, name = False, ""
    for line in text.splitlines():
        if line.startswith("jobs:"):
            inside = True
            continue
        if inside and (m := JOB.match(line)):
            name = m.group(1)
            jobs[name] = []
        elif inside and name:
            jobs[name].append(line)
    return {k: "\n".join(v) for k, v in jobs.items()}


def scripts_of(text: str) -> set[str]:
    found: set[str] = set()
    for line in text.splitlines():
        found |= set(SCRIPT.findall(COMMENT.sub("", line)))
    return found


def ci_scripts() -> set[str]:
    jobs = job_texts(WORKFLOW.read_text(encoding="utf-8"))
    missing = [j for j in CI_JOBS if j not in jobs]
    if missing:
        raise AssertionError(f"check.yml has no job {missing}; CI_JOBS names the jobs that give a verdict")
    return set().union(*(scripts_of(jobs[j]) for j in CI_JOBS))


def run_out(*argv: str) -> list[str]:
    done = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}): {done.stderr}")
    return [line for line in done.stdout.splitlines() if line.strip()]


@functools.cache
def manifest_lines(*group: str) -> list[str]:
    return run_out(sys.executable, "factory/pipeline/manifest.py", "jobs", "check", *group)


def step_script(line: str) -> str:
    words = line.split()[1:]
    return next((w for w in words if w.endswith((".py", ".sh"))), "")


def unit_kinds() -> set[str]:
    rows = (ROOT / "factory/ci/unit_folders.csv").read_text(encoding="utf-8").splitlines()[1:]
    return {row.split(",", 1)[1].split()[0] for row in rows if row.split(",", 1)[1].strip()}


def check_sh_jobs() -> set[str]:
    steps = {line.split()[0] for line in manifest_lines("--group", "static") + manifest_lines("--ungrouped")}
    return (steps - set(NOT_IN_CI)) | unit_kinds()


def ci_checks() -> set[str]:
    checks: set[str] = set()
    for script in ci_scripts() - set(NOT_CHECKS):
        if script in RUNS_CHECK_SH_JOBS:
            checks |= check_sh_jobs()
        elif script == GUARDS_SH:
            checks |= set(run_out("bash", GUARDS_SH, "--names", "first"))
        else:
            checks.add(PurePosixPath(script).name)
    return checks


def ready_scripts() -> set[str]:
    tools = ready_tools.Tools()
    steps = [*tools.checks, *tools.data_tests, tools.report_cards, tools.ux_changed]
    return {s.argv[1] for s in steps if s and len(s.argv) > 1 and s.argv[0] == ready_tools.PY}


def ready_covers() -> set[str]:
    scripts = ready_scripts()
    names = {PurePosixPath(s).name for s in scripts}
    covered = set(names)
    if ("make", "static") in {s.argv for s in ready_tools.CHECKS}:
        covered |= {line.split()[0] for line in manifest_lines("--group", "static")} - {
            n for n in check_sh_jobs() if n.startswith("panels-")
        }
    for line in manifest_lines("--group", "static") + manifest_lines("--ungrouped"):
        if step_script(line) in scripts:
            covered.add(line.split()[0])
    return covered


def matches(check: str, skip: ready_tools.CiSkip) -> bool:
    return fnmatch.fnmatchcase(check, skip.check)


class Parity(unittest.TestCase):
    checks: set[str]
    covered: set[str]
    skips: list[ready_tools.CiSkip]

    @classmethod
    def setUpClass(cls) -> None:
        cls.checks = ci_checks()
        cls.covered = ready_covers()
        cls.skips = ready_tools.ci_skips()

    def test_every_ci_check_is_run_by_make_ready_or_skipped_with_why(self) -> None:
        bare = sorted(c for c in self.checks - self.covered if not any(matches(c, s) for s in self.skips))
        self.assertEqual(
            [],
            bare,
            "CI checks make ready neither runs nor lists in factory/agent/ready_ci_skips.toml: add a make ready step "
            "(factory/agent/ready_tools.py) or a [[skip]] entry with why",
        )

    def test_every_skip_entry_matches_a_check_make_ready_skips(self) -> None:
        for skip in self.skips:
            with self.subTest(check=skip.check):
                hit = {c for c in self.checks if matches(c, skip)}
                self.assertTrue(hit - self.covered, f"{skip.check} matches no CI check make ready skips: drop it")
                self.assertEqual(set(), hit & self.covered, f"{skip.check} matches checks make ready runs")

    def test_remote_entries_are_check_sh_jobs(self) -> None:
        jobs = check_sh_jobs()
        for skip in self.skips:
            with self.subTest(check=skip.check):
                hit = {c for c in self.checks - self.covered if matches(c, skip)}
                if skip.remote:
                    self.assertEqual(set(), hit - jobs, "remote = true, but make remote's check.sh does not run these")
                else:
                    self.assertEqual(set(), hit & jobs, "remote = false, but make remote's check.sh runs these")

    def test_the_known_ci_scripts_are_there(self) -> None:
        scripts = ci_scripts()
        for script in (CHECK_SH, GUARDS_SH, "factory/agent/report_cards_gate.py", *NOT_CHECKS):
            with self.subTest(script=script):
                self.assertIn(script, scripts, "check.yml no longer runs it: update this test's lists")

    def test_the_lists_this_test_reads_still_hold(self) -> None:
        check_sh = (ROOT / CHECK_SH).read_text(encoding="utf-8")
        for name, line in NOT_IN_CI.items():
            self.assertIn(line, check_sh, f"check.sh runs {name} in CI now: drop it from NOT_IN_CI")
        self.assertIn(STATIC_SOURCE, (ROOT / "Makefile").read_text(encoding="utf-8"))
        queued = set(re.findall(r'^\s*unit "?(unit-[\w-]+)', check_sh, re.M))
        queued |= set(re.findall(r"kind=(unit-[\w-]+)", check_sh))
        self.assertEqual(set(), queued - unit_kinds(), "check.sh unit jobs missing from unit_folders.csv")

    def test_a_new_ci_script_fails_the_comparison(self) -> None:
        text = "jobs:\n  guards:\n    steps:\n      - run: python3 factory/ci/new_check.py  # a comment\n"
        self.assertEqual({"factory/ci/new_check.py"}, scripts_of(job_texts(text)["guards"]))
        self.assertEqual(set(), scripts_of("      # python3 factory/ci/old.py\n"))


class SkipLine(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "skips.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_line_names_each_check_and_why(self) -> None:
        line = ready_tools.ci_skip_line(False)
        for skip in ready_tools.ci_skips():
            self.assertIn(f"{skip.check}: {skip.why}", line)
        self.assertEqual(1, len(line.splitlines()))

    def test_after_make_remote_only_the_checks_it_did_not_run(self) -> None:
        path = self.write(
            '[[skip]]\ncheck = "unit-*"\nwhy = "slow"\nremote = true\n\n'
            '[[skip]]\ncheck = "trim_coverage.py"\nwhy = "guards job"\nremote = false\n'
        )
        self.assertIn("unit-*: slow", ready_tools.ci_skip_line(False, path))
        line = ready_tools.ci_skip_line(True, path)
        self.assertNotIn("unit-*", line)
        self.assertIn("trim_coverage.py: guards job", line)

    def test_a_list_that_does_not_load_is_said(self) -> None:
        for text in (
            '[[skip]]\ncheck = "x"\nremote = true\n',
            '[[skip]]\ncheck = "x"\nwhy = ""\nremote = true\n',
            '[[skip]]\ncheck = "x"\nwhy = "y"\nremote = "yes"\n',
            "other = 1\n",
            "[[skip]\n",
        ):
            with self.subTest(text=text):
                self.assertIn("unknown, skips.toml did not load", ready_tools.ci_skip_line(False, self.write(text)))


class ReadyPrintsTheLine(ReadyCase):
    def test_a_github_gate_prints_every_skip(self) -> None:
        said: list[str] = []
        self.gate = "github: nothing private"
        self.change()
        self.ship(say=said.append)
        self.assertIn(ready_tools.ci_skip_line(False), said)

    def test_a_remote_gate_prints_only_what_make_remote_did_not_run(self) -> None:
        said: list[str] = []
        self.change()
        self.ship(say=said.append)
        self.assertIn(R.ci_skip_line(True), said)
        self.assertNotIn(R.ci_skip_line(False), said)


if __name__ == "__main__":
    unittest.main()
