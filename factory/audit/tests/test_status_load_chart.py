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


if __name__ == "__main__":
    unittest.main()
