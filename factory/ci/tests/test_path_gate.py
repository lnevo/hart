from __future__ import annotations

import contextlib
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT
root.use("factory/ci")
import changed_kind
import path_gate
import unit_decls

LAYOUT_AND_DEPLOY = set(unit_decls.GATED)


class RealDeclarations(unittest.TestCase):
    d: changed_kind.Units
    enforcers: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_units()
        cls.enforcers = path_gate.enforcer_tests()

    def gate(self, paths: list[str], event: str = "pull_request") -> path_gate.Gate:
        return path_gate.plan(paths, event, self.d, self.enforcers)

    def test_a_change_only_under_www_skips_the_layout_and_deploy_jobs(self) -> None:
        g = self.gate(["www/index.html", "www/css/site.css"])
        self.assertEqual(LAYOUT_AND_DEPLOY, set(g.skip))
        self.assertEqual({}, g.run)

    def test_a_change_in_tools_hosts_runs_unit_hosts(self) -> None:
        g = self.gate(["tools/hosts/deploy/gate.sh"])
        self.assertIn("unit-hosts", g.run)
        self.assertIn("tools/hosts/deploy/gate.sh", g.run["unit-hosts"])

    def test_a_layout_change_runs_the_layout_jobs(self) -> None:
        g = self.gate(["jmri/layouts/hart/output/tables.xml"])
        for kind in ("unit-jmri", "unit-jmri-scripts", "unit-schematic", "unit-cats", "unit-anyrail", "unit-wiring"):
            self.assertIn(kind, g.run)

    def test_unit_hosts_reads_factory_agent_mk_and_bin_and_no_other_factory_code(self) -> None:
        for path in (
            "factory/agent/capacity.py",
            "factory/mk/hosts.mk",
            "factory/bin/hart-python",
            "factory/pipeline/step_timings.sh",
        ):
            with self.subTest(path=path):
                self.assertIn("unit-hosts", self.gate([path]).run)
        dropped = ("factory/repo/check_data.py", "factory/audit/check_ruff.py", "factory/status/build.py")
        for path in (*dropped, "factory/pipeline/manifest.py", "factory/data/entities.csv"):
            with self.subTest(path=path):
                self.assertIn("unit-hosts", self.gate([path]).skip)

    def test_unit_hosts_runs_for_the_repo_helper_and_the_card_code_its_tests_copy(self) -> None:
        for path in (
            "factory/audit/tests/repo_template.py",
            "ops/hart-ops/card_pipeline/locos.py",
            "ops/hart-ops/card_pipeline/card_errors.py",
            "ops/hart-ops/data/locos.csv",
        ):
            with self.subTest(path=path):
                self.assertIn("unit-hosts", self.gate([path]).run)

    def test_unit_hosts_keeps_every_code_pattern_but_factory(self) -> None:
        hosts = unit_decls.BY_KIND["unit-hosts"]
        dropped = [p for p in unit_decls.CODE if p not in hosts and not p.startswith("factory/")]
        self.assertEqual([], dropped, "a unit_decls.CODE pattern is missing from unit-hosts in unit_reads.csv")

    def test_ruff_toml_is_declared_and_skips_the_gated_jobs(self) -> None:
        g = self.gate(["ruff.toml"])
        self.assertEqual(LAYOUT_AND_DEPLOY, set(g.skip))

    def test_the_runner_files_run_every_gated_job(self) -> None:
        for path in (
            "factory/check.sh",
            "factory/ci/shards.py",
            ".github/workflows/check.yml",
            "requirements.txt",
            ".gitignore",
        ):
            with self.subTest(path=path):
                self.assertEqual(LAYOUT_AND_DEPLOY, set(self.gate([path]).run))

    def test_an_unknown_path_runs_all(self) -> None:
        g = self.gate(["www/index.html", "nowhere-declared/x.dat"])
        self.assertEqual(LAYOUT_AND_DEPLOY, set(g.run))
        self.assertIn("nowhere-declared/x.dat", g.run["unit-hosts"])
        self.assertEqual(LAYOUT_AND_DEPLOY, set(self.gate(['"quoted\\303"']).run))
        self.assertEqual(LAYOUT_AND_DEPLOY, set(self.gate([]).run))

    def test_a_push_and_every_other_event_run_all(self) -> None:
        for event in ("push", "schedule", "workflow_dispatch", ""):
            with self.subTest(event=event):
                g = self.gate(["www/index.html"], event)
                self.assertEqual(LAYOUT_AND_DEPLOY, set(g.run))
                self.assertEqual([], g.keep)

    def test_every_ruling_enforcer_test_of_a_skipped_kind_is_kept(self) -> None:
        self.assertTrue(self.enforcers, "wiki/rulings.toml names test files as enforcers")
        g = self.gate(["www/index.html"])
        gated = [f for f in self.enforcers if path_gate.kind_of(f) in LAYOUT_AND_DEPLOY]
        self.assertTrue(gated, "some enforcer tests are in the gated folders")
        self.assertEqual(sorted(gated), sorted(g.keep))
        for f in g.keep:
            self.assertTrue((ROOT / f).is_file(), f)

    def test_the_log_and_summary_name_each_skipped_job_and_why(self) -> None:
        g = self.gate(["www/index.html"])
        lines, table = "\n".join(g.lines()), path_gate.summary(g)
        for kind in g.skip:
            self.assertIn(f"skip {kind}: none of the 1 changed paths", lines)
            self.assertIn(f"| {kind} | skipped |", table)
        for f in g.keep:
            self.assertIn(f"`{f}` runs", table)


