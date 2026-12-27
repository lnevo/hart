"""The panels checks as check.sh jobs of their own (ADR-037 stage 6): checks.toml's panels step stands for one job per
step of factory/pipeline/panels.toml, panels-<step>, which runs that step's check and declares its step's inputs,
outputs and programs."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from repo_template import load_module

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/ci")

import changed_kind  # noqa: E402

M = load_module("pipeline_manifest", changed_kind.ROOT / "factory/pipeline/manifest.py")
REAL_PANELS = M.PANELS.read_text(encoding="utf-8")
ANCHOR = (
    '[[step]]\nname = "panels"\ngroup = "static"\ncmd = ["bash", "jmri/build/schematic/build_panels.sh", "--check"]\n'
)
OTHER = '[[step]]\nname = "a"\ngroup = "static"\ncmd = ["python3", "tools/a.py"]\n'


class ManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.checks, self.panels = self.tmp / "checks.toml", self.tmp / "panels.toml"
        self.checks.write_text(OTHER + ANCHOR)
        self.panels.write_text(REAL_PANELS)

    def jobs(self) -> dict:
        return M.declarations(self.checks)

    def test_the_jobs_are_the_panels_steps_with_their_check_args(self) -> None:
        steps = M.panel_steps()
        self.assertEqual(
            M.panel_check_lines(steps), [" ".join(("panels-" + s.name, *s.cmd, *s.check_args)) for s in steps]
        )
        self.assertEqual(list(self.jobs()), ["a", *("panels-" + s.name for s in steps)])
        with self.assertRaisesRegex(M.ManifestError, "no panels step"):
            M.panel_check_lines(())

    def test_each_panels_job_declares_its_steps_reads_outputs_and_programs(self) -> None:
        jobs = self.jobs()
        for s in M.panel_steps():
            with self.subTest(step=s.name):
                (d,) = jobs["panels-" + s.name]
                self.assertEqual(d.script, s.script)
                self.assertEqual(
                    set(d.patterns), {e.path for e in (*s.inputs, *s.outputs)} | {g for _, gs in s.programs for g in gs}
                )
        self.assertIn("jmri/layouts/hart/data/switches.csv", jobs["panels-hands"][0].patterns)
        self.assertEqual(jobs["panels-tables"][0].script, "jmri/build/schematic/build_tables.py")

    def test_a_job_name_that_is_also_a_check_is_refused(self) -> None:
        self.checks.write_text(OTHER.replace('name = "a"', 'name = "panels-hands"') + ANCHOR)
        with self.assertRaisesRegex(M.ManifestError, "its check.sh job 'panels-hands' is also a step"):
            M.declarations(self.checks)

    def test_a_panels_manifest_that_does_not_load_stops_the_declarations(self) -> None:
        self.panels.write_text("[[step]\n")
        with self.assertRaises(M.ManifestError):
            self.jobs()


if __name__ == "__main__":
    unittest.main()
