"""make land's merge event: wiki/projects/scores-uplift.md, Next item 4."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest import mock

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


BASE = load(ROOT / "factory/audit/tests/land_case.py", "hart_land_merge_event_base")
LAND = BASE.LAND
LANE = "Lane S-L17 of wiki/projects/scores-uplift.md\n\n"


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


class MergeEvent(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def events(self) -> list[dict[str, Any]]:
        return [json.loads(x) for f in (self.tmp / "events").glob("*.jsonl") for x in f.read_text().splitlines()]

    def run_job(self, gh: Any, **kw: Any) -> tuple[int, str]:
        lnd = BASE.lander(gh, events=True, events_folder=self.tmp / "events", **kw)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.run_job(lnd, 12, log_dir=self.tmp / "land")
        return code, buf.getvalue()

    def lane_pr(self, open_prs: str = "[]") -> tuple[Any, list[list[dict[str, Any]]]]:
        gh = BASE.FakeGitHub()
        gh.pr["body"] = LANE + gh.pr["body"]
        seen: list[list[dict[str, Any]]] = []

        def watched(args: list[str]) -> str:
            if args[:2] == ["run", "list"]:
                seen.append(self.events())
            return open_prs if args[:2] == ["pr", "list"] else gh(args)

        return watched, seen

    def test_the_merge_event_names_the_lane_before_mains_run_is_read(self) -> None:
        gh, seen = self.lane_pr()
        code, out = self.run_job(gh)
        self.assertEqual(code, 0, out)
        self.assertTrue(seen, "main's push run was read")
        first = [(e["kind"], e.get("project"), e.get("lane")) for e in seen[0]]
        self.assertEqual(first, [("merge", "scores-uplift", "S-L17")])
        self.assertFalse(seen[0][0].get("lane_open"))

    def test_the_job_ends_with_one_merge_and_a_land_event_for_mains_run(self) -> None:
        gh, _ = self.lane_pr()
        code, out = self.run_job(gh)
        got = self.events()
        self.assertEqual([e["kind"] for e in got], ["merge", "land"], out)
        self.assertEqual(got[1]["text"], f"merged {BASE.MERGE}, main green")
        self.assertEqual(got[1]["exit"], 0)

    def test_main_red_is_the_land_events_end(self) -> None:
        gh = BASE.FakeGitHub(push_runs=[[BASE.push_run("completed", "failure")]])
        code, out = self.run_job(gh)
        got = self.events()
        self.assertEqual(code, LAND.MAIN_RED_EXIT, out)
        self.assertEqual(
            [(e["kind"], e.get("exit")) for e in got],
            [("merge", None), ("notice", None), ("land", LAND.MAIN_RED_EXIT)],
        )

    def test_another_open_pr_of_the_lane_keeps_its_eta(self) -> None:
        other = json.dumps([{"number": 13, "body": LANE + "second half"}])
        gh, seen = self.lane_pr(other)
        self.run_job(gh)
        self.assertEqual(seen[0][0].get("lane_open"), "#13")

    def test_a_merge_event_that_raises_still_watches_main(self) -> None:
        real = LAND.load_tool

        def broken(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError("events broke")

        def loads(path: Path, name: str) -> Any:
            return SimpleNamespace(append=broken) if name == "events" else real(path, name)

        lnd = BASE.lander(BASE.FakeGitHub(), events=True, events_folder=self.tmp / "events")
        with (
            mock.patch.object(LAND, "load_tool", side_effect=loads),
            mock.patch.object(lnd, "watch_main", return_value=0) as watched,
            contextlib.redirect_stdout(io.StringIO()) as buf,
        ):
            code = lnd.land(12)
        self.assertEqual(code, 0, buf.getvalue())
        watched.assert_called_once_with(BASE.MERGE)
        self.assertIn("status event not written: events broke", buf.getvalue())


class LoadTool(unittest.TestCase):
    def test_a_script_loads_from_its_own_folder_and_a_missing_one_is_none(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "tools/probe").mkdir(parents=True)
        (root / "tools/probe/land_probe_tool.py").write_text("ANSWER = 42\n", encoding="utf-8")
        self.addCleanup(sys.modules.pop, "land_probe_tool", None)
        saved = list(sys.path)
        self.addCleanup(sys.path.__setitem__, slice(None), saved)
        module = LAND.load_tool(root / "tools/probe/land_probe_tool.py", "land_probe_tool")
        self.assertEqual(getattr(module, "ANSWER", None), 42)
        self.assertEqual(sys.path[0], str(root / "tools/probe"))
        self.assertIsNone(LAND.load_tool(root / "tools/probe/absent.py", "absent"))


if __name__ == "__main__":
    unittest.main()
