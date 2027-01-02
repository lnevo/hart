"""Static export of recorded speed-match runs for the website."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

DASH = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/speedmatch/dashboard"
hartlib.root.use("jmri/layouts/hart/scripts/speedmatch/dashboard")
import export_site_runs as ex  # noqa: E402
import dashsources as sources  # noqa: E402
import dashstate as state  # noqa: E402

T = 1794300000.0


class StopTestView(unittest.TestCase):
    def test_seconds_after_the_command_and_rest_block(self):
        lines = [
            "%.3f STOPTEST loco=CSX 2738 direction=forward step=96 trigger=BS K-1" % T,
            "%.3f SENS BS K-2 ACTIVE" % (T + 3),
            "%.3f STOPCMD trigger BS K-1" % (T + 10),
            "%.3f SENS BS K-1 ACTIVE" % (T + 10),
            "%.3f SENS BS West Ext ACTIVE" % (T + 12.5),
            "%.3f STOP quiet" % (T + 20),
        ]
        v = ex.stoptest_view(lines, "stoptest_CSX_2738_forward_x.log")
        self.assertEqual((v["loco"], v["direction"], v["step"], v["trigger"]), ("CSX 2738", "forward", 96, "BS K-1"))
        self.assertEqual(v["rows"], [{"sensor": "BS K-1", "t_rel": 0.0}, {"sensor": "BS West Ext", "t_rel": 2.5}])
        self.assertEqual(v["rest"], "BS West Ext")
        self.assertTrue(v["started"])

    def test_log_that_never_started_takes_loco_from_the_name(self):
        v = ex.stoptest_view(["%.3f STOP guard already ACTIVE: BS X" % T], "stoptest_CSX_2121_reverse_1.log")
        self.assertEqual((v["loco"], v["direction"], v["started"]), ("CSX 2121", "reverse", False))


def labels(d, runs=None, skip=None):
    f = Path(d) / "labels.json"
    f.write_text(json.dumps({"runs": runs or {}, "skip": skip or {}}))
    return f


STEPRUN = (
    "\n".join(
        [
            "%.3f RUN loco=CSX 2121 direction=forward" % T,
            "%.3f CFG route=loop1 mode=distance steps=8 target_mm=6000 min_blocks=2 max_s=60 rel=0.03 warm_s=0 warm_step=48 cv3=26 cv4=24 mid=x"
            % T,
            "%.3f STEP 8" % (T + 1),
            "%.3f STOP all steps complete" % (T + 2),
            "%.3f END" % (T + 2),
        ]
    )
    + "\n"
)


class Export(unittest.TestCase):
    def test_unlabelled_log_stops_the_export(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "steprun_CSX_1_forward_20260101_000000.log").write_text(
                "%.3f RUN loco=1 direction=forward\n" % T
            )
            (Path(d) / "moveto_CSX_1_20260101_000000.log").write_text("%.3f x\n" % T)
            with self.assertRaises(ex.ExportError):
                ex.export(d, Path(d) / "out", labels(d))

    def test_moveto_logs_are_not_read(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "moveto_CSX_1_20260101_000000.log").write_text("%.3f x\n" % T)
            self.assertEqual(ex.read_published(d), [])

    def test_a_log_with_no_readable_line_is_named_and_leaves_the_output_as_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            (out / "runs").mkdir(parents=True)
            (out / "index.json").write_text('{"runs": []}')
            name = "steprun_CSX_2121_forward_20260101_000000.log"
            (Path(d) / name).write_text("not a log line\n")
            lab = labels(d, {name: {"level": "used", "headline": "Used", "text": "x"}})
            with self.assertRaises(ex.ExportError) as cm:
                ex.export(d, out, lab)
            self.assertIn(name, str(cm.exception))
            self.assertEqual((out / "index.json").read_text(), '{"runs": []}')
            self.assertFalse((Path(d) / "out.new").exists())

    def test_runs_of_other_sessions_are_kept(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            (out / "runs").mkdir(parents=True)
            (out / "runs" / "older.json").write_text("{}")
            (out / "index.json").write_text(
                json.dumps({"runs": [{"id": "older", "file": "runs/older.json", "start": 1.0}]})
            )
            logs = Path(d) / "logs"
            logs.mkdir()
            name = "steprun_CSX_2121_forward_20260101_000000.log"
            (logs / name).write_text(STEPRUN)
            skipped = "stoptest_CSX_2121_reverse_20260101_000100.log"
            (logs / skipped).write_text("%.3f STOP x\n" % T)
            lab = labels(d, {name: {"level": "used", "headline": "Used", "text": "x"}}, {skipped: "spoiled"})
            idx = ex.export(logs, out, lab)
            self.assertEqual([r["id"] for r in idx], [name[:-4], "older"])
            self.assertTrue((out / "runs" / "older.json").exists())
            self.assertTrue((out / "runs" / (name[:-4] + ".json")).exists())
            self.assertFalse((out / "runs" / (skipped[:-4] + ".json")).exists())

    def test_an_unknown_level_is_refused(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ex.ExportError):
            ex.load_labels(labels(d, {"a.log": {"level": "maybe", "headline": "", "text": ""}}))

    def test_main_stops_with_the_export_error_as_its_message(self):
        with tempfile.TemporaryDirectory() as d:
            name = "steprun_CSX_1_forward_20260101_000000.log"
            (Path(d) / name).write_text("%.3f RUN loco=1 direction=forward\n" % T)
            with self.assertRaises(SystemExit) as cm:
                ex.main([d, "--labels", str(labels(d)), "--out", str(Path(d) / "out")])
            self.assertEqual(str(cm.exception), "no label for: " + name)
            self.assertFalse((Path(d) / "out").exists())


class Replay(unittest.TestCase):
    def test_frames_rebuild_every_view_and_end_on_the_record(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / "logs"
            logs.mkdir()
            name = "steprun_CSX_2121_forward_20260101_000000.log"
            (logs / name).write_text(STEPRUN)
            out = Path(d) / "out"
            idx = ex.export(logs, out, labels(d, {name: {"level": "used", "headline": "Used", "text": "x"}}))
            self.assertEqual(idx[0]["frames"], "runs/%s.frames.json" % name[:-4])
            frames = json.loads((out / idx[0]["frames"]).read_text())["frames"]
            self.assertGreater(len(frames), 1)
            self.assertEqual([t for t, _ in frames], sorted(t for t, _ in frames))
            cur = frames[0][1]
            for _, f in frames[1:]:
                cur = ex.apply_frame(cur, f)
            snap = json.loads((out / idx[0]["file"]).read_text())
            self.assertEqual(cur, next(r for r in snap["runs"] if r["id"] == snap["focus"]))

    def test_every_frame_is_the_view_after_its_line(self):
        """Each rebuilt frame equals the run as the live page showed it then: frames are copies,
        so lists the run keeps growing (step rows, events) grow frame by frame."""
        state.warm_caches()
        rid, lines = sources.demo_logs()[0]
        frames = ex.frames_of(state.Store(), rid, lines, rid)
        want, store = [], state.Store()
        for i, ln in enumerate(lines):
            store.feed(rid, ln)
            p = state.parse_line(ln)
            if p is None or rid not in store.runs:
                continue
            v = json.loads(
                json.dumps(
                    next(
                        r
                        for r in store.snapshot(now=p[0], reachable=True, message=None, mode="recorded", focus=rid)[
                            "runs"
                        ]
                        if r["id"] == rid
                    )
                )
            )
            ex.fix_focus(v, store.runs[rid].kind, lines[: i + 1], rid, replay_now=p[0])
            if not want or want[-1][1] != v:  # a line that changes nothing makes no frame
                want.append((p[0], v))
        cur, rows = None, set()
        self.assertEqual(len(frames), len(want))
        for (t, f), (wt, wv) in zip(frames, want):
            cur = f if cur is None else ex.apply_frame(cur, f)
            self.assertEqual((t, cur), (wt, wv))
            rows.add(len(cur.get("step_rows") or []))
        self.assertGreater(len(rows), 2)  # readings fill in during a step

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_app_js_rebuilds_the_same_frames(self):
        state.warm_caches()
        rid, lines = sources.demo_logs()[0]
        frames = ex.frames_of(state.Store(), rid, lines, rid)
        py, cur = [], None
        for _, f in frames:
            cur = f if cur is None else ex.apply_frame(cur, f)
            py.append(cur)
        app = (DASH / "static" / "app.js").read_text()
        fn = re.search(r"^function applyFrame\(.*?^}$", app, re.S | re.M).group(0)
        js = (
            fn
            + """
