"""factory/check.sh's docs-only path: a checkout that changes only Markdown docs (factory/ci/changed_kind.py --git)
runs the quick docs checks (factory/ci/docs_checks.sh, CI's list) and stops; anything else, or no merge base, runs in
full. changed_kind.py is run on example path lists."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from repo_template import load_module

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/ci")
import changed_kind  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from hartlib.layout import devices  # noqa: E402

FIELD_MASTER = devices.field_path().relative_to(ROOT).as_posix()  # a CSV master, by the one path

manifest = load_module("pipeline_manifest", ROOT / "factory/pipeline/manifest.py")


def kind_of(paths: list[str]) -> str:
    return changed_kind.verdict(paths).kind


def checkout_line(root: Path, base: str) -> str:
    """changed_kind --git's line for the checkout at `root`."""
    v = changed_kind.checkout(root, base)
    return v if isinstance(v, str) else v.line


# check.sh's variables that pick a path; the tests start each run without them.
PATH_VARS = ("CI", "FULL", "CHECK_ONLY", "HART_TABLES", "PORTAL_CHECK", "PYTHONPATH", "CHECK_GUARDS")
# Stand-ins for what check.sh calls before and on the docs path: the plugin pin guard (STUB_PIN stops the run there,
# before any job, so a full-path run ends at once) and the docs checks (they print what they were given).
GUARD_STUB = 'hart_plugin_pin_problem() { echo "${STUB_PIN:-}"; }\n'
DOCS_STUB = '#!/usr/bin/env bash\necho "STUB DOCS CHECKS HOPS_PY=$HOPS_PY"\nexit "${STUB_DOCS_RC:-0}"\n'
NO_GUARDS_STUB = "#!/usr/bin/env bash\nexit 0\n"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


class Scratch:
    """A repo with main as origin/main, the branch `work` checked out, and wiki/a.md, tools/x.py, AGENTS.md."""

    def __init__(self, base: Path, with_check_sh: bool = False):
        self.repo = base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.invalid")
        git(self.repo, "config", "user.name", "test")
        self.write("wiki/a.md", "# A\n")
        self.write("tools/x.py", "x = 1\n")
        self.write("AGENTS.md", "# Agents\n")
        self.write(".gitignore", "/media\n__pycache__/\n")  # as the repo's
        if with_check_sh:
            for rel in (
                "factory/check.sh",
                "factory/ci/changed_kind.py",
                "factory/audit/portal_inputs.py",
                "factory/agent/git_cmd.py",
                "factory/ci/unit_env.py",
                "factory/ci/unit_env.sh",
                "factory/ci/notices.sh",
                "tools/hartlib/src/hartlib/__init__.py",
                "tools/hartlib/src/hartlib/root.py",
            ):
                self.write(rel, (ROOT / rel).read_text(encoding="utf-8"))
            self.write("tools/hosts/profile_tables_guard.sh", GUARD_STUB)
            self.write("factory/ci/docs_checks.sh", DOCS_STUB)
            self.write("factory/ci/guards.sh", NO_GUARDS_STUB)
            self.write("factory/ci/select_checks.py", "")
            self.write("numpy.py", "raise SystemExit(1)\n")
        self.commit("base")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "checkout", "-q", "-b", "work")

    def write(self, rel: str, text: str) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", message)

    def verdict(self) -> str:
        return checkout_line(self.repo, "origin/main")

    def check_sh_env(self, **env: str) -> dict[str, str]:
        """The environment check_sh runs check.sh with: the caller's, less the variables that pick its path."""
        base = {k: v for k, v in os.environ.items() if k not in PATH_VARS}
        quick = {"BASH_FUNC_sleep%%": "() { command sleep 0.02; }"}
        return {**base, **quick, "SCHEMATIC_CACHE": "", "STUB_PIN": "stub: stopped before any job", **env}

    def check_sh(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(self.repo / "factory/check.sh")],
            cwd=self.repo,
            env=self.check_sh_env(**env),
            capture_output=True,
            text=True,
            timeout=60,
        )


