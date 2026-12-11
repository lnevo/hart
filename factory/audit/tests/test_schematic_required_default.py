"""check.sh and build_panels.sh fail a schematic step that cannot load the plugin, as CI does:
SCHEMATIC_REQUIRED defaults to 1 there, and SCHEMATIC_REQUIRED=0 is the opt-out that lets those steps print SKIPPED."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
DEFAULT = 'export SCHEMATIC_REQUIRED="${SCHEMATIC_REQUIRED:-1}"'


def default_line(script: Path) -> int:
    lines = script.read_text(encoding="utf-8").splitlines()
    return next(i for i, line in enumerate(lines) if line.strip() == DEFAULT)


class SchematicRequiredDefault(unittest.TestCase):
    def test_both_scripts_default_to_required_before_any_step_runs(self) -> None:
        # build_panels.sh runs each manifest step from one line of its loop over STEP_LINES: the call "${w[0]}" ...
        for rel, first_step in (("factory/check.sh", "later "), ("jmri/build/schematic/build_panels.sh", '"${w[0]}" ')):
            with self.subTest(script=rel):
                script = ROOT / rel
                lines = script.read_text(encoding="utf-8").splitlines()
                at = default_line(script)
                calls = [i for i, line in enumerate(lines) if line.lstrip().startswith(first_step)]
                self.assertTrue(calls, f"{rel}: no {first_step.strip()} call found; update this test")
                self.assertLess(at, min(calls), f"{rel}: the default must be set before the first step")

    def test_the_default_keeps_a_value_already_set(self) -> None:
        for given, want in ((None, "1"), ("0", "0"), ("1", "1")):
            with self.subTest(given=given):
                env = {"PATH": "/usr/bin:/bin"} | ({"SCHEMATIC_REQUIRED": given} if given is not None else {})
                out = subprocess.run(
                    ["bash", "-c", DEFAULT + '; printf %s "$SCHEMATIC_REQUIRED"'],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertEqual(want, out)

    def test_check_sh_names_the_jobs_that_printed_skipped(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertIn("printed SKIPPED and checked only part of their inputs", text)


if __name__ == "__main__":
    unittest.main()
