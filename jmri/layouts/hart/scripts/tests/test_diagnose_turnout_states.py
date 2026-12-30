from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/diagnose_turnout_states.py"


class DiagnoseTurnoutStatesReadOnlyTest(unittest.TestCase):
    def test_write_mode_is_gone(self) -> None:
        result = subprocess.run([sys.executable, str(SCRIPT), "--write"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    def test_never_publishes_mqtt(self) -> None:
        self.assertNotIn("mosquitto_pub", SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
