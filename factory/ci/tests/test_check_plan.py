"""What check.yml runs: every ruling's enforcer, and the `check` job's verdict on the other jobs."""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import select_checks as sc
import unit_decls
from check_yml import jobs, step

# why: archived code; check.sh does not run it
NOT_RUN = {"archive/code/wiring-refresh/tests"}


class RulingEnforcers(unittest.TestCase):
    def test_every_tracked_test_folder_runs_or_says_why_not(self) -> None:
        listed = subprocess.run(
            ["git", "ls-files", "*/tests/test*.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        folders = {str(Path(p).parent) for p in listed if not p.startswith(("external/", "reference/"))}
        known = set(unit_decls.TEST_FOLDERS) | NOT_RUN
        self.assertEqual(sorted(folders - known), [])
        self.assertEqual(sorted(known - folders), [])

    def test_every_enforcer_test_file_exists_and_always_runs(self) -> None:
        files = sc.enforcer_tests()
        self.assertTrue(files)
        ran = {u.test for u in sc.units()}
        for f in files:
            with self.subTest(file=f):
                self.assertTrue((ROOT / f).is_file())
                self.assertIn(f, ran)

    def test_every_step_a_ruling_names_is_a_job_ci_queues(self) -> None:
        listed = subprocess.run(
            [sys.executable, str(ROOT / "factory/pipeline/manifest.py"), "jobs", "check"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        queued = {line.split(" ", 1)[0] for line in listed.splitlines()}
        steps = sc.enforcers(sc.STEP_PREFIX)
        self.assertIn("wiring-json", steps)
        self.assertEqual(set(), set(steps) - queued)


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
