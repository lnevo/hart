#!/usr/bin/env hart-python

import json
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))


def at(hhmm: str) -> str:
    return datetime.fromisoformat(f"2026-11-30T{hhmm}:00").replace(tzinfo=TZ).isoformat()


class ProjectSamplesTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_page_thins_the_samples_of_the_span_and_keeps_every_windows_one(self):
        # why: 2026-12-09: a project page showed only Mac load; Windows comes every fifth minute and thinning dropped it
        minutes = [at(f"{11 + i // 60}:{i % 60:02d}") for i in range(180)]
        samples = [{"at": t, **({"win_load1": 1.0} if i % 5 == 1 else {})} for i, t in enumerate(minutes)]
        span = [round(work.ms(at(t)) * 1000) for t in ("12:00", "13:00")]
        js = (hartlib.root.REPO_ROOT / "factory/status/site/work/projects.js").read_text()
        calls = f"[{json.dumps(span)},[]].map(s=>window.Work.spanSamples({json.dumps(samples)},10,s))"
        script = f"global.window={{}};global.Portal={{ms:Date.parse}};{js};console.log(JSON.stringify({calls}))"
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
        got, none = json.loads(out)
        inside = [s for s in samples if at("12:00") <= s["at"] <= at("13:00")]
        self.assertEqual(got, [s for i, s in enumerate(inside) if i % 7 == 0 or "win_load1" in s])
        self.assertEqual((sum("win_load1" in s for s in got), len(got), none), (12, 19, []))

    def test_the_span_is_in_epoch_ms_and_the_shared_list_holds_each_sample_once(self):
        p = work.Project(
            "p",
            "P",
            "done",
            "wiki/projects/p.md",
            timeline=[{"at": at("12:00"), "kind": "note"}],
            ended=at("13:00"),
        )
        q = work.Project(
            "q", "Q", "done", "wiki/projects/q.md", timeline=[{"at": at("12:30"), "kind": "note"}], ended=at("14:00")
        )
        now = datetime(2026, 11, 30, 15, 0, tzinfo=TZ)
        span_p, span_q = work.samples_span(p, now), work.samples_span(q, now)
        self.assertEqual(
            span_p,
            [
                int(datetime.fromisoformat(at("12:00")).timestamp() * 1000),
                int(datetime.fromisoformat(at("13:00")).timestamp() * 1000),
            ],
        )
        self.assertEqual(work.samples_span(work.Project("e", "E", "done", "x"), now), [])
        samples = [{"at": at(f"{h:02d}:00"), "kind": "sample"} for h in range(10, 16)]
        got = work.spanned(samples, [span_p, span_q])
        self.assertEqual([s["at"] for s in got], [at(f"{h}:00") for h in (12, 13, 14)])

    def test_spanned_matches_the_scan_it_replaced_for_unordered_samples_and_overlapping_spans(self):
        samples = [{"at": at(f"{(i * 7) % 24:02d}:{(i * 13) % 60:02d}"), "kind": "sample"} for i in range(200)]
        spans = [
            [round(datetime.fromisoformat(at(a)).timestamp() * 1000) for a in pair]
            for pair in (("03:00", "09:30"), ("08:00", "12:00"), ("20:15", "20:15"))
        ]
        times = [round(work.ms(s["at"]) * 1000) for s in samples]
        scan = [s for s, t in zip(samples, times, strict=True) if any(a <= t <= z for a, z in spans)]
        self.assertEqual(work.spanned(samples, spans), scan)
        self.assertEqual(work.spanned(samples, []), [])


if __name__ == "__main__":
    unittest.main()
