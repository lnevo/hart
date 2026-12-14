from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/nx_contract.py"


def load():
    spec = importlib.util.spec_from_file_location("nx_contract", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class FrozenIsnx(unittest.TestCase):
    def test_contract_uses_ctc_numbers_not_mast_user_names(self) -> None:
        contract = load()
        self.assertEqual(contract.nx_system_name("Mast 2L"), "ISNX:100L")
        self.assertEqual(contract.nx_system_name("Mast 2035"), "ISNX:120L")
        self.assertEqual(contract.nx_user_name("Mast 2L"), "NX Mast 2L")
        self.assertNotIn("ISNX:Mast 2L", contract.ISNX_SYSTEM.values())
        self.assertEqual(len(contract.ISNX_SYSTEM), 23)


if __name__ == "__main__":
    unittest.main()
