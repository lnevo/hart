from __future__ import annotations

import json
import sys
import unittest
from subprocess import run as run_proc
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import lane_waits  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=TZ)
PAGE = """## Lanes

| Lane | Work | Starts after | State |
|---|---|---|---|
| H0 Drift | first | this page | done |
| H1 | second | H0 | planned |
| H2 | third | H1, H9 | planned |
| H3 | fourth | Z7 | planned |
| H4 | fifth | H1 | planned |
"""


def lane(lid: str, status: str, **kw: Any) -> dict[str, Any]:
    return {"id": lid, "status": status, "prs": [], "started": "", "updated": "", "eta_at": "", **kw}


def run_node(code: str) -> str:
    return run_proc(["node", "-e", code], capture_output=True, text=True, check=True).stdout


def run(lanes: list[dict[str, Any]]) -> dict[str, Any]:
    starts = {"p": work.lane_cells(PAGE, work.STARTS_COLUMNS)}
    return lane_waits.annotate([{"id": "p", "lanes": lanes}], [], starts, NOW)[0]


class StartsAfterColumn(unittest.TestCase):
    def test_reads_the_column(self) -> None:
        cells = work.lane_cells(PAGE, work.STARTS_COLUMNS)
        self.assertEqual(cells["H2"], "H1, H9")
        self.assertEqual(work.lane_whats(PAGE)["H1"], "second")

    def test_page_without_the_column(self) -> None:
        self.assertEqual(work.lane_cells("| Lane | Work |\n|---|---|\n| A | x |\n", work.STARTS_COLUMNS), {})


class PlannedStart(unittest.TestCase):
    def test_real_start_kept(self) -> None:
        got = run([lane("H1", "running", started="2026-12-11T10:00:00-05:00")])["lanes"][0]
        self.assertNotIn("planned_start", got)
        self.assertEqual(got["started"], "2026-12-11T10:00:00-05:00")

    def test_planned_lane_starts_at_the_eta_of_the_lane_it_follows(self) -> None:
        first = lane("H1", "running", started="2026-12-11T10:00:00-05:00", eta_at="2026-12-11T17:00:00-05:00")
        p = run([first, lane("H4", "queued")])
        by = {ln["id"]: ln for ln in p["lanes"]}
        self.assertEqual(by["H4"]["planned_start"], "2026-12-11T17:00:00-05:00")
        self.assertEqual(by["H4"]["started"], "")

    def test_latest_of_several_lanes_and_unknown_ones_ignored(self) -> None:
        p = run([lane("H1", "running", eta_at="2026-12-11T17:00:00-05:00"), lane("H2", "queued")])
        self.assertEqual({ln["id"]: ln for ln in p["lanes"]}["H2"]["planned_start"], "2026-12-11T17:00:00-05:00")

    def test_merged_lane_ends_at_its_merge_time_not_its_old_eta(self) -> None:
        done = lane("H1", "merged", updated="2026-12-11T14:00:00-05:00", eta_at="2026-12-11T17:00:00-05:00")
        p = run([done, lane("H4", "queued")])
        self.assertEqual({ln["id"]: ln for ln in p["lanes"]}["H4"]["planned_start"], "2026-12-11T14:00:00-05:00")

    def test_unknown_lane_falls_back_to_now(self) -> None:
        p = run([lane("H3", "queued")])
        self.assertEqual(p["lanes"][0]["planned_start"], NOW.isoformat(timespec="seconds"))

    def test_lane_with_a_pr_or_start_is_not_planned(self) -> None:
        p = run([lane("H3", "queued", prs=[5])])
        self.assertNotIn("planned_start", p["lanes"][0])


class MergedSpan(unittest.TestCase):
    def test_merged_lanes_make_one_summary(self) -> None:
        p = run(
            [
                lane("H0", "merged", started="2026-12-10T09:00:00-05:00", updated="2026-12-10T12:00:00-05:00"),
                lane("H1", "done", started="2026-12-10T11:00:00-05:00", updated="2026-12-11T08:00:00-05:00"),
                lane("H2", "running", started="2026-12-11T09:00:00-05:00"),
            ]
        )
        self.assertEqual(
            p["merged_span"], {"n": 2, "start": "2026-12-10T09:00:00-05:00", "end": "2026-12-11T08:00:00-05:00"}
        )

    def test_no_merged_lanes(self) -> None:
        self.assertEqual(run([lane("H1", "running")])["merged_span"], {"n": 0, "start": "", "end": ""})

    def test_planned_lane_without_eta_is_drawn_at_its_planned_start(self) -> None:
        js = hartlib.root.REPO_ROOT / "factory/status/site/work/gantt.js"
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({str(js)!r});"
            "const now=Date.parse('2026-12-11T15:00-05:00');"
            "const l={status:'queued',prs:[],started:'',eta_at:'',planned_start:'2026-12-11T17:00-05:00'};"
            "console.log(JSON.stringify(window.Gantt.span(l,now)));"
        )
        out = run_node(probe)
        got = json.loads(out)
        start = datetime(2026, 12, 11, 17, 0, tzinfo=TZ).timestamp() * 1000
        self.assertEqual((got["a"], got["b"], got["late"]), (start, start, False))