class Verdict(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Scratch(Path(self.tmp.name))

    def test_uncommitted_and_untracked_markdown_count(self) -> None:
        self.s.write("wiki/a.md", "# A, edited\n")
        self.assertEqual("docs: 1 changed path, all Markdown docs", self.s.verdict())
        self.s.write("wiki/new.md", "# New\n")
        self.assertEqual("docs: 2 changed paths, all Markdown docs", self.s.verdict())
        # an untracked file that is not docs makes it full, just as a committed one would
        self.s.write("wiki/new.png", "png")
        self.assertEqual("full: wiki/new.png is not Markdown docs", self.s.verdict())

    def test_skill_docs_and_the_docs_index_get_one_verdict_before_and_after_commit(self) -> None:
        self.s.write("docs/INDEX.md", "# Index\n")
        self.s.commit("index")
        git(self.s.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.s.write(".claude/skills/s/SKILL.md", "# S\n")  # untracked
        self.s.write(".claude/agents/a.md", "# A\n")
        git(self.s.repo, "add", ".claude/agents/a.md")  # staged
        self.s.write("docs/INDEX.md", "# Index\n\n- s\n")
        uncommitted = self.s.verdict()
        self.assertEqual("docs: 3 changed paths, all Markdown docs", uncommitted)
        self.s.commit("skill")
        self.assertEqual(uncommitted, self.s.verdict())

    def test_one_non_docs_path_makes_it_full(self) -> None:
        for rel, text in (
            ("tools/x.py", "x = 2\n"),
            (".claude/commands/s.md", "# S\n"),
            ("ops/AGENTS.md", "# A2\n"),
        ):
            with self.subTest(rel):
                git(self.s.repo, "reset", "-q", "--hard", "origin/main")
                git(self.s.repo, "clean", "-qfd")
                self.s.write("wiki/a.md", "# A, edited\n")
                self.s.write(rel, text)
                self.s.commit(f"change {rel}")
                verdict = self.s.verdict()
                self.assertEqual(f"full: {rel} is not Markdown docs", verdict)

    def test_no_changed_paths_is_full(self) -> None:
        self.assertEqual("full: no changed paths", self.s.verdict())

    def test_an_ignored_mirror_link_does_not_count(self) -> None:
        # a worktree links media/ to the main checkout's (gitignored): not a change of this branch
        (self.s.repo / "media").symlink_to(self.tmp.name)
        self.s.write("wiki/a.md", "# A, edited\n")
        self.assertEqual("docs: 1 changed path, all Markdown docs", self.s.verdict())

    def test_no_merge_base_is_unknown_with_the_reason(self) -> None:
        git(self.s.repo, "update-ref", "-d", "refs/remotes/origin/main")
        self.s.write("wiki/a.md", "# A, edited\n")
        verdict = self.s.verdict()
        self.assertTrue(verdict.startswith("unknown: no merge base with origin/main"), verdict)

    def test_git_that_cannot_run_is_unknown_and_not_blamed_on_the_merge_base(self) -> None:
        for err in (FileNotFoundError("git"), subprocess.TimeoutExpired(["git"], 60)):
            with self.subTest(err=type(err).__name__):
                with mock.patch.object(subprocess, "run", side_effect=err):
                    verdict = checkout_line(self.s.repo, "origin/main")
                self.assertTrue(verdict.startswith("unknown: git merge-base could not run"), verdict)
                self.assertNotIn("no merge base", verdict)

    def test_a_staged_submodule_move_is_a_change(self) -> None:
        # a gitlink staged at a new commit: the working diff leaves submodules out, the staged one must not
        sha = git(self.s.repo, "rev-parse", "HEAD").strip()
        git(self.s.repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},external/plugin")
        self.s.write("wiki/a.md", "# A, edited\n")
        self.assertEqual("full: external/plugin is not Markdown docs", self.s.verdict())


class Cli(unittest.TestCase):
    SCRIPT = ROOT / "factory/ci/changed_kind.py"

    def cli(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.SCRIPT), *args], input=stdin, capture_output=True, text=True, timeout=60
        )

    def test_bad_calls_are_usage_errors(self) -> None:
        for args in (("--base", "origin/main"), ("--git", "--base", ""), ("--git", "--base=-x")):
            with self.subTest(args):
                done = self.cli(*args)
                self.assertEqual(2, done.returncode)
                self.assertIn("--base", done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    def test_git_mode_prints_one_verdict_line(self) -> None:
        done = self.cli("--git")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertRegex(done.stdout, r"\A(docs|full|unknown): [^\n]+\n\Z")


class OneList(unittest.TestCase):
    def test_ci_and_check_sh_run_the_same_docs_checks_script(self) -> None:
        # Source text on purpose: which commands the CI workflow lists is visible only in check.yml (no CI run and
        # no YAML parser here), and the check is that no docs check is spelled out there instead of in docs_checks.sh.
        workflow = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
        step = workflow[workflow.index("      - name: Quick docs checks\n") :]
        step = step[: step.index("\n      - ", 1)]
        self.assertIn("if: env.KIND == 'docs'", step)
        # why: the step skips the guards the guards job runs (lane L19 of ci-trim) and runs the one script
        self.assertIn(
            "run: DOCS_SKIP=\"$(bash factory/ci/guards.sh --names elsewhere | paste -sd' ' -)\" "
            "bash factory/ci/docs_checks.sh",
            step,
        )
        self.assertEqual(1, step.count("bash factory/ci/docs_checks.sh"))
        self.assertNotIn("python3 ", step, "a docs check listed in the workflow, not in factory/ci/docs_checks.sh")
        # check.sh's docs-only path runs the same script: CheckSh.test_a_docs_only_branch_takes_the_quick_path_...

    def test_each_docs_check_is_also_in_the_full_run(self) -> None:
        """The docs path skips the full run, so its checks must be ones the full run makes too: the manifest's
        docs-only steps, each in the static group or a job of its own that check.sh always queues (not the portal
        build, which check.sh runs only where its inputs are)."""
        docs = manifest.select(manifest.load(), docs_only=True)
        self.assertGreaterEqual(len(docs), 6)
        for step in docs:
            with self.subTest(step.name):
                self.assertTrue(step.group == "static" or (not step.group and step.name != "portal"))
        # that docs_checks.sh takes them from the manifest and lists none by hand: the next test runs it

    def test_docs_checks_runs_every_check_and_fails_when_one_did(self) -> None:
        """Every check it runs is a docs-only step of the manifest (asked for with exactly those arguments) or one of
        its unit test lines: a check listed by hand would be one heading more."""
        self.run_docs_checks(None)
        # that docs_checks.sh takes them from the manifest and lists none by hand: the next test runs it

    def test_off_ci_each_docs_step_writes_a_timing_row_and_the_unit_tests_none(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "t.tsv"
            docs, repo = self.run_docs_checks(log)
            rows = [line.split("\t") for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([s.name for s in docs], [r[2] for r in rows])
        self.assertEqual({"docs"}, {r[1] for r in rows})
        self.assertEqual({repo.name}, {r[6] for r in rows})
        self.assertEqual(["retired-paths"], [r[2] for r in rows if r[4] == "failed"])
        self.assertEqual({"ok", "failed"}, {r[4] for r in rows})

    def run_docs_checks(self, timings: Path | None) -> tuple[list[Any], Path]:
        docs = manifest.select(manifest.load(), docs_only=True)
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "factory/ci").mkdir(parents=True)
            if timings is not None:
                (repo / "factory/pipeline").mkdir(parents=True)
                shutil.copy(ROOT / "factory/pipeline/step_timings.sh", repo / "factory/pipeline/step_timings.sh")
            shutil.copy(ROOT / "factory/ci/docs_checks.sh", repo / "factory/ci/docs_checks.sh")
            shutil.copy(ROOT / "factory/ci/unit_env.sh", repo / "factory/ci/unit_env.sh")
            (repo / "tools/env").mkdir(parents=True)
            shutil.copy(ROOT / "tools/env/repo_python.sh", repo / "tools/env/repo_python.sh")
            (repo / "lines").write_text("".join(manifest.shell_line(s) + "\n" for s in docs))
            bin_dir = repo / "bin"
            bin_dir.mkdir()
            # a python3 that answers the manifest's docs-only lines, logs each other script and fails the retired-paths
            # check only
            (bin_dir / "python3").write_text(
                "#!/usr/bin/env bash\n"
                f'if [[ "$*" == "factory/pipeline/manifest.py jobs check --docs-only" ]]; then cat "{repo}/lines"; exit 0; fi\n'
                'if [[ "$1" == factory/ci/unit_env.py ]]; then case "${2:-}" in --defaults) echo HART_EVENTS_DIR=off; exit 0;; --forced) echo HART_WIN_SSH=unit@x.invalid; exit 0;; esac; fi\n'
                'if [[ "$1" == factory/ci/unit_env.py ]]; then echo GITHUB_REF; exit 0; fi\n'
                'if [[ "$1" == factory/pipeline/manifest.py ]]; then echo "manifest.py: not the docs-only list: $*" >&2; exit 1; fi\n'
                'echo "ran $1"\n[[ "$1" != *check_retired_paths.py ]]\n'
            )
            (bin_dir / "python3").chmod(0o755)
            env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "PY": "python3", "SCHEMATIC_CACHE": ""}
            env.pop("HOPS_PY", None)
            env.pop("CI", None)
            if timings is not None:
                env["HART_STEP_TIMINGS_LOG"] = str(timings)
            done = subprocess.run(
                ["bash", str(repo / "factory/ci/docs_checks.sh")], env=env, capture_output=True, text=True, timeout=30
            )
            self.assertEqual(1, done.returncode)
            self.assertEqual(len(docs) + 2, len(re.findall(r"^ran ", done.stdout, re.M)), done.stdout)
            self.assertEqual(len(docs) + 2, len(re.findall(r"^--- ", done.stdout, re.M)), done.stdout)
            self.assertIn("quick docs checks FAILED: retired-paths", done.stdout)
        return docs, repo


# ---- changed_kind.py on example path lists


class Kinds(unittest.TestCase):
    def test_each_path_alone(self) -> None:
        docs = """AGENTS.md .claude/skills/x/SKILL.md .claude/skills/x/notes/a.md .claude/agents/a.md
            docs/pipeline-map/x.md ./wiki/a.md"""
        # other file types under wiki/ or docs/; the checks' data (W5 moved it from tools/ to factory/, and the unit
        # jobs that read it still run); the agent rules; the rest of .claude/; prefix tricks; dot segments
        full = """wiki/img/a.png docs/wiring/bench/x.csv factory/ci/changed_kind.py
            factory/audit/retired_paths.csv factory/ci/unit_folders.csv
            CLAUDE.md cats/AGENTS.md ops/hart-ops/AGENTS.md .claude/skills/AGENTS.md
            .claude/commands/done.md .claude/hooks/a.md .claude/hooks/main_guard.py .claude/a.md
            .claude/skills/x/run.sh .claude/skills/x/page.html .claude/agents/a.json .claude/settings.json
            .claude/skillsx/a.md .claude/skills/../hooks/a.md wikipedia/x.py docsx/a.py
            wiki/../tools/x.md docs/./a.md ../a.md wiki//a.md docs/pipeline-map/../a.md"""
        for want, paths in (("docs", docs), ("full", full)):
            for path in paths.split():
                with self.subTest(path):
                    self.assertEqual(want, kind_of([path]))

    def test_path_lists(self) -> None:
        for want, paths in (
            ("docs", ["wiki/STATUS.md", "docs/INDEX.md", "tools/README.md", "www/notes.md"]),
            ("docs", ["AGENTS.md", "wiki/a.md", ".claude/skills/x/SKILL.md"]),
            ("docs", ["wiki/a.md", ".claude/skills/x/SKILL.md", ".claude/agents/a.md"]),
            ("full", ["docs/x.json", "wiki/a.md"]),
            ("full", ["wiki/STATUS.md", "factory/check.sh"]),
            ("full", []),
            ("full", ["", "\n"]),
            ("full", ['"wiki/caf\\303\\251.md"']),  # quoted by git
        ):
            with self.subTest(paths):
                self.assertEqual(want, kind_of(paths))

    def test_the_line_names_the_first_path_that_is_not_docs(self) -> None:
        for path, paths in (
            ("tools/x.py", ["wiki/a.md", "tools/x.py", "AGENTS.md"]),
            (".claude/commands/done.md", [".claude/commands/done.md"]),
        ):
            with self.subTest(paths):
                self.assertEqual(f"full: {path} is not Markdown docs", changed_kind.verdict(paths).line)

    def test_cli(self):
        script = ROOT / "factory" / "ci" / "changed_kind.py"
        out = subprocess.run([sys.executable, str(script)], input="wiki/a.md\n", capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "docs")


class CheckSh(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Scratch(Path(self.tmp.name), with_check_sh=True)

    def test_a_failed_docs_check_fails_the_run(self) -> None:
        self.s.write("wiki/a.md", "# A, edited\n")
        done = self.s.check_sh(PY="python3", STUB_PIN="", STUB_DOCS_RC="1")
        self.assertEqual(1, done.returncode)
        self.assertEqual("FAILED", done.stdout.splitlines()[-1])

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
