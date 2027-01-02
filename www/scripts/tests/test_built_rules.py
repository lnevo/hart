"""The rule page's data comes from the source files: archive/history/wiki/projects/rerail.md, W6c."""

import json
import re
import shutil
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import prepare_site  # noqa: E402
import site_views  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WWW = ROOT / "www"
SCRIPTS = WWW / "admin/rules"
DATA = "admin/data/rulings.json"


def toml(rel: str) -> dict:
    return tomllib.loads((ROOT / rel).read_text(encoding="utf-8"))


class RulePageData(unittest.TestCase):
    def test_the_page_reads_data_that_matches_the_rules_files_in_number_and_text(self) -> None:
        page = (SCRIPTS / "data.js").read_text(encoding="utf-8")
        self.assertIn(f'fetch("/{DATA}", {{ cache: "no-cache"', page)
        self.assertNotRegex(page, r'const RAW_DATA = \{|"withdrawn": \[')
        data = json.loads(site_views.build(DATA))
        rows, gone = toml("wiki/rulings.toml")["ruling"], toml("archive/rulings-withdrawn.toml")["withdrawn"]
        self.assertEqual(data, {"ruling": rows, "withdrawn": gone})

    def test_no_rule_text_would_stop_the_site_build_as_a_leak(self) -> None:
        # why: CI skips the site build, so a rule text that matches a leak pattern would first stop the deploy
        self.assertEqual(prepare_site._leaks_in(".json")(site_views.build(DATA)), [])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_each_list_line_is_the_rules_text_and_a_rule_under_no_heading_shows_under_other(self) -> None:
        page = (SCRIPTS / "data.js").read_text(encoding="utf-8")
        guide = page.split("const GUIDE_TEXT = `", 1)[1].split("`", 1)[0]
        # why: the page holds headings and ids only, so no typed copy of a rule can drift from the files
        self.assertEqual([x for x in guide.split("\n") if x and not re.fullmatch(r"[#:].+|\d+", x)], [])
        tree = (SCRIPTS / "tree.js").read_text(encoding="utf-8")
        tree = "".join(x for x in tree.splitlines(keepends=True) if not x.startswith(("import ", "export ")))
        data = json.loads(site_views.build(DATA))
        data["ruling"].append({"id": "R999", "text": "a rule no heading lists", "enforcer": ["judgment"]})
        script = (
            f"const RAW_DATA = {json.dumps(data)};\nconst GUIDE_TEXT = `{guide}`;\n{tree}\n"
            "console.log(JSON.stringify(CATEGORIES.map(c => [c.name, "
            "c.topics.flatMap(t => t.items.map(r => [r.id, r.summary]))])));"
        )
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        drawn = json.loads(done.stdout)
        self.assertEqual(drawn[-1], ["Other", [["R999", "a rule no heading lists"]]])
        lines = [line for _, items in drawn for line in items]
        self.assertEqual(sorted(lines), sorted([r["id"], r["text"]] for r in data["ruling"] + data["withdrawn"]))


if __name__ == "__main__":
    unittest.main()