class Window(unittest.TestCase):
    def scale(self, projects: list[dict[str, Any]], back_h: float = 0) -> dict[str, Any]:
        js = hartlib.root.REPO_ROOT / "factory/status/site/work/gantt.js"
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({str(js)!r});"
            "const now=Date.parse('2026-12-11T15:00-05:00');"
            f"const D={{built:'2026-12-11T15:00-05:00',projects:{json.dumps(projects)}}};"
            f"const r=window.Gantt.scale(D,now,{back_h}*3600e3);"
            "console.log(JSON.stringify({x0:r.x0,x1:r.x1,max:r.max,off:r.off,now}));"
        )
        return json.loads(run_node(probe))

    @staticmethod
    def proj(pid: str, *lanes: dict[str, Any]) -> dict[str, Any]:
        return {"id": pid, "title": pid, "status": "running", "lanes": list(lanes)}

    def test_default_is_the_last_12_hours(self) -> None:
        a = lane("A", "running", started="2026-12-11T09:00:00-05:00")
        got = self.scale([self.proj("p", a)])
        self.assertEqual(got["x1"] - got["x0"], 12 * 3600e3)
        self.assertEqual(got["x1"] - got["now"], 3600e3)
        self.assertEqual(got["max"], 0)

    def test_dependabot_bar_a_week_old_does_not_change_the_scale(self) -> None:
        a = lane("A", "running", started="2026-12-11T09:00:00-05:00")
        old = lane("weekly", "running", started="2026-12-04T09:00:00-05:00")
        plain = self.scale([self.proj("p", a)])
        both = self.scale([self.proj("p", a), self.proj("dependabot", old)])
        self.assertEqual(plain, both)

    def test_moving_back_reaches_earlier_bars_and_stops_at_the_earliest(self) -> None:
        old = lane("O", "running", started="2026-12-10T09:00:00-05:00")
        p = [self.proj("p", old)]
        got = self.scale(p, 12)
        self.assertEqual(got["off"], 12 * 3600e3)
        far = self.scale(p, 500)
        self.assertEqual(far["off"], far["max"])
        early = datetime(2026, 12, 10, 9, 0, tzinfo=TZ).timestamp() * 1000
        self.assertLessEqual(far["x0"], early)
        self.assertGreater(far["x0"], early - 3600e3)

    def test_the_control_stops_at_now(self) -> None:
        old = lane("O", "running", started="2026-12-10T09:00:00-05:00")
        got = self.scale([self.proj("p", old)], -5)
        self.assertEqual(got["off"], 0)
        self.assertEqual(got["x1"] - got["now"], 3600e3)

    def draw_disabled(self, started: str) -> dict[str, Any]:
        js = hartlib.root.REPO_ROOT / "factory/status/site/work/gantt.js"
        lanes = json.dumps([lane("A", "running", started=started)])
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({str(js)!r});"
            "const rng={},btn={},gsvg={},gwin={};"
            "const el={innerHTML:'',querySelector(q){return q=='input[type=range]'?rng:q=='.gwin'?gwin:gsvg},"
            "querySelectorAll(){return [btn]}};"
            f"const D={{built:'2026-12-11T15:00-05:00',projects:[{{id:'p',title:'p',status:'running',lanes:{lanes}}}]}};"
            "window.Gantt.draw(el,{},D);"
            "console.log(JSON.stringify({rng:rng.disabled,btn:btn.disabled}));"
        )
        return json.loads(run_node(probe))

    def test_slider_and_buttons_are_disabled_together_on_a_quiet_day(self) -> None:
        self.assertEqual(self.draw_disabled("2026-12-11T09:00:00-05:00"), {"rng": True, "btn": True})

    def test_slider_and_buttons_are_live_when_earlier_bars_exist(self) -> None:
        self.assertEqual(self.draw_disabled("2026-12-10T09:00:00-05:00"), {"rng": False, "btn": False})


if __name__ == "__main__":
    unittest.main()
