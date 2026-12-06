"""make land's Reviewed: rule, lane P-L16 of wiki/projects/process-reset.md; GitHub is test_land.py's fake."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BASE = load(ROOT / "tools/audit/tests/test_land.py", "hart_land_review_base")
LAND = BASE.LAND
REVIEWED = "Reviewed: /code-review high, 3 findings, 2 fixed after finding-verifier"


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


def fake(paths: list[str], body: str = "", login: str = "lnevo-agent", **pr: Any) -> Any:
    gh = BASE.FakeGitHub()
    gh.pr.update(files=[{"path": p} for p in paths], body=body, author={"login": login}, **pr)
    return gh


def land(gh: Any) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = BASE.lander(gh).land(12, watch_main=False)
    return code, buf.getvalue()


class Refused(unittest.TestCase):
    def assert_refused(self, gh: Any, *words: str) -> str:
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        for w in words:
            self.assertIn(w, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        self.assertFalse(any(c[:1] == ["api"] for c in gh.calls), "refused before main is read")
        return out

    def test_risky_paths_without_a_review_line_are_refused_and_named(self) -> None:
        gh = fake(["tools/agent/land.py", "www/index.html", "Makefile", ".claude/hooks/guard.py"], body="Lane x")
        out = self.assert_refused(gh, "PR #12 changes .claude/hooks/guard.py, Makefile, tools/agent/land.py and")
        self.assertIn(f"add a line such as '{REVIEWED}'", out)
        self.assertNotIn("www/index.html", out.split("changes", 1)[1].split("and its")[0])

    def test_each_risky_prefix_is_refused(self) -> None:
        for path in (
            ".claude/agents/tool-fixer.md",
            ".github/workflows/check.yml",
            "tools/ci/changed_kind.py",
            "tools/hosts/sync.sh",
            "tools/hartlib/src/hartlib/root.py",
            "tools/schematic/draw.py",
            "www/scripts/deploy_hartrailroad.sh",
        ):
            with self.subTest(path=path):
                self.assert_refused(fake([path]), f"changes {path} and")

    def test_a_reviewed_line_without_findings_is_refused(self) -> None:
        self.assert_refused(fake(["tools/agent/land.py"], body="Lane x\nReviewed: yes"), "no review line")

    def test_reviewed_mid_line_does_not_count(self) -> None:
        self.assert_refused(fake(["tools/ci/x.py"], body="Not Reviewed: 0 findings"), "no review line")

    def test_files_gh_did_not_list_are_refused(self) -> None:
        gh = fake(["www/index.html"], changedFiles=150)
        self.assert_refused(gh, "149 file(s) gh did not list")


class Lands(unittest.TestCase):
    def assert_lands(self, gh: Any) -> None:
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(gh.merge_call())

    def test_a_reviewed_line_lets_a_risky_pr_land(self) -> None:
        self.assert_lands(fake(["tools/agent/land.py"], body=f"Lane x\n\n## Update\n\n{REVIEWED}\n"))

    def test_the_lane_workflow_line_counts(self) -> None:
        line = "Reviewed: high review in the lane workflow, 0 finding(s), 0 fixed after finding-verifier"
        self.assert_lands(fake(["tools/hosts/x.sh"], body=line))

    def test_docs_under_a_risky_folder_need_no_review(self) -> None:
        self.assert_lands(fake(["tools/agent/AGENTS.md", ".github/pull_request_template.md", "wiki/home.md"]))

    def test_dependabot_needs_no_review(self) -> None:
        for login in LAND.DEPENDABOT:
            with self.subTest(login=login):
                self.assert_lands(fake([".github/workflows/check.yml"], login=login))

    def test_other_paths_need_no_review(self) -> None:
        self.assert_lands(fake(["jmri/layouts/hart/output/tables.xml", "www/index.html", "tools/audit/x.py"]))

    def test_view_asks_for_body_author_and_count(self) -> None:
        self.assertTrue({"body", "author", "changedFiles"} <= set(LAND.VIEW.split(",")))


class SharedList(unittest.TestCase):
    def test_lane_workflow_risky_list_holds_every_land_entry(self) -> None:
        text = (ROOT / ".claude/workflows/lane.js").read_text(encoding="utf-8")
        found = re.search(r"const RISKY = (\[.*?\])", text, re.S)
        assert found, "lane.js has no RISKY list"
        lane = json.loads(found.group(1).replace("'", '"'))
        self.assertEqual([p for p in LAND.risky_paths(ROOT) if p not in lane], [], "add these to lane.js's RISKY")

    def test_a_missing_or_empty_list_refuses_every_pr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for text, words in (("", "cannot be read"), ("prefix,why\n", "names no path")):
                if text:
                    (root / LAND.RISKY).parent.mkdir(parents=True, exist_ok=True)
                    (root / LAND.RISKY).write_text(text, encoding="utf-8")
                with self.subTest(words=words):
                    gh = fake(["www/index.html"])
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        code = BASE.lander(gh, root=root).land(12, watch_main=False)
                    self.assertEqual(code, 1, buf.getvalue())
                    self.assertIn(words, buf.getvalue())
                    self.assertIsNone(gh.merge_call())


if __name__ == "__main__":
    unittest.main()
