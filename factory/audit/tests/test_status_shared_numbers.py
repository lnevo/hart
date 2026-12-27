# why: /status/ and /admin/super/ show the numbers work.json holds (wiki/projects/rerail.md, W3c-2); made-up data only
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOME = ROOT / "factory/status/site/index.html"
WORK = ROOT / "factory/status/site/work/index.html"
SUPER = ROOT / "www/admin/super/index.html"
WIRE = ROOT / "www/admin/admin-wire.js"


def fn(page: Path, name: str) -> str:
    """One top-level function of a page's script, to its closing brace at the left margin or its own line's end."""
    text = page.read_text(encoding="utf-8")
    start = text.index(f"function {name}(")
    line = text[start : text.index("\n", start)]
    opened = line.count("{") - line.count("}")
    return line if opened == 0 else text[start : text.index("\n}\n", start) + 2]


def node(script: str) -> Any:
    env = {**os.environ, "TZ": "America/New_York"}
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, env=env)
    return json.loads(done.stdout)


NOW = "2026-12-27T12:00:00-05:00"
TOMORROW = "2026-12-28T09:00:00-05:00"
LONG_PAST = "2026-12-26T23:00:00-05:00"  # 13 h before NOW: an HH:MM alone reads as tonight's


def row(lane: str, eta_at: str = "") -> dict[str, Any]:
    return {"project": "p", "lane": lane, "title": lane, "state": "running", "eta": eta_at[11:16], "eta_at": eta_at}


