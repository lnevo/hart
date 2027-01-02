"""The code_files block of the build-times feed (build_times_code.py, build_times_topics.py): the Code Size page."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_code as code  # noqa: E402
from build_times_topics import AREAS, OTHER, area_of, topic_of  # noqa: E402


def git(repo: Path, *args: str) -> None:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run(["git", "-C", str(repo), *who, *args], check=True, capture_output=True)


class CodeFiles(unittest.TestCase):
    def test_every_code_file_is_once_under_its_area_and_topic_and_the_sums_agree(self) -> None:
        files = {
            "Makefile": 2,
            "factory/ship/push.py": 3,
            "www/js/nav.js": 4,
            "jmri/build/tests/test_panel.py": 5,
            "newfolder/thing.py": 6,
            "www/index.html": 7,
            "www/astro/src/styles/site.css": 8,
            "docs/benchwork/cut_plan.html": 9,
        }
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for path, lines in files.items():
                (repo / path).parent.mkdir(parents=True, exist_ok=True)
                (repo / path).write_text("x\n" * lines, encoding="utf-8")
            git(repo, "init", "-q")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "files")
            git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            got = code.code_files(repo, None)
            total = code.count(repo, got["commit"])
        rows = [row for topics in got["areas"].values() for listed in topics.values() for row in listed]
        self.assertEqual(
            {p: n for p, n, _kind in rows}, {p: n for p, n in files.items() if p != "docs/benchwork/cut_plan.html"}
        )
        for i, kind in enumerate(got["kinds"]):
            self.assertEqual(sum(n for _p, n, k in rows if k == i), total[kind], kind)
        self.assertEqual(got["areas"][OTHER], {OTHER: [["newfolder/thing.py", 6, 2]]})

    def test_a_git_fault_keeps_the_last_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(code.code_files(Path(tmp), {"commit": "a"}), {"commit": "a"})
            self.assertEqual(code.code_size(Path(tmp), Path(tmp), {"days": []}), {"days": []})

    def test_a_day_is_counted_at_its_last_commit_and_a_day_without_one_at_the_commit_before(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            for lines, when in enumerate(("12-23T09:00:00", "12-23T23:59:59", "12-25T00:00:00"), 1):
                (repo / "a.py").write_text("x\n" * lines, encoding="utf-8")
                (repo / "tests").mkdir(exist_ok=True)
                (repo / f"tests/test_{lines}.py").write_text("x\n", encoding="utf-8")
                git(repo, "add", "-A")
                with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2026-" + when}):
                    git(repo, "commit", "-qm", "files")
            git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            tip = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            (repo / "cache").mkdir()
            (repo / "cache" / code.CACHE_NAME).write_text(json.dumps({tip: {"railroad_code": 99}}), encoding="utf-8")
            got = code.code_size(repo, repo / "cache", None)
        self.assertEqual([day["railroad_code"] for day in got["days"][:3]], [2, 2, 3])
        self.assertEqual(got["current"]["railroad_code"], 3)
        self.assertEqual([sum(day["files"].values()) for day in got["days"][:3]], [3, 3, 4])
        self.assertEqual(sum(got["current"]["files"].values()), 4)
        # why: a.py is railroad code and the tests folder holds railroad tests, each of one line
        self.assertEqual(got["current"]["parts"], {OTHER: {OTHER: [0, 0, 3, 3, 0, 0, 1, 3]}})

    def test_the_longest_prefix_gives_the_area(self) -> None:
        for path, area in (
            ("tools/hartlib/src/hartlib/core/paths.py", "Core"),
            ("tools/hartlib/src/hartlib/layout/masts.py", "Layout"),
            ("docs/ctc/history/build.py", "Site"),
            ("jmri/layouts/hart/roster/x.py", "Operations"),
            ("docs/wiring/scripts/sml_snapshot.py", "Layout"),
        ):
            self.assertEqual(area_of(path), area, path)

    def test_a_topic_goes_by_what_the_file_is_for(self) -> None:
        for path, topic in (
            ("tools/hosts/deploy/pi_deploy.sh", "Deploys"),
            ("ops/hart-ops/crew_list.py", "Crew instructions and lists"),
            ("www/scripts/ux_page.py", "Page checks"),
            ("www/astro/src/pages/admin/index.astro", "Admin and build times"),
            ("www/astro/src/pages/index.astro", "Site pages"),
            ("docs/benchwork/helix.py", "Benchwork"),
        ):
            self.assertEqual(topic_of(path, area_of(path)), topic, path)

    def test_the_page_names_every_area(self) -> None:
        page = (hartlib.root.REPO_ROOT / "www/admin/eng/code/common.js").read_text(encoding="utf-8")
        text = page.split("const HOLDS = {", 1)[1].split("\n};", 1)[0]
        for area in AREAS:
            self.assertIn(f"{area}: ", text)


if __name__ == "__main__":
    unittest.main()