class Cli(unittest.TestCase):
    def test_outputs_are_written_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out, summ = Path(tmp, "out"), Path(tmp, "summary")
            with mock.patch("sys.stdin", io.StringIO("www/index.html\0")), contextlib.redirect_stdout(io.StringIO()):
                rc = path_gate.main(
                    ["-z", "--event", "pull_request", "--github-output", str(out), "--summary", str(summ)]
                )
            self.assertEqual(0, rc)
            text = out.read_text(encoding="utf-8")
            self.assertRegex(text, r"(?m)^skip=unit-hosts unit-jmri ")
            self.assertRegex(text, r"(?m)^keep=\S")
            self.assertIn("### Path gate", summ.read_text(encoding="utf-8"))

    def test_an_error_writes_nothing_so_every_job_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            with (
                mock.patch.object(path_gate, "enforcer_tests", side_effect=OSError("no rulings")),
                mock.patch("sys.stdin", io.StringIO("www/index.html")),
                self.assertRaises(OSError),
            ):
                path_gate.main(["--event", "pull_request", "--github-output", str(out)])
            self.assertFalse(out.exists())

    def test_the_workflow_copies_the_outputs_only_after_the_gate_passed(self) -> None:
        text = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
        step = text[
            text.index("- name: Path gate") : text.index("# A pull request's unit tests run in a shuffled order")
        ]
        self.assertIn("continue-on-error: true", step)
        self.assertIn("set -euo pipefail", step)
        self.assertLess(step.index("path_gate.py"), step.index('cat "$RUNNER_TEMP/gate.out" >> "$GITHUB_OUTPUT"'))
        self.assertNotIn('--github-output "$GITHUB_OUTPUT"', step)


def gate_block() -> str:
    text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
    m = re.search(r"^GATE_SKIP=.*?^unit_folder\(\) \{.*?^\}$", text, re.S | re.M)
    assert m, "check.sh defines GATE_SKIP ... unit_folder()"
    return m.group(0)


class CheckShQueue(unittest.TestCase):
    def queue(self, skip: str, keep: str, calls: str) -> tuple[list[str], list[str]]:
        script = (
            'unit() { echo "QUEUED $1"; }\nPY=python3\n'
            + gate_block()
            + "\n"
            + calls
            + '\nprintf "SKIPPED %s\\n" ${gate_skipped[@]+"${gate_skipped[@]}"}\n'
        )
        env = {"PATH": "/usr/bin:/bin", "CHECK_GATE_SKIP": skip, "CHECK_GATE_KEEP": keep}
        out = subprocess.run(["bash", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        lines = out.stdout.splitlines()
        return [x[7:] for x in lines if x.startswith("QUEUED ")], [
            x[8:] for x in lines if x.startswith("SKIPPED ") and x[8:]
        ]

    def test_a_gated_folder_queues_only_its_enforcer_files(self) -> None:
        jmri = "jmri/layouts/hart/scripts/tests"
        keep = f"{jmri}/test_split_modules.py"
        queued, skipped = self.queue(
            "unit-jmri", keep, f"unit_folder unit-jmri {jmri}\nunit_folder unit-cats cats/scripts/tests"
        )
        self.assertEqual(["unit-jmri test_split_modules", "unit-cats"], queued)
        files = sorted(p.stem for p in (ROOT / jmri).glob("test*.py"))
        self.assertEqual([f"unit-jmri {s}" for s in files if s != "test_split_modules"], sorted(skipped))

    def test_per_file_jobs_skip_unless_kept(self) -> None:
        calls = (
            "gate_out unit-hosts tools/hosts/tests/test_deploy_gates.py || echo QUEUED deploy_gates\n"
            "gate_out unit-hosts tools/hosts/tests/test_live_paths.py || echo QUEUED live_paths\n"
            "gate_out unit-guards factory/audit/tests/test_guards.py || echo QUEUED guards"
        )
        queued, skipped = self.queue("unit-hosts", "tools/hosts/tests/test_deploy_gates.py", calls)
        self.assertEqual(["deploy_gates", "guards"], queued)
        self.assertEqual(["unit-hosts test_live_paths"], skipped)

    def test_no_gate_queues_every_folder_whole(self) -> None:
        queued, skipped = self.queue("", "", "unit_folder unit-jmri jmri/layouts/hart/scripts/tests")
        self.assertEqual((["unit-jmri"], []), (queued, skipped))


if __name__ == "__main__":
    unittest.main()
