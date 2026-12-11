"""The retired phase02 faults fail panel-contracts and panels-device-master (wiki/projects/repo-trim.md)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
TABLES = ROOT / "jmri/layouts/hart/output/tables.xml"
CONTRACTS = ROOT / "jmri/layouts/hart/scripts/audit_panel_contracts.py"
DEVICE_MASTER = ROOT / "jmri/build/schematic/check_device_master.py"
PLUGIN = Path(os.environ.get("SCHEMATIC_PLUGIN") or ROOT / "external/model-railroad-skills/plugins/schematic-maps")


def seeded(tmp: str, name: str, old: str, new: str) -> Path:
    text = TABLES.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"{TABLES} holds no {old!r}; pick another seed")
    out = Path(tmp) / name
    out.write_text(text.replace(old, new), encoding="utf-8")
    return out


def run(script: Path, *args: str, tables: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("HART_TABLES", None)
    if tables is not None:
        env["HART_TABLES"] = str(tables)
    return subprocess.run(
        [sys.executable, str(script), *args], capture_output=True, text=True, env=env, cwd=ROOT, timeout=300
    )


class SeededFaults(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def need_plugin(self) -> None:
        if (PLUGIN / "schematic" / "slots.py").is_file():
            return
        if os.environ.get("SCHEMATIC_REQUIRED") == "1":
            self.fail(f"audit_panel_contracts.py needs the schematic-maps plugin at {PLUGIN} (SCHEMATIC_REQUIRED=1)")
        self.skipTest(f"the schematic-maps plugin is not at {PLUGIN}")

    def duplicate(self) -> Path:
        return seeded(self.tmp, "dup.xml", "<userName>Track Scale</userName>", "<userName>OS Switch 13</userName>")

    def test_duplicate_block_name_fails_the_device_master(self) -> None:
        got = run(DEVICE_MASTER, "--check", tables=self.duplicate())
        self.assertNotEqual(0, got.returncode, got.stdout + got.stderr)
        self.assertIn("two blocks have the user name 'OS Switch 13'", got.stdout + got.stderr)

    def test_duplicate_block_name_fails_panel_contracts(self) -> None:
        self.need_plugin()
        got = run(CONTRACTS, "--strict", "--tables", str(self.duplicate()))
        self.assertEqual(1, got.returncode, got.stdout + got.stderr)
        self.assertIn("RESULT: FAIL", got.stdout)
        self.assertIn("OS Switch 13", got.stdout)

    def test_missing_os_block_fails_panel_contracts(self) -> None:
        self.need_plugin()
        tables = seeded(self.tmp, "os.xml", 'blockname="OS Switch 7"', 'blockname=""')
        got = run(CONTRACTS, "--strict", "--tables", str(tables))
        self.assertEqual(1, got.returncode, got.stdout + got.stderr)
        self.assertIn("RESULT: FAIL", got.stdout)
        self.assertIn("into ['OS Switch 7']", got.stdout)

    def test_the_committed_tables_pass_both(self) -> None:
        self.need_plugin()
        for script, args in ((CONTRACTS, ("--strict",)), (DEVICE_MASTER, ("--check",))):
            got = run(script, *args)
            self.assertEqual(0, got.returncode, f"{script.name}: {got.stdout}{got.stderr}")


if __name__ == "__main__":
    unittest.main()
