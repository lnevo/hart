import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
import fix_traininfo_detection as m  # noqa: E402


class FixTraininfoDetectionTest(unittest.TestCase):
    def test_repo_default_is_the_dispatcher_folder_beside_the_scripts(self) -> None:
        here = Path(m.__file__).resolve().parent
        self.assertEqual(m.DEFAULT_DIRS[1], here.parent / "dispatcher" / "traininfo")
        self.assertEqual(m.DEFAULT_DIRS[0], Path("/home/pi/JMRI_UserFiles/dispatcher/traininfo"))

    def test_fix_dir_sets_head_and_tail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "a.xml").write_text('<t traindetection="TRAINDETECTION_WHOLETRAIN"/>', encoding="utf-8")
            (folder / "b.xml").write_text('<t traindetection="TRAINDETECTION_HEADANDTAIL"/>', encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(m.fix_dir(folder), 1)
            self.assertEqual(out.getvalue(), "fixed a.xml\n")
            self.assertEqual(
                (folder / "a.xml").read_text(encoding="utf-8"), '<t traindetection="TRAINDETECTION_HEADANDTAIL"/>'
            )


if __name__ == "__main__":
    unittest.main()
