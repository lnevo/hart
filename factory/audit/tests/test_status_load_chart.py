from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class LoadChartTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_load_rows_put_both_hosts_on_percent_of_cores_and_the_tip_names_raw_load(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,f1:v=>(+v).toFixed(1),REPO:'',out:()=>''};"
            + js
            + ";const R=window.Work.loadRows([{at:'2026-12-11T10:00:00-05:00',mac_load1:4,mac_cpus:8,win_load1:2,win_cpus:4},"
            "{at:'2026-12-11T10:01:00-05:00',mac_load1:5,mac_cpus:8}]);"
            "console.log(JSON.stringify({R,tip:window.Work.loadTip(R,R[0])}))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((got["R"][0]["mac"], got["R"][0]["win"]), (50, 50))
        self.assertEqual((got["R"][1]["mac"], got["R"][1]["win"]), (63, None), "no win_cpus: no Windows point")
        self.assertIn("Mac <b>50%</b> (load 4.0 of 8)", got["tip"])
        self.assertIn("Windows <b>50%</b> (load 2.0 of 4)", got["tip"])

    def _run(self, body):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        pj = (ROOT / "factory/status/site/shared/portal.js").read_text()
        script = (
            "global.window={location:{pathname:'/work/',href:'http://x/work/'}};global.document={querySelector:()=>null,currentScript:{src:'http://x/shared/portal.js'}};"
            + pj
            + ";global.Portal=window.Portal;"
            + js
            + ";"
            + body
        )
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        return json.loads(res.stdout)

    SAMPLES = (
        "[{at:'2026-12-11T10:00:00-05:00',mac_load1:48,mac_cpus:8,win_load1:4.16,win_cpus:4},"
        "{at:'2026-12-11T10:30:00-05:00',mac_load1:4,mac_cpus:8,win_load1:2,win_cpus:4}]"
    )

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_tip_says_off_scale_only_above_the_cap(self):
        got = self._run(
            f"const R=window.Work.loadRows({self.SAMPLES});"
            "console.log(JSON.stringify({a:window.Work.loadTip(R,R[0]),b:window.Work.loadTip(R,R[1])}))"
        )
        self.assertIn("Mac <b>600%</b> (load 48.0 of 8), off scale", got["a"])
        self.assertIn("Windows <b>104%</b> (load 4.2 of 4)", got["a"])
        self.assertNotIn("(load 4.2 of 4), off scale", got["a"])
        self.assertNotIn("off scale", got["b"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_chart_caps_at_200_with_a_dashed_full_line_and_a_clip_mark(self):
        got = self._run(
            f"const R=window.Work.loadRows({self.SAMPLES});"
            "const el={clientWidth:600,innerHTML:'',querySelector:()=>({addEventListener(){},querySelector:()=>({addEventListener(){}})})};"
            "const x0=Date.parse('2026-12-11T09:00'),x1=Date.parse('2026-12-11T11:00');"
            "Portal.chart(el,{rows:R,x0,x1,unit:'%',top:window.Work.LOAD_TOP,mark:{at:100,label:'full'},kind:'line',"
            "series:[{key:'mac',color:'red',label:'Mac'},{key:'win',color:'blue',label:'Windows'}],tip:()=>''});"
            "console.log(JSON.stringify({svg:el.innerHTML}))"
        )["svg"]
        self.assertIn(">200</text>", got)
        self.assertNotIn(">600</text>", got)
        self.assertIn('class="mark"', got)
        self.assertIn(">full</text>", got)
        self.assertIn('class="clip"', got, "the 600% Mac point is marked as above the cap")


if __name__ == "__main__":
    unittest.main()


class BarsLineTest(unittest.TestCase):
    _run = LoadChartTest._run
    """The bars chart's `line` option: a second series on a right axis from 0 to 100."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_line_draws_a_right_axis_and_leaves_a_gap_for_a_null_day(self):
        got = self._run(
            "const el={clientWidth:700,innerHTML:'',querySelector:()=>({addEventListener(){},querySelector:()=>({addEventListener(){}})})};"
            "const D=864e5,x0=Date.parse('2026-12-01T00:00'),rows=[0,1,2].map(i=>({t:new Date(x0+i*D).toISOString(),clean:4,broken:1,pct:i==1?null:80}));"
            "Portal.chart(el,{rows,x0,x1:x0+3*D,unit:'merges',kind:'bars',step:D,series:[{key:'clean',color:'green'},{key:'broken',color:'red'}],"
            "line:{key:'pct',color:'blue',top:100,unit:'%'},tip:()=>''});"
            "console.log(JSON.stringify({svg:el.innerHTML}))"
        )["svg"]
        self.assertIn('style="fill:blue">100</text>', got)
        self.assertIn('style="fill:blue">50</text>', got)
        self.assertEqual(got.count('r="4" fill="blue"'), 2, "the null day has no point")
        self.assertEqual(got.count('stroke="blue" stroke-width="2.5"'), 1)
        self.assertEqual(
            got.split('stroke="blue" stroke-width="2.5"')[0].rsplit('<path d="', 1)[1].count("M"), 2, "two line pieces"
        )

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_labels_name_each_day_with_a_point_fade_the_bars_and_title_the_axis(self):
        got = self._run(
            "const el={clientWidth:700,innerHTML:'',querySelector:()=>({addEventListener(){},querySelector:()=>({addEventListener(){}})})};"
            "const D=864e5,x0=Date.parse('2026-12-01T00:00'),rows=[0,1,2].map(i=>({t:new Date(x0+i*D).toISOString(),clean:4,broken:1,pct:i==1?null:80+i}));"
            "Portal.chart(el,{rows,x0,x1:x0+3*D,unit:'merges',kind:'bars',step:D,series:[{key:'clean',color:'green'},{key:'broken',color:'red'}],"
            "line:{key:'pct',color:'blue',top:100,unit:'%',label:'Clean %',labels:true,fade:.6},tip:()=>''});"
            "console.log(JSON.stringify({svg:el.innerHTML}))"
        )["svg"]
        self.assertEqual(got.count('class="linelab"'), 2, "a label per day with a point, none for the null day")
        self.assertIn(">80%</text>", got)
        self.assertIn(">82%</text>", got)
        self.assertIn('fill-opacity="0.6"', got)
        self.assertIn(">Clean %</text>", got)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_without_the_options_bars_are_solid_and_unlabelled(self):
        got = self._run(
            "const el={clientWidth:700,innerHTML:'',querySelector:()=>({addEventListener(){},querySelector:()=>({addEventListener(){}})})};"
            "const D=864e5,x0=Date.parse('2026-12-01T00:00'),rows=[0,1].map(i=>({t:new Date(x0+i*D).toISOString(),clean:4,pct:80}));"
            "Portal.chart(el,{rows,x0,x1:x0+2*D,unit:'merges',kind:'bars',step:D,series:[{key:'clean',color:'green'}],"
            "line:{key:'pct',color:'blue'},tip:()=>''});console.log(JSON.stringify({svg:el.innerHTML}))"
        )["svg"]
        self.assertNotIn("fill-opacity", got)
        self.assertNotIn("linelab", got)
