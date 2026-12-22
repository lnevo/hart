from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import job_timings as JT

TIMED_SH = 'source factory/pipeline/step_timings.sh\nstep_timings_open "$ROOT" check\n'
TIMED_PY = "import run_progress\nwith run_progress.timed('wait', 'x'):\n    pass\n"
PLAIN = "echo hi\n"
TIMED_DEPLOY = (
    'source "$REPO/tools/hosts/deploy/timing.sh"\ndeploy_timing_init "$REPO" deploy-site\ndeploy_phase build\n'
)
TIMED_DEPLOY_COMMON = 'source "$DEPLOY_STEPS/common.sh"\n[[ "$DO_PI" -eq 0 ]] || { deploy_phase pi-quit; pi_quit; }\n'


def jobs_file(unprofiled: list[str], *jobs: tuple[str, str]) -> str:
    head = "unprofiled = [" + ", ".join(f'"{n}"' for n in unprofiled) + "]\n"
    return head + "".join(f'\n[[job]]\nname = "{n}"\nscript = "{s}"\nwhen = "cron"\n' for n, s in jobs)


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
        self.write("a.sh", TIMED_SH)
        self.write("b.py", TIMED_PY)
        self.write("c.sh", PLAIN)
        self.write(JT.JOBS, jobs_file(["c"], ("a", "a.sh"), ("b", "b.py"), ("c", "c.sh")))
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "base")
        self.base = git(self.root, "rev-parse", "HEAD")

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def problems(self) -> list[str]:
        return JT.problems(self.root, self.base)


class Baseline(Repo):
    def test_the_base_state_passes(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_a_new_job_without_timings_fails(self) -> None:
        self.write("d.sh", PLAIN)
        self.write(JT.JOBS, jobs_file(["c"], ("a", "a.sh"), ("c", "c.sh"), ("d", "d.sh")))
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("d: records no step timings (R75)"), found)

    def test_a_new_job_with_timings_passes(self) -> None:
        self.write("d.sh", TIMED_SH)
        self.write(JT.JOBS, jobs_file(["c"], ("a", "a.sh"), ("c", "c.sh"), ("d", "d.sh")))
        self.assertEqual(self.problems(), [])

    def test_the_unprofiled_list_may_not_grow(self) -> None:
        self.write("d.sh", PLAIN)
        self.write(JT.JOBS, jobs_file(["c", "d"], ("a", "a.sh"), ("c", "c.sh"), ("d", "d.sh")))
        self.assertEqual(self.problems(), ["d: added to unprofiled; the list only shrinks (R75)"])

    def test_a_job_that_gains_timings_leaves_the_list(self) -> None:
        self.write("c.sh", TIMED_SH)
        self.assertEqual(self.problems(), ["c: records step timings now; take it off unprofiled"])
        self.write(JT.JOBS, jobs_file([], ("a", "a.sh"), ("b", "b.py"), ("c", "c.sh")))
        self.assertEqual(self.problems(), [])

    def test_a_writer_named_only_in_a_comment_or_import_is_untimed(self) -> None:
        for text in ("# TODO: use run_progress.timed here\n", "  # step_timings_open later\n", "import run_progress\n"):
            with self.subTest(text=text):
                self.write("c.sh", text)
                self.assertEqual(self.problems(), [])

    def test_a_deploy_phase_call_times_a_job(self) -> None:
        for text in (
            TIMED_DEPLOY,
            TIMED_DEPLOY_COMMON,
            "if x; then deploy_phase a\nfi\n",
            "  deploy_phase\n",
            "deploy_phase_end 1\n",
            'deploy_row "$s" ok\n',
            "{ deploy_whole pi; }\n",
        ):
            with self.subTest(text=text):
                self.write("c.sh", text)
                self.assertEqual(self.problems(), ["c: records step timings now; take it off unprofiled"])

    def test_sourcing_timing_sh_alone_is_untimed(self) -> None:
        # why: sourcing defines the functions and writes no row; only a call of a row writer times a job
        for text in (
            'source "$REPO/tools/hosts/deploy/timing.sh"\n',
            'source "$DEPLOY_STEPS_DIR/timing.sh"\n',
            ". tools/hosts/deploy/timing.sh\n",
            '[[ -f "$t" ]] && source "$HERE/deploy/timing.sh"\n',
            'source "$REPO/tools/hosts/deploy/timing.sh"\ndeploy_timing_init "$REPO" deploy-site\n',
        ):
            with self.subTest(text=text):
                self.write("c.sh", text)
                self.assertEqual(self.problems(), [])

    def test_naming_deploy_phase_or_timing_sh_without_a_call_is_untimed(self) -> None:
        for text in (
            "# Each phase is a row (deploy_phase, timing.sh)\n",
            "  # source tools/hosts/deploy/timing.sh\n",
            "deploy_phases=3\n",
            "deploy_phase=3\n",
            "deploy_phase() {\n  :\n}\n",
            'echo "deploy_phase"\n',
            "x=1  # timing via deploy_phase later\n",
            "deploy_whole_x 0\n",
            'echo "see timing.sh"\n',
            "cat tools/hosts/deploy/timing.sh\n",
            "source tools/hosts/deploy/timing.shx\n",
        ):
            with self.subTest(text=text):
                self.write("c.sh", text)
                self.assertEqual(self.problems(), [])

    def test_a_job_that_loses_its_timings_fails(self) -> None:
        self.write("a.sh", PLAIN)
        found = self.problems()
        self.assertTrue(any(p.startswith("a: records no step timings") for p in found), found)

    def test_a_job_marked_untimed_stays_on_the_list(self) -> None:
        # why: the portal cron runs a path of a timed script that writes no row; the mark keeps it on unprofiled
        self.write("c.sh", TIMED_DEPLOY)
        marked = jobs_file(["c"], ("a", "a.sh"), ("b", "b.py"))
        marked += '\n[[job]]\nname = "c"\nscript = "c.sh"\nwhen = "cron"\nuntimed = "no row"\n'
        self.write(JT.JOBS, marked)
        self.assertEqual(self.problems(), [])
        self.write(JT.JOBS, marked.replace('unprofiled = ["c"]', "unprofiled = []"))
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("c: records no step timings (R75)"), found)

    def test_a_new_file_has_no_base_list_to_grow_from(self) -> None:
        git(self.root, "rm", "-q", JT.JOBS)
        git(self.root, "commit", "-q", "-m", "no list")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.write(JT.JOBS, jobs_file(["c"], ("a", "a.sh"), ("c", "c.sh")))
        self.assertEqual(self.problems(), [])


