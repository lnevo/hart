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
import lane_table  # noqa: E402
import lane_waits  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
GANTT = str(hartlib.root.REPO_ROOT / "factory/status/site/work/gantt.js")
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


class GanttFile(unittest.TestCase):
    def test_the_file_is_where_the_tests_load_it(self) -> None:
        self.assertTrue(Path(GANTT).is_file())
        self.assertTrue(GANTT.endswith("factory/status/site/work/gantt.js"))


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
        self.assertEqual(lane_table.lane_whats(PAGE)["H1"], "second")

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

    def test_compact_merged_today_is_the_lanes_work_json_names(self) -> None:
        lanes = [lane(i, "merged", updated="2026-12-11T12:00:00-05:00") for i in ("H0", "H1")]
        data = {"projects": [{"id": "p", "status": "running", "lanes": lanes, "merged_today": ["H1"]}]}
        got = run_node(
            "global.window=global;global.Portal={ms:Date.parse,esc:String};"
            f"require({json.dumps(GANTT)});"
            f"console.log(Gantt.rows({json.dumps(data)},Date.parse('{NOW.isoformat()}'),true).find(r=>r.t==='sum').m.n)"
        )
        self.assertEqual(got.strip(), "1")

    def test_planned_lane_without_eta_is_drawn_at_its_planned_start(self) -> None:
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({GANTT!r});"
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
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({GANTT!r});"
            "const now=Date.parse('2026-12-11T15:00-05:00');"
            f"const D={{built:'2026-12-11T15:00-05:00',projects:{json.dumps(projects)}}};"
            f"const r=window.Gantt.scale(D,now,{back_h}*3600e3);"
            "console.log(JSON.stringify({x0:r.x0,x1:r.x1,max:r.max,fwd:r.fwd,off:r.off,now}));"
        )
        return json.loads(run_node(probe))

    @staticmethod
    def proj(pid: str, *lanes: dict[str, Any]) -> dict[str, Any]:
        return {"id": pid, "title": pid, "status": "running", "lanes": list(lanes)}

    def test_default_is_3_hours_with_now_1_hour_in(self) -> None:
        a = lane("A", "running", started="2026-12-11T14:30:00-05:00", eta_at="2026-12-11T16:00:00-05:00")
        got = self.scale([self.proj("p", a)])
        self.assertEqual(got["x1"] - got["x0"], 3 * 3600e3)
        self.assertEqual(got["now"] - got["x0"], 3600e3)
        self.assertEqual((got["max"], got["fwd"], got["off"]), (0, 0, 0))

    def test_now_sits_30_minutes_in_when_a_lane_eta_is_past_the_window(self) -> None:
        a = lane("A", "running", started="2026-12-11T14:30:00-05:00", eta_at="2026-12-11T18:30:00-05:00")
        got = self.scale([self.proj("p", a)])
        self.assertEqual(got["x1"] - got["x0"], 3 * 3600e3)
        self.assertEqual(got["now"] - got["x0"], 1800e3)
        self.assertGreater(got["fwd"], 0)

    def test_moving_forward_reaches_the_latest_bar_and_stops_there(self) -> None:
        a = lane("A", "running", started="2026-12-11T14:30:00-05:00", eta_at="2026-12-11T22:30:00-05:00")
        p = [self.proj("p", a)]
        got = self.scale(p, -3)
        self.assertEqual(got["off"], -3 * 3600e3)
        far = self.scale(p, -500)
        self.assertEqual(far["off"], -far["fwd"])
        late = datetime(2026, 12, 11, 22, 30, tzinfo=TZ).timestamp() * 1000
        self.assertGreaterEqual(far["x1"], late)
        self.assertLess(far["x1"], late + 3 * 3600e3)

    def test_dependabot_bar_a_week_old_does_not_change_the_scale(self) -> None:
        a = lane("A", "running", started="2026-12-11T14:30:00-05:00")
        old = lane("weekly", "running", started="2026-12-04T09:00:00-05:00")
        plain = self.scale([self.proj("p", a)])
        both = self.scale([self.proj("p", a), self.proj("dependabot", old)])
        self.assertEqual(plain, both)
        wave = self.proj("dependabot-2026-12-04-1", old) | {"wave": "dependabot"}  # why: F31 names each wave
        self.assertEqual(plain, self.scale([self.proj("p", a), wave]))

    def test_moving_back_reaches_earlier_bars_and_stops_at_the_earliest(self) -> None:
        old = lane("O", "running", started="2026-12-10T09:00:00-05:00")
        p = [self.proj("p", old)]
        got = self.scale(p, 3)
        self.assertEqual(got["off"], 3 * 3600e3)
        far = self.scale(p, 500)
        self.assertEqual(far["off"], far["max"])
        early = datetime(2026, 12, 10, 9, 0, tzinfo=TZ).timestamp() * 1000
        self.assertLessEqual(far["x0"], early)
        self.assertGreater(far["x0"], early - 3 * 3600e3)

    def draw_disabled(self, started: str, eta: str = "") -> dict[str, Any]:
        lanes = json.dumps([lane("A", "running", started=started, eta_at=eta)])
        probe = (
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({GANTT!r});"
            "const rng={},o={},n={},w={},gwin={},gsvg={};"
            "const el={innerHTML:'',querySelector(q){return q=='input[type=range]'?rng:q=='.gwin'?gwin:"
            "q=='[data-g=older]'?o:q=='[data-g=newer]'?n:q=='[data-g=now]'?w:gsvg},"
            "querySelectorAll(){return []}};"
            f"const D={{built:'2026-12-11T15:00-05:00',projects:[{{id:'p',title:'p',status:'running',lanes:{lanes}}}]}};"
            "window.Gantt.draw(el,{},D);"
            "console.log(JSON.stringify({rng:rng.disabled,older:o.disabled,newer:n.disabled,now:w.disabled,win:gwin.textContent}));"
        )
        return json.loads(run_node(probe))

    def test_everything_is_disabled_on_a_quiet_day(self) -> None:
        got = self.draw_disabled("2026-12-11T14:30:00-05:00")
        self.assertEqual({k: v for k, v in got.items() if k != "win"}, dict(rng=True, older=True, newer=True, now=True))
        self.assertTrue(got["win"].endswith("(now)"))

    def test_range_and_earlier_are_live_when_earlier_bars_exist(self) -> None:
        got = self.draw_disabled("2026-12-10T09:00:00-05:00")
        self.assertEqual((got["rng"], got["older"], got["newer"], got["now"]), (False, False, True, True))

    def test_range_and_later_are_live_when_a_bar_ends_after_the_window(self) -> None:
        got = self.draw_disabled("2026-12-11T14:30:00-05:00", "2026-12-11T22:30:00-05:00")
        self.assertEqual((got["rng"], got["older"], got["newer"]), (False, True, False))


class Words(unittest.TestCase):
    def svg(self, **kw: Any) -> str:
        lanes = json.dumps([lane("A", "blocked", **kw)])
        return run_node(
            "global.window={};global.Portal={esc:s=>s,ms:s=>Date.parse(s)};"
            f"require({GANTT!r});"
            "const n={},el={innerHTML:'',querySelector(){return n},querySelectorAll(){return []}};"
            f"const D={{built:'2026-12-11T15:00-05:00',projects:[{{id:'p',title:'p',status:'running',lanes:{lanes}}}]}};"
            "window.Gantt.draw(el,{},D);console.log(n.innerHTML)"
        )

    def test_the_status_column_takes_the_data_state(self) -> None:
        self.assertIn(">blocked</text>", self.svg(state="blocked"))
        self.assertIn(">waiting</text>", self.svg())  # data without `state`

    def test_an_eta_on_another_day_names_it(self) -> None:
        self.assertIn(">12 Dec ", self.svg(eta_at="2026-12-12T12:00:00-05:00"))


if __name__ == "__main__":
    unittest.main()
