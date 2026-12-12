import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import find_root  # noqa: E402

PIPELINE = find_root(__file__) / "ops/hart-ops/card_pipeline"
HEAVY = ("process_car_images", "pytesseract", "numpy", "cv2")

PROBE = f"""
import sys
sys.path.insert(0, {str(PIPELINE)!r})
import roster_id
import road_names
heavy = [m for m in {HEAVY!r} if m in sys.modules]
print(",".join(heavy))
print(road_names.norm_text("n&w 32-800"))
"""


class RosterIdLightTest(unittest.TestCase):
    def test_import_loads_no_photo_stack(self):
        out = subprocess.run(
            [sys.executable, "-c", PROBE], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        self.assertEqual(out[0], "", f"heavy modules loaded: {out[0]}")
        self.assertEqual(out[1], "NW32800")


if __name__ == "__main__":
    unittest.main()
