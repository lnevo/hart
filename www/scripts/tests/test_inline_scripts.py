import re
import shutil
import subprocess
import sys
import tempfile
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


@unittest.skipUnless(shutil.which("node"), "node not installed")
class InlineScripts(unittest.TestCase):
    def test_every_inline_script_parses(self) -> None:
        bad = []
        with tempfile.TemporaryDirectory() as tmp:
            for page in sorted(WWW.rglob("*.html")):
                for i, body in enumerate(SCRIPT.findall(page.read_text(encoding="utf-8", errors="replace"))):
                    js = Path(tmp) / f"s{i}.js"
                    js.write_text(body, encoding="utf-8")
                    r = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True, timeout=30)
                    if r.returncode:
                        bad.append(
                            f"{page.relative_to(WWW)} script {i + 1}: {next(x for x in r.stderr.splitlines() if 'Error' in x)}"
                        )
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