@unittest.skipUnless(shutil.which("node"), "node not installed")
class NextUp(unittest.TestCase):
    def draw(self, up_next: list[dict[str, Any]] | None) -> dict[str, str]:
        work: dict[str, Any] = {"projects": [{"id": "p", "title": "Made up", "status": "running", "lanes": []}]}
        if up_next is not None:
            work["up_next"] = up_next
        text = HOME.read_text(encoding="utf-8")
        start = text.index("// Next up")
        code = text[start : text.index("function grades(")]
        return node(
            "const el={innerHTML:'',className:''},$=()=>el,esc=String,ms=Date.parse;"
            + code
            + f"nextUp({json.dumps(work)},Date.parse('{NOW}'));console.log(JSON.stringify(el))"
        )

    def test_rows_are_up_nexts_in_date_order_and_another_day_is_named(self) -> None:
        got = self.draw([row("later", TOMORROW), row("old", LONG_PAST), row("none")])
        self.assertIn("Next up · 2 planned · 1 overdue · 1 with no ETA", got["innerHTML"])
        self.assertEqual(got["className"], "g wide warn")
        self.assertIn(">old 26 Dec 23:00</text>", got["innerHTML"])
        self.assertIn(">later 28 Dec 09:00</text>", got["innerHTML"])
        self.assertLess(got["innerHTML"].index(">old 26"), got["innerHTML"].index(">later 28"))
        self.assertNotIn(">none", got["innerHTML"])

    def test_todays_eta_has_no_day(self) -> None:
        self.assertIn(">a 14:00</text>", self.draw([row("a", "2026-12-27T14:00:00-05:00")])["innerHTML"])

    def test_a_label_at_the_right_edge_stays_inside(self) -> None:
        got = self.draw([row("a-long-lane-name", TOMORROW)])["innerHTML"]
        x = float(got.split('class="ax" style=')[0].rsplit('<text x="', 1)[1].split('"')[0])
        self.assertLessEqual(x + len("a-long-lane-name 28 Dec 09:00") * 6.4, 440)

    def test_the_axis_stops_12_hours_back_and_24_ahead(self) -> None:
        overdue = "2026-12-22T12:00:00-05:00"  # 5 days before NOW
        far = "2027-01-01T12:00:00-05:00"  # 5 days after NOW
        got = self.draw([row("old", overdue), row("far", far)])["innerHTML"]
        self.assertIn("Next up · 2 planned · 1 overdue", got)
        self.assertEqual([p.split('"')[0] for p in got.split('<circle cx="')[1:]], ["14", "426"])
        now_x = float(got.split('stroke-dasharray="3 3"')[0].rsplit('x1="', 1)[1].split('"')[0])
        self.assertAlmostEqual(now_x, 14 + 12 / 36 * 412)
        self.assertIn(">old 22 Dec 12:00</text>", got)
        self.assertIn(">far 1 Jan 12:00</text>", got)

    def test_rows_with_no_eta_show_the_heading_alone(self) -> None:
        got = self.draw([row("a"), row("b")])
        self.assertEqual(got["innerHTML"], '<span class="k">Next up · 2 with no ETA</span>')

    def test_no_rows_say_no_open_lanes(self) -> None:
        empties: tuple[list[dict[str, Any]] | None, ...] = ([], None)
        for up_next in empties:
            got = self.draw(up_next)
            self.assertIn(">No open lanes.</span>", got["innerHTML"])
            self.assertEqual(got["className"], "g wide")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class SuperEtas(unittest.TestCase):
    def run_js(self, body: str) -> Any:
        names = ("hartLaneInstant", "hartEtaLabel", "hartOverdue", "hartOverdueCount", "hartSoonest")
        code = "".join(fn(SUPER if n.startswith(("hartOverdue", "hartSoonest")) else WIRE, n) + "\n" for n in names)
        return node(code + f"const now=Date.parse('{NOW}');" + body)

    def soonest(self, *lanes: dict[str, Any]) -> Any:
        return self.run_js(f"console.log(JSON.stringify(hartSoonest({json.dumps({'lanes': list(lanes)})},now)))")

    def test_an_eta_13_hours_ago_is_overdue_and_names_its_day(self) -> None:
        old = {"status": "running", "eta": "23:00", "eta_at": LONG_PAST}
        new = {"status": "running", "eta": "09:00", "eta_at": TOMORROW}
        self.assertEqual(self.soonest(new, old), {"overdue": True, "eta": "26 Dec 23:00"})

    def test_an_eta_tomorrow_is_not_overdue_and_sorts_by_its_date(self) -> None:
        tomorrow = {"status": "running", "eta": "09:00", "eta_at": TOMORROW}
        tonight = {"status": "running", "eta": "23:00", "eta_at": "2026-12-27T23:00:00-05:00"}
        self.assertEqual(self.soonest(tomorrow), {"overdue": False, "eta": "28 Dec 09:00"})
        self.assertEqual(self.soonest(tomorrow, tonight), {"overdue": False, "eta": "23:00"})

    def test_a_lane_with_no_eta_at_has_no_eta(self) -> None:
        bare = {"status": "running", "eta": "08:00", "eta_at": ""}
        self.assertEqual(self.soonest(bare), {"overdue": False, "eta": ""})
        projects = json.dumps([{"lanes": [bare]}])
        self.assertEqual(self.run_js(f"console.log(hartOverdueCount({projects},now))"), 0)

    def test_every_painter_shows_the_day_from_eta_at(self) -> None:
        lanes = [
            {"id": "a", "status": "running", "eta": "09:00", "eta_at": TOMORROW},
            {"id": "b", "status": "running", "eta": "08:00", "eta_at": ""},
            {"id": "gone", "status": "merged", "eta": "", "eta_at": ""},
        ]
        rows = [row("a", TOMORROW), {**row("b"), "eta": "08:00"}]
        stubs = """
const out={},el=(t,text,a)=>{const n={text:text||'',kids:[],append(...k){this.kids.push(...k)},setAttribute(){},
  replaceChildren(...k){this.kids=k},classList:{add(){},remove(){}}};return n};
const hartEl=el,hqH=(t,a,...k)=>{const n=el(t);n.kids=k;return n};
const boxes={},document={getElementById:i=>boxes[i]=boxes[i]||el('div'),createElement:t=>el(t)};
const all=n=>typeof n==='string'?n:[n&&n.text,n&&n.textContent,...((n&&n.kids)||[]).map(all)].join(' ');
const hartField=(o,k)=>o[k]||'',hartShownPercent=()=>null,hartLaneWords=()=>'';
const window={HartFilters:{compare:()=>()=>0,stateOf:s=>s,projects:(w)=>w.projects}};
const filter={projects(){},count(){},choice:()=>({project:'all',state:'all',sort:'eta'})};
const hartUpFilter=filter,hqLanesFilter=filter,hqLaneBar=()=>'',hqLaneScale=()=>'',hqLaneWords=()=>'',hqCap=s=>s,HQ_NR='nr',hqNote=t=>t;
let cells=[];const hqTable=(h,r)=>{cells=r;return el('table')},hqLanesTable=el('div');
"""
        project = {"id": "p", "title": "P", "lanes": lanes}
        got = self.run_js(
            stubs
            + f"const hartNextState={{running:[{json.dumps(project)}],now,built:'',work:{{up_next:{json.dumps(rows)}}}}};"
            + "const hqLanes={projects:hartNextState.running,now};"
            + "".join(
                fn(WIRE, n) + "\n"
                for n in (
                    "hartLateText",
                    "hartStartText",
                    "hartRowLane",
                    "hartText",
                    "hartState",
                    "hartWho",
                    "hartRowState",
                )
            )
            + "".join(
                fn(SUPER, n) + "\n"
                for n in ("hartProjectDue", "hartPaintUpNext", "hartNextRow", "hartActiveRow", "hqPaintLanes")
            )
            + "hartPaintUpNext();hqPaintLanes();"
            + "console.log(JSON.stringify({up:all(boxes['upnext-rows']),next:all(hartNextRow(hartNextState.running[0],now,'')),merged:all(hartNextRow(hartNextState.running[0],now,'','merged')),"
            + "active:all(hartActiveRow(hartNextState.running[0],now,'')),"
            + "odd:all(hartNextRow({id:'q',lanes:[null]},now,'')),none:all(hartNextRow({id:'r'},now,'')),lanes:cells.map(c=>c[7])}))"
        )
        self.assertIn("28 Dec 09:00 · running", got["up"])
        self.assertIn("no ETA · running", got["up"])
        self.assertNotIn("08:00", got["up"])
        self.assertIn("a · running · 28 Dec 09:00", got["next"])
        self.assertIn("Missing eta", got["next"])
        self.assertIn("Missing lane", got["odd"])
        self.assertIn("Missing lanes", got["none"])
        self.assertNotIn("gone", got["next"])
        self.assertIn("gone", got["merged"])
        self.assertIn("28 Dec 09:00", got["active"])
        self.assertEqual(got["lanes"], ["28 Dec 09:00", "—"])


