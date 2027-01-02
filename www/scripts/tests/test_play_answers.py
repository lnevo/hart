"""Extra East: HART Railroad answer key: play/answers.html's data is current with runs.js, road.js, passenger.js, pcy.js and pir.js, and every run has questions.
Runs build_play_answers.js with node; skipped when node is missing."""

import json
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
SCRIPT = WWW / "scripts" / "build_play_answers.js"
RUNS = WWW / "play" / "runs.js"
INDEX = WWW / "astro" / "src" / "pages" / "play" / "index.astro"


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PlayAnswers(unittest.TestCase):
    def test_answers_page_is_current(self):
        r = subprocess.run(["node", str(SCRIPT), "--check"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_runs_extracted_from_their_scripts(self):
        code = (
            f"const m=require({json.dumps(str(SCRIPT))});"
            f"const s=m.extract(require('fs').readFileSync({json.dumps(str(RUNS))},'utf8'));"
            "const twins=q=>!q.right||!q.wrong.length||q.wrong.some(w=>w[0]===q.right);"
            "console.log(JSON.stringify({text:m.stripTags('a<scr<script>ipt>b<i>c</i>'),runs:s.map(x=>({id:x.id,"
            "group:x.group,n:x.qs.length,bad:x.qs.filter(twins).length,covers:[...(x.def.covers||[])].sort(),"
            "asked:[...new Set(x.qs.map(q=>q.sec))].sort()}))}))"
        )
        out = json.loads(
            subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60, check=True).stdout
        )
        self.assertEqual(out["text"], "aipt>bc")
        self.assertEqual(len(out["runs"]), 11)  # seven island shifts and the four Chartiers runs
        html = INDEX.read_text()
        sections = {
            "island": html.split('id="gIsland"')[1].split("</section>")[0],
            "chartiers": html.split('id="gChartiers"')[1].split("</section>")[0],
        }
        for run in out["runs"]:
            with self.subTest(run["id"]):
                self.assertGreater(run["n"], 0)
                self.assertEqual(run["bad"], 0, "a question without one right answer")
                self.assertIn(f'data-run="{run["id"]}"', sections[run["group"]])
                # extract() sees only questions asked from build() (or listed there with H.key), not from after() or
                # info callbacks; a run that asks a section only from a callback must list that question
                self.assertEqual(run["covers"], run["asked"])


if __name__ == "__main__":
    unittest.main()
