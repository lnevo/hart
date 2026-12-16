"""The panels manifest's step declarations (factory/pipeline/panels.toml), audit_reads.py, and the committed SML
discovery stamp (check_sml_current.py)."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")

from hartlib.layout import devices  # noqa: E402

REPO = hartlib.root.REPO_ROOT
DATA = "jmri/layouts/hart/data"
if "pipeline_manifest" not in sys.modules:  # the name changed_kind.py loads it by; its dataclasses look it up there
    _spec = importlib.util.spec_from_file_location("pipeline_manifest", REPO / "factory/pipeline/manifest.py")
    assert _spec and _spec.loader
    sys.modules["pipeline_manifest"] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules["pipeline_manifest"])
MANIFEST = sys.modules["pipeline_manifest"]
# (mode, name, cmd) of each step build_panels.sh runs, from the panels manifest
LINES = [(s.mode, s.name, list(s.cmd)) for s in MANIFEST.panel_steps()]
# name -> output patterns of each writing step
STEPS = {s.name: tuple(o.path for o in s.outputs) for s in MANIFEST.panel_steps() if s.mode == "step"}
# why: coverage.py's subprocess measurement (random_order.py --coverage) lists the whole repo at a child's exit
COVERAGE_ENV = ("COVERAGE_PROCESS_CONFIG", "COVERAGE_PROCESS_START")


def child_env(env: Mapping[str, str], drop: Callable[[str], bool] = lambda k: False) -> dict[str, str]:
    return {k: v for k, v in env.items() if k not in COVERAGE_ENV and not drop(k)}


class DeclarationTest(unittest.TestCase):
    def test_every_step_is_declared_and_only_steps(self) -> None:
        self.assertEqual([n for k, n, _ in LINES if k == "step"], list(STEPS))

    def test_the_steps_run_in_the_order_the_pipeline_needs(self) -> None:
        order = [n for _, n, _ in LINES]
        for before, after in [
            ("masts", "signals"),
            ("signals", "head-plan"),
            ("head-plan", "cats"),
            ("schematic", "sml-current"),
            ("sml-current", "tables"),
            ("tables", "cats"),
        ]:
            self.assertLess(order.index(before), order.index(after), f"{before} before {after}")

    def test_every_output_pattern_names_a_file(self) -> None:
        for name, outputs in STEPS.items():
            for pat in outputs:
                with self.subTest(step=name, output=pat):
                    self.assertTrue(sorted(REPO.glob(pat)), f"{pat} matches nothing")

    def test_the_device_master_is_two_files(self) -> None:
        """The device-map and panel-items steps write devices_generated.csv (hartlib.layout.devices.WRITERS: build_masts.py
        only reads it since naming-layers step 12); no step writes the owner's field file, so a hand edit there is an
        input."""
        generated, field = f"{DATA}/{devices.GENERATED_FILE}", f"{DATA}/{devices.FIELD_FILE}"
        self.assertEqual([n for n, s in STEPS.items() if generated in s], ["device-map", "panel-items"])
        self.assertFalse([n for n, s in STEPS.items() if field in s])


class AuditTest(unittest.TestCase):
    """jmri/build/schematic/audit_reads.py lists a script's reads before its exit handlers run."""

    def test_the_list_is_out_before_the_exit_handlers_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "step.py"
            script.write_text(
                "import atexit, os\n"
                f"open({str(REPO / 'jmri/build/schematic/audit_reads.py')!r}).read()\n"
                "atexit.register(os._exit, 0)\n"
            )
            r = subprocess.run(
                [sys.executable, str(REPO / "jmri/build/schematic/audit_reads.py"), str(script)],
                cwd=REPO,
                capture_output=True,
                text=True,
                env=child_env(os.environ),
            )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("R jmri/build/schematic/audit_reads.py", r.stdout.splitlines())


class SmlCurrentTest(unittest.TestCase):
    def setUp(self) -> None:
        import check_sml_current as cs

        self.cs = cs
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.stamp = self.tmp / "discovered_sml.stamp"

    def test_match(self) -> None:
        self.stamp.write_text("abc123\n")
        self.assertIsNone(self.cs.verdict(self.stamp, "abc123"))

    def test_mismatch_says_what_to_run(self) -> None:
        self.stamp.write_text("abc123\n")
        msg = self.cs.verdict(self.stamp, "def456")
        self.assertEqual(
            msg,
            "SML discovery is stale: make panels on the Mac discovers itself; elsewhere run "
            "jmri/layouts/hart/scripts/run_sml_discover.sh on the Mac (PanelPro), then make panels",
        )

    def test_missing_stamp_is_stale(self) -> None:
        self.assertIn("SML discovery is stale", self.cs.verdict(self.stamp, "abc"))

    def base(self) -> bytes:
        import build_layout_le as ble

        try:
            ble.plugin()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"schematic-maps plugin: {exc}")
        import build_tables as bt
        import publish_draft as pd

        with pd.cache_on():
            return bt.generate(with_logic=False)[0]

    def test_a_comment_or_a_sensor_name_change_keeps_the_digest(self) -> None:
        import build_tables as bt

        data = self.base()
        text = data.decode("utf-8")
        self.assertIn("<comment>Node: 1 Block: 1</comment>", text)
        same = text.replace("<comment>Node: 1 Block: 1</comment>", "<comment>edited note</comment>")
        self.assertEqual(bt.discovery_digest(data), bt.discovery_digest(same.encode("utf-8")))
        renamed = text.replace("<userName>BS K-1</userName>", "<userName>BS K-1x</userName>", 1)
        self.assertNotEqual(renamed, text)
        self.assertEqual(bt.discovery_digest(data), bt.discovery_digest(renamed.encode("utf-8")))

    def test_a_mast_or_a_track_change_trips_the_digest(self) -> None:
        import build_tables as bt

        text = self.base().decode("utf-8")
        mast = text.replace("<userName>Mast 4RA</userName>", "<userName>Mast 4RAx</userName>", 1)
        self.assertNotEqual(mast, text)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(mast.encode()))
        track = re.sub(r"(<tracksegment [^>]*?)ident=\"([^\"]+)\"", r'\1ident="\2x"', text, count=1)
        self.assertNotEqual(track, text)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(track.encode()))
        turnout = text.replace("<turnout ", '<turnout feedbackkind="1" ', 1)
        self.assertNotEqual(bt.discovery_digest(text.encode()), bt.discovery_digest(turnout.encode()))

    def test_the_committed_stamp_matches_the_sources(self) -> None:
        try:
            import build_layout_le as ble

            ble.plugin()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"schematic-maps plugin: {exc}")
        self.assertIsNone(self.cs.verdict(self.cs.STAMP, self.cs.base_digest()))


if __name__ == "__main__":
    unittest.main()
