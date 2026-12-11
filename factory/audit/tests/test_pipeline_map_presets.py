"""Presets as the record of a pipeline (wiki/projects/pipeline-clarity.md, lane P-8)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("build_pipeline_map", ROOT / "factory/repo/build_pipeline_map.py")
assert SPEC is not None and SPEC.loader is not None
MAP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MAP)
PSPEC = importlib.util.spec_from_file_location("pipeline_map_presets", ROOT / "factory/repo/pipeline_map_presets.py")
assert PSPEC is not None and PSPEC.loader is not None
PRESETS = importlib.util.module_from_spec(PSPEC)
PSPEC.loader.exec_module(PRESETS)
OPEN = ("wiki/pipelines/pending-one.md", "wiki/pipelines/pending-two.md")  # why: stand-ins, the real lists are empty
BARE = ("wiki/pipelines/bare-one.md",)


def preset(page: str, **more: object) -> dict:
    return {"label": page, "page": page, "kind": "pipeline", "group": "G", "focus": "f", **more}


class PageCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "wiki/pipelines").mkdir(parents=True)
        for name, rows in (("PAGES_NOT_YET_WRITTEN", OPEN), ("PAGES_WITHOUT_PRESET", BARE)):
            patcher = mock.patch.object(PRESETS, name, rows)
            patcher.start()
            self.addCleanup(patcher.stop)

    def page(self, name: str) -> str:
        (self.root / "wiki/pipelines" / name).write_text("x")
        return f"wiki/pipelines/{name}"

    def test_a_page_and_a_preset_that_match_pass(self) -> None:
        self.page("README.md")
        a = self.page("a.md")
        problems = PRESETS.page_problems([preset(a)], self.root)
        self.assertEqual([p for p in problems if "PAGES_" not in p], [])

    def test_a_page_with_no_preset_fails(self) -> None:
        self.page("lonely.md")
        problems = PRESETS.page_problems([], self.root)
        self.assertIn("wiki/pipelines/lonely.md has no preset in factory/pipeline/map/presets.toml", problems)

    def test_a_preset_whose_page_is_missing_fails(self) -> None:
        problems = PRESETS.page_problems([preset("wiki/pipelines/gone.md")], self.root)
        self.assertIn("preset 'wiki/pipelines/gone.md': page wiki/pipelines/gone.md does not exist", problems)

    def test_a_kind_outside_the_three_and_a_missing_group_fail(self) -> None:
        a = self.page("a.md")
        problems = PRESETS.page_problems([preset(a, kind="idea", group="")], self.root)
        self.assertTrue(any("kind 'idea' is not one of pipeline, tool, reference" in p for p in problems))
        self.assertTrue(any("needs a group" in p for p in problems))

    def test_a_pending_page_passes_until_it_is_written_and_then_fails(self) -> None:
        pending = OPEN[0]
        everything = [preset(p) for p in OPEN]
        shown = [p for p in PRESETS.page_problems(everything, self.root) if "does not exist" in p]
        self.assertEqual(shown, [])
        (self.root / pending).write_text("x")
        self.assertIn(
            f"{pending} exists now: remove it from PAGES_NOT_YET_WRITTEN in pipeline_map_presets.py",
            PRESETS.page_problems(everything, self.root),
        )

    def test_a_bare_page_passes_until_it_gets_a_preset(self) -> None:
        (self.root / BARE[0]).write_text("x")
        self.assertFalse([p for p in PRESETS.page_problems([], self.root) if BARE[0] in p and "not a page" in p])
        got = PRESETS.page_problems([preset(BARE[0])], self.root)
        self.assertTrue(any(f"{BARE[0]} has a preset now" in p for p in got))

    def test_an_allowed_page_that_is_gone_fails(self) -> None:
        got = PRESETS.page_problems([], self.root)
        self.assertTrue(any(f"{BARE[0]} is not a page" in p for p in got))
        self.assertTrue(any(f"{OPEN[0]} is in PAGES_NOT_YET_WRITTEN but no preset names it" in p for p in got))


class StatusTest(unittest.TestCase):
    NODES = [{"id": "a"}, {"id": "b", "status": "parked"}, {"id": "c", "status": "live"}]

    def status(self, **pr: object) -> str:
        return PRESETS.with_status([pr], self.NODES)[0]["status"]

    def test_the_focus_decides_parked(self) -> None:
        self.assertEqual(self.status(focus="b", line=["a", "b"]), "parked")

    def test_a_parked_box_on_a_live_line_is_part_parked(self) -> None:
        self.assertEqual(self.status(focus="a", line=["a", "b", "c"]), "part parked")

    def test_everything_live_is_live_with_or_without_a_line(self) -> None:
        self.assertEqual(self.status(focus="a", line=["a", "c"]), "live")
        self.assertEqual(self.status(focus="c"), "live")


class RealPresetsTest(unittest.TestCase):
    def test_the_real_presets_match_the_real_pages(self) -> None:
        data = json.loads(MAP.graph_text(MAP.graph()))
        self.assertEqual(PRESETS.page_problems(data["presets"], ROOT), [])

    def test_the_menu_opens_on_the_eight_showcases(self) -> None:
        data = json.loads(MAP.graph_text(MAP.graph()))
        self.assertEqual([p["group"] for p in data["presets"][:8]], ["Showcases"] * 8)
        self.assertNotIn("Showcases", [p["group"] for p in data["presets"][8:]])


if __name__ == "__main__":
    unittest.main()
