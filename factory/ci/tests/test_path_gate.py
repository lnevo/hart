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

GATED = set(unit_decls.GATED)
LAYOUT_AND_DEPLOY = GATED - {"unit-guards", "unit-portal"}
AUDIT = "factory/audit/tests"


class RealDeclarations(unittest.TestCase):
    d: changed_kind.Declarations
    enforcers: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_declarations()
        cls.enforcers = path_gate.enforcer_tests()

    def gate(self, paths: list[str], event: str = "pull_request") -> path_gate.Gate:
        return path_gate.plan(paths, event, self.d, self.enforcers)

    def test_a_change_only_under_www_skips_the_layout_and_deploy_jobs(self) -> None:
        g = self.gate(["www/index.html", "www/css/site.css"])
        self.assertEqual(GATED - {"unit-portal"}, set(g.skip))
        self.assertEqual({"unit-portal"}, set(g.run))

    def test_a_www_change_runs_unit_portal_and_only_the_floor_of_unit_guards(self) -> None:
        g = self.gate(["www/index.html"])
        self.assertIn("www/index.html", g.run["unit-portal"])
        self.assertIn("unit-guards", g.skip)
        for name in ("test_guards.py", "test_check_sh_tables.py", "test_ready.py", "test_private_hosts.py"):
            self.assertIn(f"{AUDIT}/{name}", g.keep)
        self.assertNotIn(f"{AUDIT}/test_worktree_extras.py", g.keep)
        self.assertNotIn(f"{AUDIT}/test_check_colour_literals.py", g.keep)

    def test_a_file_whose_extra_lines_read_the_change_runs_alone(self) -> None:
        g = self.gate(["www/css/site.css"])
        self.assertIn("unit-guards", g.skip)
        self.assertIn("unit_decls.EXTRA", g.why[f"{AUDIT}/test_check_colour_literals.py"])
        self.assertNotIn(f"{AUDIT}/test_remote_portal.py", g.keep)

    def test_a_factory_audit_change_runs_unit_guards_and_unit_portal(self) -> None:
        g = self.gate(["factory/audit/check_ai_speak.py"])
        self.assertIn("unit-guards", g.run)
        self.assertIn("unit-portal", g.run)
        self.assertFalse([f for f in g.keep if f.startswith(AUDIT)])

    def test_every_guard_and_ci_test_is_in_the_floor(self) -> None:
        g = self.gate(["ops/hart-ops/data/trains.csv"])
        self.assertTrue({"unit-guards", "unit-portal"} <= set(g.skip))
        names = [
            p for p in sorted((ROOT / AUDIT).glob("test*.py")) if p.name.startswith(("test_guards", "test_check_sh"))
        ]
        self.assertTrue(names)
        for p in names:
            self.assertIn(f"{AUDIT}/{p.name}", g.keep)
        for f in ("www/scripts/tests/test_site_views.py", "www/scripts/tests/test_prepare_pages_photos.py"):
            self.assertIn(f, g.keep)

    def test_each_floor_row_names_a_test_file(self) -> None:
        for pat in unit_decls.GATE_FLOOR:
            with self.subTest(pat=pat):
                self.assertTrue(list(ROOT.glob(pat)), f"GATE_FLOOR row {pat} names no file")
                self.assertTrue(path_gate.kind_of(pat) in GATED, pat)

    def test_a_change_in_tools_hosts_runs_unit_hosts(self) -> None:
        g = self.gate(["tools/hosts/deploy/gate.sh"])
        self.assertIn("unit-hosts", g.run)
        self.assertIn("tools/hosts/deploy/gate.sh", g.run["unit-hosts"])

    def test_a_layout_change_runs_the_layout_jobs(self) -> None:
        g = self.gate(["jmri/layouts/hart/output/tables.xml"])
        for kind in ("unit-jmri", "unit-jmri-scripts", "unit-schematic", "unit-cats", "unit-anyrail", "unit-wiring"):
            self.assertIn(kind, g.run)

    def test_the_runner_files_run_every_gated_job(self) -> None:
        for path in ("factory/check.sh", "factory/ci/shards.py", ".github/workflows/check.yml", "requirements.txt"):
            with self.subTest(path=path):
                self.assertEqual(GATED, set(self.gate([path]).run))

    def test_an_unknown_path_runs_all(self) -> None:
        g = self.gate(["www/index.html", "nowhere-declared/x.dat"])
        self.assertEqual(GATED, set(g.run))
        self.assertIn("nowhere-declared/x.dat", g.run["unit-guards"])
        self.assertEqual(GATED, set(self.gate(['"quoted\\303"']).run))
        self.assertEqual(GATED, set(self.gate([]).run))

    def test_a_push_and_every_other_event_run_all(self) -> None:
        for event in ("push", "schedule", "workflow_dispatch", ""):
            with self.subTest(event=event):
                g = self.gate(["www/index.html"], event)
                self.assertEqual(GATED, set(g.run))
                self.assertEqual([], g.keep)

    def test_every_ruling_enforcer_test_of_a_skipped_kind_is_kept(self) -> None:
        self.assertTrue(self.enforcers, "wiki/rulings.toml names test files as enforcers")
        g = self.gate(["ops/hart-ops/data/trains.csv"])
        self.assertTrue({"unit-guards", "unit-portal"} <= set(g.skip))
        gated = [f for f in self.enforcers if path_gate.kind_of(f) in g.skip]
        self.assertTrue([f for f in gated if f.startswith(AUDIT)], "unit-guards holds enforcer tests")
        self.assertLessEqual(set(gated), set(g.keep))
        for f in gated:
            self.assertIn("rulings.toml", g.why[f])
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
        step = text[text.index("- name: Path gate") : text.index("# Each shard's label")]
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
        keep = f"{jmri}/test_gen_ctc_track_plan.py"
        queued, skipped = self.queue(
            "unit-jmri", keep, f"unit_folder unit-jmri {jmri}\nunit_folder unit-cats cats/scripts/tests"
        )
        self.assertEqual(["unit-jmri test_gen_ctc_track_plan", "unit-cats"], queued)
        files = sorted(p.stem for p in (ROOT / jmri).glob("test*.py"))
        self.assertEqual([f"unit-jmri {s}" for s in files if s != "test_gen_ctc_track_plan"], sorted(skipped))

    def test_per_file_jobs_skip_unless_kept(self) -> None:
        calls = (
            "gate_out unit-hosts tools/hosts/tests/test_deploy_gates.py || echo QUEUED deploy_gates\n"
            "gate_out unit-hosts tools/hosts/tests/test_live_paths.py || echo QUEUED live_paths\n"
            "gate_out unit-guards factory/audit/tests/test_guards.py || echo QUEUED guards"
        )
        queued, skipped = self.queue("unit-hosts", "tools/hosts/tests/test_deploy_gates.py", calls)
        self.assertEqual(["deploy_gates", "guards"], queued)
        self.assertEqual(["unit-hosts test_live_paths"], skipped)

    def test_the_layout_editor_job_skips_with_unit_guards_unless_a_file_of_it_is_kept(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        lines = text.splitlines()
        i = next(i for i, x in enumerate(lines) if x.startswith("gated unit-guards && ") and "layout-editor" in x)
        line = lines[i] + "\n" + lines[i + 1]
        calls = 'LE_TESTS="test_build_layout_le test_le_cutover test_le_mast_parity"\n' + line
        self.assertEqual(([], ["unit-guards layout-editor"]), self.queue("unit-guards", "", calls))
        kept = self.queue("unit-guards", f"{AUDIT}/test_le_cutover.py", calls)
        self.assertEqual(
            (["unit-guards layout-editor (test_build_layout_le test_le_cutover test_le_mast_parity)"], []), kept
        )
        self.assertEqual(1, len(self.queue("", "", calls)[0]))

    def test_unit_portal_is_one_folder_job_the_gate_can_split(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertIn("unit_folder unit-portal www/scripts/tests", text)
        keep = "www/scripts/tests/test_site_views.py"
        queued, skipped = self.queue("unit-portal", keep, "unit_folder unit-portal www/scripts/tests")
        self.assertEqual(["unit-portal test_site_views"], queued)
        self.assertIn("unit-portal test_404_page", skipped)

    def test_no_gate_queues_every_folder_whole(self) -> None:
        queued, skipped = self.queue("", "", "unit_folder unit-jmri jmri/layouts/hart/scripts/tests")
        self.assertEqual((["unit-jmri"], []), (queued, skipped))


if __name__ == "__main__":
    unittest.main()
