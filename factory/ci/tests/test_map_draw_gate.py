from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT


def load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = load("map_draw_gate_under_test", "factory/ci/map_draw_gate.py")


def decide(env: dict[str, str], paths: list[str] | Exception) -> tuple[bool, str]:
    def listing(_root: Path) -> list[str]:
        if isinstance(paths, Exception):
            raise paths
        return paths

    return GATE.decide(env, ROOT, local=listing, pr=listing)


class GateTest(unittest.TestCase):
    def test_a_change_outside_the_page_code_skips(self) -> None:
        for env in ({}, {"CI": "true", "GITHUB_EVENT_NAME": "pull_request"}):
            with self.subTest(env=env):
                run, why = decide(env, ["factory/pipeline/map/core.toml", "tools/hosts/x.sh", "wiki/home.md"])
                self.assertFalse(run, why)

    def test_each_page_file_runs_them(self) -> None:
        for path in (
            "factory/repo/build_pipeline_map.py",
            "factory/repo/pipeline_map_layout.js",
            "factory/repo/pipeline_map_page.html",
            "factory/repo/pipeline_map_folds.csv",
            "factory/repo/agent_docs_map.py",
            "factory/audit/tests/pipeline_map_fixtures.py",
            "factory/audit/tests/test_pipeline_map_draw.py",
            "factory/ci/map_draw_gate.py",
            "www/scripts/prepare_site.py",
        ):
            with self.subTest(path=path):
                run, why = decide({}, ["README.md", path])
                self.assertTrue(run)
                self.assertIn(path, why)

    def test_the_real_page_code_is_all_listed(self) -> None:
        listed = {p.relative_to(ROOT).as_posix() for p in (ROOT / "factory/repo").glob("pipeline_map*")}
        listed |= {"factory/repo/build_pipeline_map.py"}
        self.assertEqual(GATE.hits(sorted(listed)), sorted(listed))

    def test_every_script_and_stylesheet_the_page_inlines_is_listed(self) -> None:
        bpm = load("bpm_under_test", "factory/repo/build_pipeline_map.py")
        inlined = [p.relative_to(ROOT).as_posix() for p in (*bpm.SCRIPTS, bpm.TEMPLATE)]
        self.assertEqual(GATE.hits(inlined), inlined)

    def test_a_run_that_is_not_a_pull_request_runs_them(self) -> None:
        for event in ("push", "schedule", "workflow_dispatch", ""):
            with self.subTest(event=event):
                run, _ = decide({"CI": "true", "GITHUB_EVENT_NAME": event}, ["wiki/home.md"])
                self.assertTrue(run)

    def test_a_run_that_asks_for_something_runs_them(self) -> None:
        for name in ("FULL", "CHECK_ONLY", "MAP_DRAW"):
            with self.subTest(name=name):
                run, why = decide({name: "1"}, ["wiki/home.md"])
                self.assertTrue(run)
                self.assertIn(name, why)

    def test_git_that_cannot_say_runs_them(self) -> None:
        run, why = decide({}, GATE.ChangedFilesError("no merge base with origin/main"))
        self.assertTrue(run)
        self.assertIn("cannot tell what changed", why)

    def test_the_drawing_job_declares_what_the_graph_job_reads(self) -> None:
        decls = load("unit_decls_under_test", "factory/ci/unit_decls.py")
        graph = decls.EXTRA["unit-guards test_pipeline_map"]
        self.assertEqual(sorted(decls.EXTRA["unit-guards test_pipeline_map_draw"]), sorted(graph))

    def test_exit_codes(self) -> None:
        self.assertEqual(GATE.NO_CHANGE, 3)


if __name__ == "__main__":
    unittest.main()
