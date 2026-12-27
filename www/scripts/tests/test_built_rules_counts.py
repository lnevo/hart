"""The rule page's data and the Agents page's counts come from the source files: wiki/projects/rerail.md, W6c."""

import json
import re
import shutil
import subprocess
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
import prepare_site  # noqa: E402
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

    def test_no_rule_text_would_stop_the_site_build_as_a_leak(self) -> None:
        # why: CI skips the site build, so a rule text that matches a leak pattern would first stop the deploy
        self.assertEqual(prepare_site._leaks_in(".json")(site_views.build(DATA)), [])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_each_list_line_is_the_rules_text_and_a_rule_under_no_heading_shows_under_other(self) -> None:
        page = (WWW / "admin/rules/index.html").read_text(encoding="utf-8")
        guide = page.split("const GUIDE_TEXT = `", 1)[1].split("`", 1)[0]
        # why: the page holds headings and ids only, so no typed copy of a rule can drift from the files
        self.assertEqual([x for x in guide.split("\n") if x and not re.fullmatch(r"[#:].+|\d+", x)], [])
        tree = page[page.index("const ALL_ROWS = [") : page.index("   STATE\n")].rsplit("/*", 1)[0]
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
        workflows = len(list((ROOT / ".claude/workflows").glob("*.js")))
        settings = (ROOT / ".claude/settings.json").read_text(encoding="utf-8")
        hooks = set(re.findall(r"run_hook\.sh\\\" (\w+)\.py", settings))
        (guards,) = re.findall(r"^GUARDS=\((.*)\)$", (ROOT / "factory/ci/guards.sh").read_text(encoding="utf-8"), re.M)
        owner, safety = (sum(r["kind"] == kind for r in rows) for kind in ("owner", "safety"))
        for text in (
            f"<b>{agents}</b><span>named agents</span>",
            f"<b>{skills}</b><span>skills, with /done</span>",
            f"<b>{workflows}</b><span>saved workflow{'s' * (workflows != 1)}</span>",
            f"<b>{len(hooks)}</b><span>hooks</span>",
            f"<b>{len(steps)}</b><span>checks</span>",
            f"The {len(guards.split())} fast ones, called guards",
            f"<b>{len(rows)}</b><span>rulings</span>",
            f"{owner} are the owner's rulings and {safety} are safety rules",
            f"Code enforces {len(rows) - judged} of them",
            f"Agents keep the other {judged} by",
        ):
            self.assertIn(text, page)

    def test_the_hooks_tables_list_the_hooks_that_are_counted(self) -> None:
        source = (WWW / agents_page.PAGE_REL).read_text(encoding="utf-8")
        settings = (ROOT / ".claude/settings.json").read_text(encoding="utf-8")
        counted = set(re.findall(r"run_hook\.sh\\\" (\w+)\.py", settings))
        tables = re.findall(r'<table class="ag-stack ag-hk">.*?</table>', source, re.S)
        self.assertEqual(len(tables), 2)
        for table in tables:
            cells = re.findall(r'<td data-l="Hook">(.*?)</td>', table)
            listed = [re.search(r"<(?:code|small[^>]*)>([\w-]+)<", c)[1] for c in cells]
            self.assertEqual(sorted(listed), sorted(counted))

    def test_an_unknown_count_stops_the_build(self) -> None:
        with self.assertRaisesRegex(agents_page.PageError, "nothing"):
            agents_page.fill("{{nothing}}", {})


if __name__ == "__main__":
    unittest.main()
