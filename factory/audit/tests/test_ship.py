# why: the refusals of factory/ship.py (make wt, make ready): git in a temporary repo, gh faked

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

_spec = importlib.util.spec_from_file_location("hart_ship_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)

NAME_STUB = "def contains_private_name(text):\n    return 'SECRETWORD' in text\n"
GH_SHIM = '#!/bin/sh\nif [ "$1 $2" = "pr view" ] && [ -s "$GH_VIEW" ]; then cat "$GH_VIEW"; exit 0; fi\nexit 1\n'
# why: every check make ready may start is this script in the scratch repo: it logs its name and fails when told to
STEP = """import os, sys
name = os.path.basename(sys.argv[0])
with open(os.environ["STEPS"], "a") as log:
    log.write(name + "\\n")
print({"changed_kind.py": "remote: a.txt reads the plan"}.get(name, ""))
sys.exit(name == os.environ.get("FAIL"))
"""
PLAN_TEST = """import os, unittest
from pathlib import Path
PLAN = Path(".")
@unittest.skipUnless(SKIP)
class A(unittest.TestCase):
    def test_a(self):
        with open(os.environ["STEPS"], "a") as log:
            log.write("plan-test\\n")
        self.assertNotEqual("plan-test", os.environ.get("FAIL"))
""".replace("SKIP", 'PLAN.exists(), "the owner\'s plan"')  # why: whole, the line would make this file a plan test
HOST_TEST = """import os, unittest
class A(unittest.TestCase):
    def test_no_private_host_values(self):
        with open(os.environ["STEPS"], "a") as log:
            log.write("host-values\\n")
        if os.environ.get("NO_SETTINGS"):
            self.skipTest("no settings")
        self.assertNotEqual("host-values", os.environ.get("FAIL"), "x.sh:2")
    def test_other(self):
        self.fail("only the one test runs")
"""
SCRATCH = {
    "tools/hosts/tests/test_load_env.py": HOST_TEST,
    "factory/audit/check_public_text.py": STEP,
    "factory/pipeline/snapshot_golden.py": STEP,
    "factory/ci/changed_kind.py": STEP,
    "plan.py": STEP,
    "factory/check.sh": '#!/bin/sh\necho check.sh >> "$STEPS"\n',
    "factory/agent/capacity.py": "import subprocess, sys\nargs = sys.argv\n"
    "sys.exit(subprocess.run(args[args.index('--') + 1 :]).returncode)\n",
    "factory/pipeline/manifest.py": "print('levels-page python3 plan.py\\npanels-plan-lengths python3 plan.py')\n",
    "factory/ci/unit_folders.csv": "folder,job\npkg/tests,unit-pkg\n",
    "pkg/tests/test_a.py": PLAN_TEST,
    "Makefile": "pr-kind:\n\t@echo full: a.txt\n",
    SHIP.HOPS_PY: f'#!/bin/sh\nexec "{sys.executable}" "$@"\n',
}


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


class ShipCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.main, bare = root / "main", root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(bare))
        git(root, "clone", "-q", str(bare), str(self.main))
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            git(self.main, "config", k, v)
        (self.main / "ops/hart-ops/card_pipeline").mkdir(parents=True)
        (self.main / "ops/hart-ops/card_pipeline/private_name.py").write_text(NAME_STUB)
        (self.main / "a.txt").write_text("one\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "base")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.tree = self.main / ".claude/worktrees/topic"
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/topic", str(self.tree), "origin/main")
        shim = root / "bin"
        shim.mkdir()
        (shim / "gh").write_text(GH_SHIM)
        (shim / "gh").chmod(0o755)
        self.view = root / "view.json"
        self.view.write_text("")
        env = {
            "PATH": f"{shim}:{os.environ['PATH']}",
            "GH_VIEW": str(self.view),
            "HART_STEP_TIMINGS_LOG": "",
            "HART_EVENTS_DIR": "off",
            "HART_TESTS_RAN_FILE": str(root / "ran.txt"),
        }
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        for name in (SHIP.SESSION_ENV, SHIP.ATTRIBUTION_ENV):
            os.environ.pop(name, None)
        self.addCleanup(patch.stop)
        self.addCleanup(os.chdir, os.getcwd())
        (self.tree / "b.md").write_text("body\n")

    def ready(self, *args: str, cwd: Path | None = None) -> tuple[int, str]:
        os.chdir(cwd or self.tree)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()) as self.out:
            code = SHIP.main(["ready", "--title", "t", "--msg", "m", *args])
        return code, err.getvalue()

    def edit(self, name: str = "a.txt", text: str = "two\n") -> None:
        (self.tree / name).write_text(text)

    def test_main_checkout_refused(self) -> None:
        code, err = self.ready(cwd=self.main)
        self.assertEqual(code, 1)
        self.assertIn("main checkout", err)

    def test_branch_not_agent_claude_refused(self) -> None:
        git(self.tree, "branch", "-m", "other")
        code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("not agent/claude/*", err)

    def test_merged_pr_refused(self) -> None:
        self.view.write_text('{"number": 7, "url": "u", "state": "MERGED", "headRefName": "agent/claude/topic"}')
        self.edit()
        (self.tree / "b.md").write_text("body\n")
        code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("PR #7", err)
        self.assertIn("merged", err)

    def test_pr_with_another_prs_commits_refused(self) -> None:
        self.view.write_text('{"number": 8, "url": "u", "state": "OPEN", "headRefName": "agent/claude/other"}')
        git(self.main, "push", "-q", "origin", "origin/main:refs/heads/agent/claude/other")
        self.edit()
        git(self.tree, "commit", "-qam", "foreign")
        git(self.tree, "push", "-q", "origin", "HEAD:refs/heads/agent/claude/third")
        code, err = self.ready("--pr", "8", "--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("neither main nor PR #8", err)

    def test_private_name_check_that_cannot_load_refuses(self) -> None:
        (self.tree / "ops/hart-ops/card_pipeline/private_name.py").write_text("def other(): pass\n")
        (self.tree / "b.md").write_text("body\n")
        code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("could not load", err)

    def test_private_name_in_body_refused(self) -> None:
        (self.tree / "b.md").write_text("SECRETWORD\n")
        code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("private name", err)

    def test_credential_like_file_refused(self) -> None:
        (self.tree / "b.md").write_text("body\n")
        (self.tree / "api_token.txt").write_text("x\n")
        code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        self.assertIn("api_token.txt", err)

    def test_own_earlier_commit_and_tracked_token_name_pass_the_file_rules(self) -> None:
        self.view.write_text('{"number": 8, "url": "u", "state": "OPEN", "headRefName": "agent/claude/other"}')
        git(self.main, "push", "-q", "origin", "origin/main:refs/heads/agent/claude/other")
        self.edit()
        git(self.tree, "commit", "-qam", "own earlier commit")
        self.assertEqual(SHIP.continue_pr(self.tree, 8), "agent/claude/other")
        self.assertFalse(SHIP.credential_like(self.tree, "a.txt"))
        self.assertTrue(SHIP.credential_like(self.tree, "new_token.txt"))
        git(self.tree, "add", "-A")
        self.edit("my_token.py", "x\n")
        git(self.tree, "add", "my_token.py")
        git(self.tree, "commit", "-qm", "tracked now")
        self.assertFalse(SHIP.credential_like(self.tree, "my_token.py"))

    def test_prestaged_extra_refused(self) -> None:
        (self.tree / "b.md").write_text("body\n")
        self.edit("c.txt", "c\n")
        git(self.tree, "add", "c.txt")
        code, err = self.ready("--body-file", "b.md", "--files", "a.txt")
        self.assertEqual(code, 1)
        self.assertIn("already staged but not in FILES: c.txt", err)

    def test_a_badly_formatted_named_file_is_committed_formatted(self) -> None:
        sys.path.insert(0, str(hartlib.root.REPO_ROOT / "factory/audit"))
        import check_ruff  # noqa: PLC0415

        root = hartlib.root.REPO_ROOT
        try:
            ruff = check_ruff.find_ruff(check_ruff.pinned_version(root), check_ruff.candidates(root))
        except check_ruff.RuffSetupError as err:
            self.skipTest(str(err))
        env = unittest.mock.patch.dict(os.environ, {"HART_VENV": str(ruff.parent.parent)})
        env.start()
        self.addCleanup(env.stop)
        self.edit("requirements.txt", f"ruff=={check_ruff.pinned_version(root)}\n")
        self.edit("ruff.toml", "line-length = 120\n")
        self.edit("mypy.ini", "[mypy]\n")
        self.edit("c.py", "x = {  'a':1 }\n")
        os.chdir(self.tree)
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(out):
            SHIP.main(["ready", "--title", "t", "--msg", "m", "--body-file", "b.md"])
        self.assertIn("ruff format rewrote c.py", out.getvalue())
        self.assertEqual(git(self.tree, "show", "HEAD:c.py"), 'x = {"a": 1}')

    def shipped(self, fail: str = "") -> tuple[list[str], bool, str]:
        # why: (the checks that ran, whether the branch was pushed, stderr); gh pr create fails in the shim, after the push
        for name, text in SCRATCH.items():
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            self.edit(name, text)
            (self.tree / name).chmod(0o755)
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "-qm", "scratch checks")
        git(self.tree, "push", "-q", "origin", "HEAD:main")
        self.edit()
        log = self.main.parent / "steps.txt"
        env = {"STEPS": str(log), "FAIL": fail, "HART_STEP_TIMINGS_LOG": str(self.main.parent / "rows.tsv")}
        with unittest.mock.patch.dict(os.environ, env), unittest.mock.patch.object(SHIP, "link_and_init"):
            code, err = self.ready("--body-file", "b.md")
        self.assertEqual(code, 1)
        return (
            log.read_text().split(),
            bool(git(self.tree, "ls-remote", "--heads", "origin", "agent/claude/topic")),
            err,
        )

    def test_ready_starts_neither_the_named_tests_nor_the_portal_build(self) -> None:
        ran_file = self.main.parent / "ran.txt"
        ran_file.write_text("")
        ran, pushed, err = self.shipped()
        self.assertTrue(pushed, err)
        self.assertFalse(ran_file.exists(), "make ready takes the count file of the scratch run, not the caller's")
        want = ["host-values", "check_public_text.py", "snapshot_golden.py", "changed_kind.py"]
        self.assertEqual([*want, "plan.py", "plan.py", "plan-test"], ran, err)
        self.assertIn("private host values: passed\n", self.out.getvalue())
        rows = [r.split("\t")[1:3] for r in (self.main.parent / "rows.tsv").read_text().splitlines()]
        self.assertEqual(
            ["start", "commit", "merge", "checks", "tests", "push", "pr"], [n for r, n in rows if r == "ready"]
        )

    def test_no_private_host_settings_is_one_line_and_no_stop(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"NO_SETTINGS": "1"}):
            _, pushed, err = self.shipped()
        self.assertTrue(pushed, err)
        self.assertIn("private host values: skipped, no tools/env/hart.env settings here\n", self.out.getvalue())

    def test_a_failed_host_text_golden_or_plan_check_stops_the_push(self) -> None:
        for name in ("host-values", "check_public_text.py", "snapshot_golden.py", "plan.py", "plan-test"):
            with self.subTest(name):
                self.setUp()
                ran, pushed, err = self.shipped(name)
                self.assertIn(name, ran)
                self.assertFalse(pushed, err)

    def test_conflict_with_main_names_the_files(self) -> None:
        (self.tree / "b.md").write_text("body\n")
        self.edit()
        (self.main / "a.txt").write_text("three\n")
        git(self.main, "commit", "-qam", "main side")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        code, err = self.ready("--body-file", "b.md", "--files", "a.txt b.md")
        self.assertEqual(code, 1)
        self.assertIn("conflicts in: a.txt", err)

    def test_gh_runs_only_the_allowed_commands(self) -> None:
        with self.assertRaises(SHIP.ShipError):
            SHIP.gh(self.tree, "pr", "merge", "5")
        with self.assertRaises(SHIP.ShipError):
            SHIP.gh(self.tree, "pr", "edit", "5", "--title", "x")

    def test_wt_refuses_a_subagent_worktree_and_a_bad_topic(self) -> None:
        agent = self.main / ".claude/worktrees/agent-a0123456789abcdef"
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/zz", str(agent), "origin/main")
        os.chdir(agent)
        with self.assertRaisesRegex(SHIP.ShipError, "subagent's own worktree"):
            SHIP.make_worktree("new-topic", "claude")
        os.chdir(self.main)
        with self.assertRaisesRegex(SHIP.ShipError, "topic must be"):
            SHIP.make_worktree("Bad Topic", "claude")
        with self.assertRaisesRegex(SHIP.ShipError, "already exists"):
            SHIP.make_worktree("topic", "claude")


if __name__ == "__main__":
    unittest.main()
