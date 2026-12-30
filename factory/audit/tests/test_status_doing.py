# why: the Projects page's "Who is doing what" rows (factory/status/doing.py) leave private text out, and the page escapes every text; made-up text
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import doing  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def z(clock: str) -> str:
    return f"2026-12-29T{clock}:00Z"


class MacSessions(unittest.TestCase):
    def test_a_private_title_is_left_out(self) -> None:
        more = ("see /Volumes/Data/x", "fix /srv/www/x", "path $HOME/x", "box fe80::1", "a secret name")
        for title in ("fix /Users/x/y", "see ~/notes", "box 192.0.2.7", "mail a@b.c", "C:\\Users", *more):
            self.assertEqual(doing.plain(title, lambda text: "secret" in text), "", title)
        self.assertEqual(doing.plain("fix the Pi at 10.0.0.150", lambda _t: False), "fix the Pi at 10.0.0.150")
        self.assertEqual(doing.plain("ssh pi@10.0.0.150", lambda _t: False), "")
        self.assertEqual(doing.plain("www/home/ and factory/audit, 12:30", lambda _t: False)[:9], "www/home/")


HARNESS = """
const fs=require('fs'), vm=require('vm'), [page,data]=JSON.parse(fs.readFileSync(0,'utf8')), el={};
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const env={esc,when:t=>t,$:id=>el[id]??={},prLink:n=>`<a href="pr/${Number(n)}">#${Number(n)}</a>`,
  projectLink:p=>'p/'+p.id,Portal:{out:()=>''},Work:{contextGauge:()=>''}};
vm.runInNewContext(page+';doingTable(data)',{...env,data});
process.stdout.write(JSON.stringify([el['#sessions'].hidden,el['#sesstable']?.innerHTML??'']));
"""


class Page(unittest.TestCase):
    def draw(self, rows: list[dict[str, Any]]) -> tuple[bool, str]:
        text = (ROOT / "factory/status/site/work/index.html").read_text(encoding="utf-8")
        found = re.search(r"const DOING=.*?\n}\n", text, re.S)
        assert found
        data = {"projects": [{"id": "plan", "title": "Plan"}], "built": z("06:00"), "doing": rows}
        done = subprocess.run(
            ["node", "-e", HARNESS], input=json.dumps([found[0], data]), capture_output=True, text=True, check=True
        )
        hidden, table = json.loads(done.stdout)
        return hidden, table

    def test_every_text_is_escaped_and_a_second_job_gets_its_own_line(self) -> None:
        bad = "<img src=x onerror=1>"
        task = doing.Task(bad, bad, z("05:00"), True, bad, bad, [7])
        filled = doing.Row(bad, "mac", bad, z("05:00"), bad, [task, task], context=9, at=z("05:00"))
        filled.result, filled.projects = doing.Result(bad, bad, [8], z("05:00")), [bad, "plan"]
        hidden, table = self.draw(doing.as_json([filled, doing.Row("Lead", "mac", projects=[bad, "plan"])]))
        self.assertFalse(hidden)
        self.assertNotIn("<img", table)
        self.assertEqual(table.count("p/plan"), 2, "a session with a job keeps its project link")
        self.assertEqual((table.count("<tr>"), table.count('rowspan="2"'), table.count("pr/7")), (4, 4, 2))


if __name__ == "__main__":
    unittest.main()
