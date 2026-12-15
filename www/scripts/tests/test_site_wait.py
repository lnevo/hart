"""The website deploy's wait list of docs/hosts/DEPLOY.md, G0c (tools/hosts/deploy/site_wait.py, ci_wait.py --site)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    hartlib.root.use("tools/hosts/deploy")
    import ci_wait
    import site_wait


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class SiteKindTest(unittest.TestCase):
    OLD = frozenset({"www/data/speedmatch/runs", "www/data", "www"})

    def kind(self, path: str, added: bool = False) -> str | None:
        return site_wait.kind(site_wait.Change(path, added), self.OLD)

    def test_the_deploy_script_and_its_gate_wait(self) -> None:
        for path in (
            "www/scripts/deploy_hartrailroad.sh",
            "www/scripts/check_portal_build.py",
            "tools/hosts/deploy/ci_pass.py",
            "tools/hosts/deploy/site_wait.csv",
        ):
            self.assertEqual(site_wait.GATE, self.kind(path), path)

    def test_page_and_data_builders_wait(self) -> None:
        for path in ("www/scripts/prepare_site.py", "www/scripts/portal_nojs.py", "www/scripts/build_exam_answers.js"):
            self.assertEqual(site_wait.BUILDER, self.kind(path), path)

    def test_server_config_waits(self) -> None:
        for path in ("www/.htaccess", "www/robots.txt", "www/sitemap.xml", "www/remote/api.php", "www/_headers"):
            self.assertEqual(site_wait.SERVER, self.kind(path), path)

    def test_a_new_data_feed_waits(self) -> None:
        self.assertEqual(site_wait.FEED, self.kind("www/data/new-feed.json", added=True))
        self.assertEqual(site_wait.FEED, self.kind("www/newfeed/items.xml", added=True))

    def test_a_new_entry_in_a_feed_or_an_edit_to_one_does_not_wait(self) -> None:
        self.assertIsNone(self.kind("www/data/speedmatch/runs/r37.json", added=True))
        self.assertIsNone(self.kind("www/data/crew.json"))

    def test_wording_styles_images_pages_docs_wiki_and_media_never_wait(self) -> None:
        for path in (
            "www/about/index.html",
            "www/css/site.css",
            "www/assets/share/card.png",
            "www/index.html",
            "docs/hosts/DEPLOY.md",
            "wiki/home.md",
            "media/photos/a.jpg",
            "www/scripts/tests/test_deploy_script.py",
            "www/scripts/layout_docs_labels.csv",
        ):
            self.assertIsNone(self.kind(path, added=True), path)

    def test_every_generator_that_writes_www_data_is_listed(self) -> None:
        spec = importlib.util.spec_from_file_location("pq", hartlib.root.REPO_ROOT / "factory/repo/pipeline_query.py")
        assert spec and spec.loader
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)
        graph = pq.load_graph(pq.BUILD.GRAPH)
        nodes = {n["id"]: n for n in graph["nodes"]}
        writers = {
            nodes[e["from"]]["path"]
            for e in graph["edges"]
            if (nodes[e["to"]].get("path") or "").startswith("www/data")
            and nodes[e["from"]]["kind"] == "generator"
            and nodes[e["from"]].get("path")
        }
        self.assertTrue(writers)
        missing = sorted(p for p in writers if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them as builder rows of tools/hosts/deploy/site_wait.csv")


class SiteNeedsWaitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        _git(self.repo, "init", "-q", "-b", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
            _git(self.repo, "config", key, value)
        self.first = self.commit({"README": "x\n"})

    def commit(self, files: dict[str, str]) -> str:
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")
        _git(self.repo, "add", *files)
        _git(self.repo, "commit", "-q", "-m", "change")
        return _git(self.repo, "rev-parse", "HEAD")

    def manifest(self, commit: str | None) -> Path:
        path = self.repo / ".deploy-manifest.json"
        path.write_text(json.dumps({"deploy": {"commit": commit}} if commit else {}), encoding="utf-8")
        return path

    def test_page_text_since_the_last_deploy_does_not_wait(self) -> None:
        base = self.commit({"www/about/index.html": "a\n", "www/data/crew.json": "{}\n"})
        head = self.commit({"www/about/index.html": "b\n", "www/css/x.css": "a{}\n", "www/data/crew.json": "[]\n"})
        wait, why = ci_wait.site_needs_wait(self.repo, head, self.manifest(base))
        self.assertFalse(wait, why)
        self.assertIn(f"none of the 3 path(s) changed since the last deploy ({base[:12]})", why)

    def test_a_builder_or_a_new_feed_since_the_last_deploy_waits(self) -> None:
        base = self.commit({"www/data/crew.json": "{}\n"})
        head = self.commit({"www/scripts/prepare_site.py": "\n", "www/data/new.json": "{}\n"})
        wait, why = ci_wait.site_needs_wait(self.repo, head, self.manifest(base))
        self.assertTrue(wait)
        self.assertIn("www/data/new.json (a new data feed)", why)
        self.assertIn("www/scripts/prepare_site.py (code that builds pages or data)", why)

    def test_no_record_of_the_last_deploy_waits(self) -> None:
        for commit in (None, "f" * 40):
            with self.subTest(commit=commit):
                wait, _ = ci_wait.site_needs_wait(self.repo, self.first, self.manifest(commit))
                self.assertTrue(wait)


if __name__ == "__main__":
    unittest.main()
