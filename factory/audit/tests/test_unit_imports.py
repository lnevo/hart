from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import changed_kind  # noqa: E402

FOLDERS = {
    "factory/audit/tests": "unit-guards",
    "tools/hosts/tests": "unit-hosts",
    "jmri/build/schematic/tests": "unit-schematic",
    "jmri/layouts/hart/scripts/tests": "unit-jmri",
    "jmri/scripts/tests": "unit-jmri-scripts",
    "cats/scripts/tests": "unit-cats",
    "docs/wiring/scripts/tests": "unit-wiring",
    "tools/mqtt-mimic/tests": "unit-mimic",
    "tools/signal_twin/tests": "unit-mimic signal_twin",
    "tools/hartlib/tests": "unit-hartlib",
    "jmri/build/anyrail/tests": "unit-anyrail",
    "www/scripts/tests": "unit-portal",
    "ops/hart-ops/tests": "unit-hart-ops",
}
PER_FILE = ("factory/audit/tests", "tools/hosts/tests", "jmri/build/schematic/tests", "jmri/layouts/hart/scripts/tests")


def jobs(root: Path = ROOT) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for folder, kind in FOLDERS.items():
        files = sorted(p.relative_to(root).as_posix() for p in (root / folder).rglob("test*.py"))
        if folder in PER_FILE:
            for f in files:
                out[f"{kind} {Path(f).stem}"] = [f]
        else:
            out[kind] = files
    return out


class UnitImportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_declarations()
        cls.unit_decls = sys.modules["unit_decls"]

    def undeclared(self, root: Path) -> list[str]:
        missing = []
        for name, files in jobs(root).items():
            pats = self.unit_decls.declared(name)
            if pats is None:
                missing.append(f"{name}: no kind in unit_decls.BY_KIND")
                continue
            for f in files:
                missing += [
                    f"{name}: {f} imports {mod}"
                    for mod in sorted(changed_kind.import_closure(f, root))
                    if not any(self.d.covers(p, mod) for p in pats)
                ]
        return missing

    def test_check_sh_runs_no_test_folder_this_does_not_know(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        run = set(re.findall(r"discover -b -q -s (\S+)", text)) - {'"$d"', '"$JMRI_TESTS"'}
        run |= set(PER_FILE)
        self.assertEqual(set(FOLDERS), run)

    def test_every_imported_module_is_declared(self) -> None:
        self.assertEqual([], self.undeclared(ROOT), "declare each in factory/ci/unit_decls.py (BY_KIND or EXTRA)")

    def test_an_undeclared_import_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools/mqtt-mimic/tests").mkdir(parents=True)
            (root / "www/scripts").mkdir(parents=True)
            (root / "www/scripts/thing.py").write_text("", encoding="utf-8")
            (root / "tools/mqtt-mimic/tests/test_x.py").write_text("import www.scripts.thing\n", encoding="utf-8")
            self.assertEqual(
                ["unit-mimic: tools/mqtt-mimic/tests/test_x.py imports www/scripts/thing.py"], self.undeclared(root)
            )


if __name__ == "__main__":
    unittest.main()
