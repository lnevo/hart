"""roster_id and road_names load without the photo stack (pytesseract, numpy, cv2, process_car_images)."""

import subprocess
import sys
import unittest
from pathlib import Path

PIPELINE = Path(__file__).resolve().parents[1] / "card_pipeline"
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
        out = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(out[0], "", f"heavy modules loaded: {out[0]}")
        self.assertEqual(out[1], "NW32800")


if __name__ == "__main__":
    unittest.main()
