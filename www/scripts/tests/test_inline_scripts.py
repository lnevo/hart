import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"
SCRIPT = re.compile(
    r"<script(?![^>]*\bsrc=)(?![^>]*type=\"application/(?:ld\+)?json\")[^>]*>(.*?)</script>", re.S | re.I
)
# One node process parses every inline script and js/ file, as a classic script or a module; prints the error or "".
PARSE = """const goal = (Goal, s) => { try { new Goal(s); return ""; } catch (e) { return String(e); } };
const check = (s) => goal(vm.SourceTextModule, s) && goal(vm.Script, s);
console.log(JSON.stringify(JSON.parse(fs.readFileSync(0)).map(check)));"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class InlineScripts(unittest.TestCase):
    def test_every_page_and_site_script_parses(self) -> None:
        pages = [(page, page.read_text(encoding="utf-8", errors="replace")) for page in sorted(WWW.rglob("*.html"))]
        scripts = [(page, i, body) for page, text in pages for i, body in enumerate(SCRIPT.findall(text), 1)]
        scripts += [(f, 1, f.read_text(encoding="utf-8")) for f in sorted((WWW / "js").glob("*.js"))]
        node = ["node", "--no-warnings", "--experimental-vm-modules", "-e", PARSE]
        out = subprocess.check_output(node, input=json.dumps([s[2] for s in scripts]), text=True, timeout=30)
        errors = zip(scripts, json.loads(out), strict=True)
        self.assertEqual([f"{page.relative_to(WWW)} script {i}: {e}" for (page, i, _), e in errors if e], [])


if __name__ == "__main__":
    unittest.main()