const data = JSON.parse(require("fs").readFileSync(0, "utf8"));
let cur = null; const out = [];
for (const [, d] of data.frames) { cur = cur ? applyFrame(cur, d, data.events_shown) : d; out.push(cur); }
process.stdout.write(JSON.stringify(out));"""
        )
        r = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"events_shown": state.EVENTS_SHOWN, "frames": frames}),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(r.stdout), py)

    def test_diff_carries_block_and_event_changes(self):
        a = {
            "blocks": [{"name": "A", "current": True}, {"name": "B", "current": False}],
            "events": [{"t": i, "text": str(i)} for i in range(15)],
            "speed": 1,
            "eta": 5,
        }
        b = {
            "blocks": [{"name": "A", "current": False}, {"name": "B", "current": True}],
            "events": [{"t": i, "text": str(i)} for i in range(2, 17)],
            "speed": 2,
        }
        d = ex.diff_frame(a, b)
        self.assertEqual(d["blocks~"], {"0": {"current": False}, "1": {"current": True}})
        self.assertEqual(d["events+"], [{"t": 15, "text": "15"}, {"t": 16, "text": "16"}])
        self.assertEqual(d["-"], ["eta"])
        self.assertEqual(ex.apply_frame(a, d), b)
        self.assertEqual(ex.encode(a, a), {})


class SharedMarkup(unittest.TestCase):
    """The website page repeats the live page's panels; every id app.js looks up must be in both."""

    def test_every_id_app_js_uses_is_on_both_pages(self):
        app = (DASH / "static" / "app.js").read_text()
        ids = set(re.findall(r'\$\("([\w-]+)"\)', app))
        ids -= set(re.findall(r'if \(\$\("([\w-]+)"\)\)', app))  # guarded: only one page has it
        ids -= {i for i in ids if i == "replaybar" or i.startswith("rp-")}  # the replay bar app.js builds itself
        self.assertTrue(ids)
        repo = hartlib.root.REPO_ROOT
        for page in (
            DASH / "static" / "index.html",
            repo / "www" / "astro" / "src" / "pages" / "ai" / "speed-runs.astro",
        ):
            html = page.read_text()
            have = set(re.findall(r'id="([\w-]+)"', html))
            self.assertEqual(sorted(ids - have), [], page.name)


if __name__ == "__main__":
    unittest.main()
