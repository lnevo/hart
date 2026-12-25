"""factory/check.sh's choice of path on a scratch repo (the docs-only path, the full path and why). The verdict itself
(factory/ci/changed_kind.py) is tested in test_check_docs_only.py, whose scratch repo these use."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from test_check_docs_only import Scratch, git  # noqa: E402


class CheckSh(unittest.TestCase):
    # why: make exports PY (the repo's venv), so a test that reads check.sh's HOPS_PY sets PY itself
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Scratch(Path(self.tmp.name), with_check_sh=True)

    def test_a_docs_only_branch_takes_the_quick_path_and_says_so_first(self) -> None:
        self.s.write("wiki/decisions/ADR-1.md", "# ADR\n")
        done = self.s.check_sh(PY="python3", STUB_PIN="")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("Docs-only change (1 changed path, all Markdown docs)"), lines[0])
        self.assertIn("STUB DOCS CHECKS HOPS_PY=python3", lines)
        # not a pass of check.sh: no "ALL PASSED", and no stamp written
        self.assertNotIn("ALL PASSED", done.stdout)
        self.assertEqual("DOCS CHECKS PASSED (the docs-only path; FULL=1 runs check.sh in full)", lines[-1])

    def test_a_failed_docs_check_fails_the_run(self) -> None:
        self.s.write("wiki/a.md", "# A, edited\n")
        done = self.s.check_sh(PY="python3", STUB_PIN="", STUB_DOCS_RC="1")
        self.assertEqual(1, done.returncode)
        self.assertEqual("FAILED", done.stdout.splitlines()[-1])

    def test_the_docs_path_still_stops_on_a_wrong_plugin_pin(self) -> None:
        self.s.write("wiki/a.md", "# A, edited\n")
        done = self.s.check_sh()
        self.assertEqual(2, done.returncode)
        self.assertIn("STOP: stub: stopped before any job", done.stderr)
        self.assertNotIn("STUB DOCS CHECKS", done.stdout)

    def test_a_code_change_or_an_explicit_request_takes_the_full_path(self) -> None:
        self.s.write("tools/x.py", "x = 2\n")
        done = self.s.check_sh()
        self.assertEqual(2, done.returncode, done.stdout)  # the stub pin guard stops the full path before any job
        # the first line names the path that made it full, so a run that goes full says why
        self.assertEqual(
            "Full checks: tools/x.py is not Markdown docs (factory/ci/changed_kind.py; make pr-kind)\n",
            done.stdout,
        )
        self.s.write("tools/x.py", "x = 1\n")
        self.s.write("wiki/a.md", "# A, edited\n")
        for env in (
            {"FULL": "1"},
            {"CI": "true"},
            {"CHECK_ONLY": "phase02"},
            {"PORTAL_CHECK": "1"},
            {"CHECK_SHARD": "1/1"},
        ):
            with self.subTest(env):
                done = self.s.check_sh(**env)
                self.assertNotIn("Docs-only", done.stdout)
                self.assertNotIn("STUB DOCS CHECKS", done.stdout)
                self.assertIn("STOP: stub", done.stderr)

    def test_no_merge_base_takes_the_full_path_with_the_reason(self) -> None:
        git(self.s.repo, "update-ref", "-d", "refs/remotes/origin/main")
        self.s.write("wiki/a.md", "# A, edited\n")
        done = self.s.check_sh()
        first = done.stdout.splitlines()[0]
        self.assertTrue(
            first.startswith("Full checks: cannot tell what changed, no merge base with origin/main"), first
        )
        self.assertNotIn("STUB DOCS CHECKS", done.stdout)
        self.assertIn("STOP: stub", done.stderr)

    def test_a_crash_of_the_verdict_takes_the_full_path_and_says_so(self) -> None:
        self.s.write("factory/ci/changed_kind.py", "raise SystemExit('boom')\n")
        self.s.write("wiki/a.md", "# A, edited\n")
        done = self.s.check_sh()
        self.assertTrue(
            done.stdout.startswith("Full checks: factory/ci/changed_kind.py --git failed: boom"), done.stdout
        )
        self.assertIn("STOP: stub", done.stderr)


if __name__ == "__main__":
    unittest.main()
