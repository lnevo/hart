"""The rule page's data and the Agents page's counts come from the source files: wiki/projects/rerail.md, W6c."""

import json
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import agents_page  # noqa: E402
import site_views  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WWW = ROOT / "www"
DATA = "admin/data/rulings.json"


def toml(rel: str) -> dict:
    return tomllib.loads((ROOT / rel).read_text(encoding="utf-8"))


class RulePageData(unittest.TestCase):
    def test_the_page_reads_data_that_matches_the_rules_files_in_number_and_text(self) -> None:
        page = (WWW / "admin/rules/index.html").read_text(encoding="utf-8")
        self.assertIn(f'fetch("/{DATA}", {{ cache: "no-cache"', page)
        self.assertNotRegex(page, r'const RAW_DATA = \{|"withdrawn": \[')
        data = json.loads(site_views.build(DATA))
        rows, gone = toml("wiki/rulings.toml")["ruling"], toml("archive/rulings-withdrawn.toml")["withdrawn"]
        self.assertEqual(data, {"ruling": rows, "withdrawn": gone})
        # why: a rule with no line in the page's own category list is in the data and never drawn
        guide = page.split("const GUIDE_TEXT = `", 1)[1].split("`", 1)[0]
        listed = {f"R{n}" for n in re.findall(r"^(\d+) ", guide, re.M)}
        self.assertEqual({r["id"] for r in rows + gone} - listed, set())


class AgentsPageCounts(unittest.TestCase):
    def test_every_count_is_filled_from_the_source_files(self) -> None:
        source = (WWW / agents_page.PAGE_REL).read_text(encoding="utf-8")
        typed = (
            r"\b\d+(?:</b><span>| (?:named|saved|short|fast|quick|numbered|kinds|hooks|checks|inspections|derails|"
            r"agent files|general orders|rulings|orders)\b)|<h[23]>[^<]*\(\d+\)|<b>[^<]*· \d+</b>"
        )
        self.assertEqual(re.findall(typed, source), [])
        rows = toml("wiki/rulings.toml")["ruling"]
        steps = toml("factory/pipeline/checks.toml")["step"]
        judged = sum(set(r["enforcer"]) == {"judgment"} for r in rows)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / agents_page.PAGE_REL
            out.parent.mkdir(parents=True)
            out.write_text(source, encoding="utf-8")
            agents_page.write(Path(tmp))
            page = out.read_text(encoding="utf-8")
        self.assertNotIn("{{", page)
        agents = len(list((ROOT / ".claude/agents").glob("*.md")))
        skills = len(list((ROOT / ".claude/skills").glob("*/SKILL.md"))) + 1
        for text in (
            f"<b>{agents}</b><span>named agents</span>",
            f"<b>{skills}</b><span>skills, with /done</span>",
            f"<b>{len(steps)}</b><span>checks</span>",
            f"<b>{len(rows)}</b><span>rulings</span>",
            f"Code enforces {len(rows) - judged} of them",
            f"Agents keep the other {judged} by",
        ):
            self.assertIn(text, page)

    def test_an_unknown_count_stops_the_build(self) -> None:
        with self.assertRaisesRegex(agents_page.PageError, "nothing"):
            agents_page.fill("{{nothing}}", {})


if __name__ == "__main__":
    unittest.main()