class FailsClosed(Repo):
    def test_a_missing_script_or_unknown_name_fails(self) -> None:
        self.write(JT.JOBS, jobs_file(["c", "z"], ("a", "gone.sh"), ("c", "c.sh")))
        found = self.problems()
        self.assertIn("a: no file gone.sh", found)
        self.assertIn("z: in unprofiled but no [[job]] has that name", found)

    def test_a_name_listed_twice_fails(self) -> None:
        self.write(JT.JOBS, jobs_file(["c"], ("a", "a.sh"), ("a", "b.py"), ("c", "c.sh")))
        self.assertIn("a: listed more than once", self.problems())

    def test_a_malformed_file_is_an_error(self) -> None:
        for text in (
            "unprofiled = [",
            "other = 1\n",
            '[[job]]\nname = "a"\n',
            "unprofiled = [1]\n",
            '[[job]]\nname = "a"\nscript = ""\nwhen = "x"\n',
            '[[job]]\nname = "a"\nscript = "a.sh"\nwhen = "x"\nuntimed = ""\n',
            '[[job]]\nname = "a"\nscript = "a.sh"\nwhen = "x"\nother = "y"\n',
        ):
            with self.subTest(text=text):
                self.write(JT.JOBS, text)
                with self.assertRaises(JT.JobsError):
                    self.problems()

    def test_main_stops_with_two_when_no_base(self) -> None:
        env = {**os.environ, "CHECK_BASE": "no-such-ref"}
        out = subprocess.run(
            [sys.executable, str(ROOT / "factory/ci/job_timings.py")],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)


class RepoList(unittest.TestCase):
    def test_every_listed_script_exists_and_the_list_matches(self) -> None:
        jobs = JT.parse((ROOT / JT.JOBS).read_text(encoding="utf-8"), JT.JOBS)
        missing, found = JT.untimed(ROOT, jobs)
        self.assertEqual(found, [])
        self.assertEqual(sorted(missing), sorted(jobs.unprofiled))

    def test_the_deploy_jobs_are_timed(self) -> None:
        jobs = JT.parse((ROOT / JT.JOBS).read_text(encoding="utf-8"), JT.JOBS)
        missing, _ = JT.untimed(ROOT, jobs)
        for name in ("deploy-layout", "deploy-site-manual"):
            with self.subTest(name=name):
                self.assertNotIn(name, jobs.unprofiled)
                self.assertNotIn(name, missing)

    def test_the_portal_cron_stays_on_the_list(self) -> None:
        # why: deploy_hartrailroad.sh --portal (every minute) writes no step-timings row; R75 lists such jobs
        jobs = JT.parse((ROOT / JT.JOBS).read_text(encoding="utf-8"), JT.JOBS)
        cron = next(j for j in jobs.jobs if j.name == "deploy-site")
        self.assertIn("portal cron", cron.when)
        self.assertTrue(cron.untimed)
        self.assertIn("deploy-site", jobs.unprofiled)


if __name__ == "__main__":
    unittest.main()
