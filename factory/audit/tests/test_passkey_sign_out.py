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
    def test_the_remote_admin_page_signs_out_and_returns_to_itself(self):
        html = (ROOT / "www/remote/admin/index.html").read_text()
        self.assertIn(
            '<a href="https://www.hartrailroad.com/oauth2/sign_out?rd=%2Fremote%2Fadmin%2F">Sign out</a>', html
        )

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_portal_data_fetch_sent_to_the_sign_in_says_signed_out(self):
        js = (ROOT / "factory/status/site/shared/portal.js").read_text()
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
