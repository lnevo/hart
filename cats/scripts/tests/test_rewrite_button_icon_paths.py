from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "cats/scripts/rewrite_button_icon_paths.py"


def _load():
    spec = importlib.util.spec_from_file_location("rewrite_button_icon_paths", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


SAMPLE = """
<BUTTON PRIMARY="/Users/lnevo/hart/cats/resources/buttons/lamp_left_idle.png" ALTERNATE="/Users/lnevo/hart/cats/resources/buttons/lamp_left_active.png"/>
<BUTTON PRIMARY="C:/Users/owner/hart/cats/resources/buttons/lamp_right_idle.png" ALTERNATE="C:/Users/owner/hart/cats/resources/buttons/lamp_right_active.png"/>
"""


class RewriteButtonIconPaths(unittest.TestCase):
    def test_pi_user_files_not_hart_clone_or_preference_prefix(self) -> None:
        mod = _load()
        out = mod.rewrite(SAMPLE, "/home/pi/JMRI_UserFiles")
        self.assertIn(
            'PRIMARY="/home/pi/JMRI_UserFiles/resources/buttons/lamp_left_idle.png"',
            out,
        )
        self.assertIn(
            'ALTERNATE="/home/pi/JMRI_UserFiles/resources/buttons/lamp_right_active.png"',
            out,
        )
        self.assertNotIn("preference:", out)
        self.assertNotIn("/home/pi/hart/", out)
        self.assertNotIn("/Users/lnevo/hart/", out)

    def test_windows_user_files(self) -> None:
        mod = _load()
        out = mod.rewrite(SAMPLE, "C:/Users/owner/JMRI_UserFiles")
        self.assertIn(
            'PRIMARY="C:/Users/owner/JMRI_UserFiles/resources/buttons/lamp_left_idle.png"',
            out,
        )
        self.assertNotIn("preference:", out)
        self.assertNotIn("/hart/cats/resources/buttons", out)

    def test_the_helix_image_of_the_committed_desks(self) -> None:
        mod = _load()
        image = "jmri/resources/misc/cats_helix.png"
        self.assertTrue((root.REPO_ROOT / image).is_file())
        for desk in ("HART_CTC.xml", "HART_ABS.xml"):
            text = (root.REPO_ROOT / "cats/panels" / desk).read_text(encoding="utf-8")
            count = text.count(f"<IMAGE>{image}</IMAGE>")
            self.assertEqual(count, 4)  # two ends on the lower level, two on Main
            for user_files in ("/home/pi/JMRI_UserFiles", "C:/Users/owner/JMRI_UserFiles"):
                out = mod.rewrite(text, user_files)
                self.assertEqual(out.count(f"<IMAGE>{user_files}/resources/misc/cats_helix.png</IMAGE>"), count)


if __name__ == "__main__":
    unittest.main()
