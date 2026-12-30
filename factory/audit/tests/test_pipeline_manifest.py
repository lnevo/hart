"""factory/pipeline/manifest.py: what each job declares it reads; and factory/ci/docs_checks.sh, run on a stand-in
manifest.py, when the manifest fails, lists nothing or holds a line that will not parse. Other check.sh tests import
step, scratch_check_sh and the stub lines from here."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from repo_template import load_module

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
M = load_module("pipeline_manifest", ROOT / "factory/pipeline/manifest.py")


def step(**fields) -> str:
    """A small step with fields replaced (a value of None drops the field), as TOML."""
    base = {
        "name": '"one"',
        "cmd": '["python3", "tools/a.py"]',
    }
    base.update(fields)
    return "[[step]]\n" + "".join(f"{k} = {v}\n" for k, v in base.items() if v is not None)


class DeclarationsTest(unittest.TestCase):
    """manifest.declarations and covers: what each job declares it reads."""

    TEXT = (
        step(
            name='"a"',
            group='"static"',
            inputs='["data/sub", { path = "data/x.csv" }]',
            outputs='["www/index.html"]',
            quiet_inputs='["lib/*.txt"]',
        )
        + step(name='"b"', group='"static"', cmd='["env", "PYTHONPATH=lib/src", "python3", "-m", "pkg.mod", "x"]')
        + step(name='"p"', group='"static"', cmd='["bash", "tools/b.sh", "--check"]')
        + step(name='"r"', cmd='["python3", "tools/r.py"]', programs='{ ruff = ["**/*.py", "ruff.toml"] }')
    )

    def decls(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "checks.toml"
            p.write_text(text, encoding="utf-8")
            return M.declarations(p)

    def test_one_job_per_step_with_its_patterns(self) -> None:
        d = self.decls(self.TEXT)
        self.assertEqual(list(d), ["a", "b", "p", "r"])
        self.assertEqual({len(steps) for steps in d.values()}, {1})
        (a,), (b,), (p,), (r,) = d.values()
        self.assertEqual((a.name, a.script), ("a", "tools/a.py"))
        self.assertEqual(a.patterns, ("data/sub", "data/x.csv", "www/index.html", "lib/*.txt"))
        self.assertEqual(b.script, "lib/src/pkg/mod.py")
        self.assertEqual(p.script, "tools/b.sh")
        self.assertEqual(r.patterns, ("**/*.py", "ruff.toml"))

    def test_errors_are_manifest_errors(self) -> None:
        for text, why in (
            (step(cmd='"python3 tools/a.py"'), "cmd: not a list of words"),
            (step(cmd='["python3"]'), "cmd: runs nothing"),
            (step(inputs='"data/x.csv"'), "inputs: not a list"),
            (step(outputs='[{ label = "x" }]'), "outputs: None is not a path"),
            (step(quiet_inputs='["/abs"]'), "quiet_inputs: /abs is not a path from the repo root"),
            (step(programs='{ ruff = "x" }'), "programs: not a table"),
            (step(programs='{ ruff = ["../x"] }'), "programs: ../x has an empty"),
            (step(name='"a"') + step(name='"a"'), "two steps named 'a'"),
            (step(name=None), "step 1: no name"),
            (step(name="1"), "not text"),
            ("", "no \\[\\[step\\]\\]"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(M.ManifestError, why):
                self.decls(text)

    def test_two_steps_running_the_same_words_are_two_jobs(self) -> None:
        text = step(name='"a"', group='"static"') + step(name='"b"', group='"static"')
        self.assertEqual(list(self.decls(text)), ["a", "b"])

    def test_this_repo(self) -> None:
        """Every step is a job, except the panels step: one job per panels.toml step in its place (stage 6)."""
        d = M.declarations()
        loaded = M.load()
        steps = {s.name: s for s in loaded}
        panels = {M.PANEL_JOB_PREFIX + s.name: s for s in M.panel_steps()}
        self.assertEqual(list(d), [n for s in loaded for n in (panels if M.runs_panels(s.cmd) else [s.name])])
        self.assertNotIn("static", d)
        self.assertNotIn("panels", d)
        for job, decls in d.items():
            for s in decls:
                with self.subTest(step=s.name):
                    full = steps.get(s.name) or panels[s.name]
                    self.assertEqual(s.script, full.script)
                    self.assertEqual(
                        set(s.patterns),
                        {e.path for e in (*full.inputs, *full.outputs)}
                        | set(getattr(full, "quiet_inputs", ()))
                        | {p for _, g in full.programs for p in g},
                    )


def scratch_check_sh(base: Path):
    """A scratch repo (test_check_docs_only.Scratch) with factory/check.sh and a stand-in factory/pipeline/manifest.py that
    prints $STUB_STATIC, $STUB_OWN or $STUB_DOCS for --group static, --ungrouped and --docs-only, or fails when
    STUB_MANIFEST_FAIL is set; tools/a.py and the panels script print what they were run with."""
    from test_check_docs_only import Scratch  # noqa: PLC0415 - its folder is on sys.path under discover

    s = Scratch(base, with_check_sh=True)
    s.write("factory/pipeline/manifest.py", STUB_MANIFEST)
    s.write(
        "tools/a.py", "import os, sys\nprint('ran', *sys.argv[1:], 'PYTHONPATH=' + os.environ.get('PYTHONPATH', ''))\n"
    )
    s.write("lib/src/pkg/mod.py", "import os\nprint('ran mod PYTHONPATH=' + os.environ.get('PYTHONPATH', ''))\n")
    s.write("tools/p.sh", 'echo "ran shell $*"\n')
    s.commit("stubs")
    git_update = ["git", "-C", str(s.repo), "update-ref", "refs/remotes/origin/main", "HEAD"]
    subprocess.run(git_update, check=True)  # no change on the branch: check.sh takes the full path
    return s


STUB_MANIFEST = """import os, sys
if os.environ.get("STUB_MANIFEST_FAIL"):
    sys.exit("manifest.py: stub manifest error")
