import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class PasskeySignOutTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_portal_data_fetch_sent_to_the_sign_in_says_signed_out(self):
        files = ("www/admin/portal-helpers.js", "factory/status/site/shared/portal.js")
        js = "".join((ROOT / f).read_text() for f in files)
        script = (
            "global.window={};global.document={currentScript:{src:'https://h.invalid/status/shared/portal.js'}};"
            "global.fetch=async()=>({type:'opaqueredirect',ok:false,status:0});"
            + js
            + ";window.Portal.data('work').then(()=>console.log('no error'),e=>console.log(e.message))"
        )
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
        self.assertIn("Signed out", out)


if __name__ == "__main__":
    unittest.main()
