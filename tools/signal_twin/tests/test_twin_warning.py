from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
import twin_warning  # noqa: E402
from hartlib.layout import devices  # noqa: E402


def run_main(*argv: str, stdin: str = "") -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), mock.patch.object(sys, "stdin", io.StringIO(stdin)):
        code = twin_warning.main(list(argv))
    return code, out.getvalue()


class TwinWarningTest(unittest.TestCase):
    def test_each_trigger_names_its_reason(self) -> None:
        cases = {
            "jmri/layouts/hart/output/tables.xml": "the tables and Layout Editor panel output",
            "jmri/layouts/hart/data/schematic/discovered_sml.xml": "the discovered SML",
            "jmri/layouts/hart/data/schematic/block_overrides.csv": "the block layer data",
            "jmri/layouts/hart/data/schematic/block_numbering.csv": "the block layer data",
            "jmri/layouts/hart/data/schematic/signals.json": "the signal layer data",
            "jmri/layouts/hart/data/schematic/masts.csv": "the signal layer data",
            "jmri/layouts/hart/data/schematic/plan_overrides.json": "the schematic plan data",
            "jmri/layouts/hart/data/schematic/plan_generated.json": "the schematic plan data",
        }
        for path, reason in cases.items():
            self.assertEqual(twin_warning.reasons([path]), [reason], path)

    def test_the_trigger_paths_exist(self) -> None:
        root = twin_warning.ROOT
        for t in twin_warning.TRIGGERS:
            self.assertTrue(
                list(root.glob(t.pattern.rstrip("*") or t.pattern)) or (root / t.pattern).exists(), t.pattern
            )

    def test_other_paths_give_no_note(self) -> None:
        paths = [
            "wiki/home.md",
            "www/index.html",
            "jmri/layouts/hart/data/schematic/README.md",
            "factory/agent/ready.py",
            "jmri/layouts/hart/output/signal_head_plan.csv",
            "jmri/layouts/hart/data/" + devices.FIELD_FILE,
            "jmri/layouts/hart/data/" + devices.MASTER_FILE,
            "jmri/layouts/hart/data/wiring.csv",
            "external/model-railroad-skills",
            "tools/signal_twin/jython/sml_dump.py",
        ]
        self.assertEqual(twin_warning.note(paths), "")
        self.assertEqual(run_main("--stdin", stdin="\n".join(paths)), (0, ""))

    def test_one_line_with_each_reason_once(self) -> None:
        code, out = run_main(
            "--stdin",
            stdin="jmri/layouts/hart/output/tables.xml\n"
            "jmri/layouts/hart/data/schematic/block_overrides.csv\n"
            "jmri/layouts/hart/data/schematic/block_numbering.csv\n",
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            out,
            "signal twin: this change touches the tables and Layout Editor panel output, the block "
            "layer data; run `make twin` (about 10 minutes, on the Mac) before relying on the signals\n",
        )

    def test_github_adds_a_notice_and_a_summary_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                code, out = run_main("--stdin", "--github", stdin="jmri/layouts/hart/data/schematic/signals.json\n")
            line = twin_warning.note(["jmri/layouts/hart/data/schematic/signals.json"])
            self.assertEqual((code, out), (0, f"{line}\n::notice title=Signal twin::{line}\n"))
            self.assertEqual(summary.read_text("utf-8"), f"{line}\n")
        self.assertEqual(run_main("--stdin", "--github", stdin="wiki/home.md\n"), (0, ""))

    def test_git_that_cannot_say_still_passes(self) -> None:
        with mock.patch.object(
            twin_warning, "changed_files", side_effect=twin_warning.ChangedFilesError("no merge base")
        ):
            code, out = run_main()
        self.assertEqual(code, 0)
        self.assertIn("cannot tell what changed (no merge base)", out)


if __name__ == "__main__":
    unittest.main()