var = {"--group": "STUB_STATIC", "--ungrouped": "STUB_OWN", "--docs-only": "STUB_DOCS"}[sys.argv[3]]
print(os.environ.get(var, ""), end="")
"""
STATIC = (
    "\n".join(
        (
            "one python3 tools/a.py --check",
            'two env PYTHONPATH="lib/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m pkg.mod',
            "panels-tables python3 tools/a.py panels-tables",
            "shell bash tools/p.sh --check",
        )
    )
    + "\n"
)
STATIC_ONLY = "^(one|two|panels-tables|shell|gone|odd)$"  # the static jobs these tests queue
OWN = "solo python3 tools/a.py solo\nportal python3 tools/a.py portal\n"


class DocsChecksShTest(unittest.TestCase):
    """A manifest that fails or lists none stops docs_checks.sh before any check (python3 here is a stand-in that logs each script; factory/pipeline/manifest.py is
    answered from $STUB_DOCS)."""

    def run_docs(self, **env: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "factory/ci").mkdir(parents=True)
            (repo / "factory/ci/docs_checks.sh").write_text((ROOT / "factory/ci/docs_checks.sh").read_text())
            (repo / "tools/env").mkdir(parents=True)
            (repo / "tools/env/repo_python.sh").write_text((ROOT / "tools/env/repo_python.sh").read_text())
            (repo / "factory/ci/unit_env.sh").write_text((ROOT / "factory/ci/unit_env.sh").read_text())
            bin_dir = repo / "bin"
            bin_dir.mkdir()
            (bin_dir / "python3").write_text(
                "#!/usr/bin/env bash\n"
                'if [[ "$1" == factory/pipeline/manifest.py ]]; then\n'
                '  [[ -z "${STUB_MANIFEST_FAIL:-}" ]] || { echo "manifest.py: stub error" >&2; exit 1; }\n'
                '  printf %s "$STUB_DOCS"; exit 0\n'
                "fi\n"
                'if [[ "$1" == factory/ci/unit_env.py ]]; then\n'
                '  [[ -z "${STUB_UNIT_ENV_FAIL:-}" ]] || { echo "unit_env.py: stub error" >&2; exit 1; }\n'
                '  [[ "${2:-}" != --defaults ]] || { echo HART_EVENTS_DIR=off; exit 0; }\n'
                '  [[ "${2:-}" != --forced ]] || { echo "${STUB_FORCED-HART_WIN_SSH=unit@x.invalid}"; exit 0; }\n'
                "  echo GITHUB_EVENT_NAME; exit 0\n"
                "fi\n"
                '[[ "$1" != tools/eat.py ]] || cat >/dev/null\n'  # a check that reads its stdin to the end
                '[[ "$1" != tools/fail.py ]] || { echo "FAIL a finding"; exit 1; }\n'
                'echo "ran $*"\n'
            )
            (bin_dir / "python3").chmod(0o755)
            full = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "HOPS_PY": "python3",
                "PY": "python3",
                **env,
            }
            return subprocess.run(
                ["bash", str(repo / "factory/ci/docs_checks.sh")], env=full, capture_output=True, text=True, timeout=30
            )

    def test_a_manifest_that_fails_or_lists_nothing_runs_nothing(self) -> None:
        for env, said in (
            ({"STUB_MANIFEST_FAIL": "1", "STUB_DOCS": ""}, "jobs check --docs-only failed"),
            ({"STUB_DOCS": ""}, "--docs-only listed no check"),
            ({"STUB_DOCS": "\n\n"}, "--docs-only listed no check"),
            ({"STUB_DOCS": "a python3 tools/a.py\n", "STUB_UNIT_ENV_FAIL": "1"}, "unit_env.py listed no variable"),
            ({"STUB_DOCS": "a python3 tools/a.py\n", "STUB_FORCED": "no equals"}, "--forced listed no NAME=value"),
            (
                {"STUB_DOCS": "a python3 tools/a.py\n", "STUB_FORCED": "A B=1"},
                "--forced printed 'A B=1', not NAME=value",
            ),
        ):
            with self.subTest(env=env):
                done = self.run_docs(**env)
                self.assertEqual(2, done.returncode)
                self.assertIn(said, done.stdout)
                self.assertNotIn("ran ", done.stdout)

    def test_a_check_that_reads_stdin_does_not_eat_the_lines_after_it(self) -> None:
        done = self.run_docs(STUB_DOCS="eat python3 tools/eat.py\nnext python3 tools/next.py\n")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("ran tools/eat.py", done.stdout)
        self.assertIn("ran tools/next.py", done.stdout)

    def test_a_line_that_will_not_parse_is_a_failure(self) -> None:
        done = self.run_docs(STUB_DOCS="ok python3 tools/a.py\nbad python3 'unclosed\n")
        self.assertEqual(1, done.returncode)
        self.assertIn("ran tools/a.py", done.stdout)
        self.assertIn("quick docs checks FAILED: bad (its line would not parse)", done.stdout)


class RepoManifests(unittest.TestCase):
    def test_the_repo_manifests_have_one_writer_per_file(self) -> None:
        """The current checks.toml and panels.toml pass."""
        steps, panels = M.load_both()
        self.assertTrue(steps and panels)


if __name__ == "__main__":
    unittest.main()