@unittest.skipUnless(shutil.which("node"), "node not installed")
class SuperNumbers(unittest.TestCase):
    def office(self, **more: Any) -> dict[str, str]:
        work = {"built": NOW, "samples": [{"sessions": 9, "subagents": 2}], "sessions": [{}, {}, {}]} | more
        work = {k: v for k, v in work.items() if v is not None}
        return node(
            "const boxes={'ribbon-prs':{textContent:'as painted'}},"
            "el={querySelector:()=>null,replaceChildren(){},append(){}},"
            "document={getElementById:i=>boxes[i]=boxes[i]||{...el}},HQ_NR='not recorded',hqLanesHost=el;let hqLanes;"
            "const hqClearSampleHeadings=()=>{},hqFill=()=>{},hqH=()=>el,hqNote=hqH,hqTable=hqH,hqChart=hqH,"
            "hqEventRows=hqH,hqMacPts=hqH,hqWinPts=hqH,hqCountPts=hqH,hqWhen=String,hqPaintLanes=()=>{};"
            + fn(SUPER, "hqPaintOffice")
            + f"hqPaintOffice({{ok:true,data:{json.dumps(work)}}},null);"
            + "console.log(JSON.stringify({claude:boxes['hl-claude'].textContent,prs:boxes['ribbon-prs'].textContent}))"
        )

    def test_the_sessions_number_is_work_sessions(self) -> None:
        self.assertEqual(self.office()["claude"], "3 sessions · 2 subagents")

    def test_missing_sessions_are_not_recorded(self) -> None:
        self.assertEqual(self.office(sessions=None)["claude"], "not recorded sessions · 2 subagents")

    def test_an_unread_github_keeps_the_ribbons_words(self) -> None:
        self.assertEqual(self.office(github=False, open_prs=[])["prs"], "as painted")
        self.assertEqual(self.office(open_prs=[])["prs"], "0 open PRs")

    def test_the_next_up_heading_names_next_eta(self) -> None:
        names = ("hartPaintSuperWork",)
        got = node(
            "const boxes={},el={append(){},replaceChildren(){},firstChild:{append(){}}},"
            "document={getElementById:i=>boxes[i]=boxes[i]||{...el},createElement:()=>el};"
            "let hartNextState;const hartEl=()=>el,hartSet=()=>{},hartRunning=()=>[],hartEmpty=()=>el,"
            "hartMergedToday=String,hartNword=(n,a)=>n+' '+a,hartLaneTotal=()=>0,hartHandoffs=()=>0,"
            "hartPaintNext=()=>{},hartPaintUpNext=()=>{},hartOverdueCount=()=>0;"
            + "".join(fn(WIRE, n) + "\n" for n in ("hartLaneInstant", "hartEtaLabel"))
            + "".join(fn(SUPER, n) + "\n" for n in names)
            + f"hartPaintSuperWork({{ok:true,data:{{}}}},{{ok:true,data:{{next_eta:'{TOMORROW}'}}}},Date.parse('{NOW}'));"
            + "console.log(JSON.stringify(boxes['next-heading'].textContent))"
        )
        self.assertEqual(got, "Next up · 0 overdue · 28 Dec 09:00")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class WorkNumbers(unittest.TestCase):
    def draw(self, **more: Any) -> dict[str, str]:
        data = {
            "projects": [],
            "open_prs": [{"number": 7, "title": "old open row", "at": NOW, "checks": "pass"}],
            "merged": [{"number": 5, "title": "merged row", "at": NOW}],
            "unowned": [],
            "deploys": [],
            "samples": [{"sessions": 9, "subagents": 2, "mac_load1": 4, "mac_cpus": 8}],
            "sessions": [{}, {}, {}],
            "github": True,
            "built": NOW,
        } | more
        data = {k: v for k, v in data.items() if v is not None}
        return node(
            "const boxes={},$=s=>boxes[s]=boxes[s]||{innerHTML:''},esc=String,short=String,hm=String,ms=Date.parse,"
            "prLink=n=>'#'+n,pill=s=>s,ago=String,mergedToday=()=>['0','PRs'],ctxAvg=()=>'',REPO='r',MERGED_SHOWN=5,"
            "Portal={out:()=>''};"
            + fn(WORK, "tiles")
            + "\n"
            + fn(WORK, "prs")
            + f"const D={json.dumps(data)};tiles(D);prs(D);"
            + "console.log(JSON.stringify({tiles:boxes['#tiles'].innerHTML,note:boxes['#prnote'].innerHTML,"
            + "table:boxes['#prtable'].innerHTML}))"
        )

    def test_claude_now_counts_work_sessions(self) -> None:
        got = self.draw()["tiles"]
        self.assertIn('<div class="v mono">3<small>sessions</small>', got)
        self.assertIn("2 subagents · Mac load 50%", got)

    def test_a_missing_sessions_field_is_a_dash(self) -> None:
        self.assertIn('<div class="v mono">—<small>sessions</small>', self.draw(sessions=None)["tiles"])

    def test_an_unread_github_shows_no_old_count_or_open_row(self) -> None:
        got = self.draw(github=False)
        self.assertIn(
            '<div class="v mono">—<small></small></div><span class="sub">Could not read open PRs', got["tiles"]
        )
        self.assertNotIn("#7", got["tiles"])
        self.assertIn("Could not read open PRs", got["note"])
        self.assertNotIn("1 open", got["note"])
        self.assertNotIn("old open row", got["table"])
        self.assertIn("merged row", got["table"])

    def test_a_read_github_shows_the_count_and_rows(self) -> None:
        got = self.draw()
        self.assertIn("1 open", got["note"])
        self.assertIn("old open row", got["table"])


if __name__ == "__main__":
    unittest.main()
