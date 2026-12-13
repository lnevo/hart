"""The Pi publisher of live speed-match runs (publish_live.py), with a fake /tmp."""

from __future__ import annotations

import json
import re
import shlex
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

DASH = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/speedmatch/dashboard"
hartlib.root.use("jmri/layouts/hart/scripts/speedmatch/dashboard")
import publish_live as pl  # noqa: E402

T = 1794300000.0


def fake_fetch(folder):
    """Answer SshSource's list and tail commands from folder instead of the Pi's /tmp."""

    def fetch(cmd):
        if cmd.startswith('echo "@@NOW'):
            files = sorted(Path(folder).glob("*.log"), key=lambda p: -p.stat().st_mtime)
            out = ["@@NOW %d" % int(T + 100)] + ["@@FILE %s %d" % (p, p.stat().st_size) for p in files]
            return ("\n".join(out) + "\n").encode()
        m = re.fullmatch(r"tail -c \+(\d+) (.+)", cmd)
        if m:
            data = Path(shlex.split(m.group(2))[0]).read_bytes()
            return data[int(m.group(1)) - 1 :]
        raise AssertionError("unexpected command " + cmd)

    return fetch


STEPRUN = [
    "%.3f RUN loco=CSX 2738 direction=forward" % T,
    "%.3f CFG route=loop1 mode=distance steps=8,16 target_mm=6000 min_blocks=2 max_s=60 rel=0.03 warm_s=0 warm_step=48 cv3=26 cv4=24 mid=x"
    % T,
    "%.3f STEP 8" % (T + 1),
]


class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self.tmp.name) / "tmp"
        self.logs.mkdir()
        self.out = Path(self.tmp.name) / "web" / "live"

    def tearDown(self):
        self.tmp.cleanup()

    def pub(self):
        return pl.Publisher(self.out, fetch=fake_fetch(self.logs))

    def test_a_running_log_is_published_and_grows(self):
        log = self.logs / "steprun_CSX_2738_forward_20261113_120000.log"
        log.write_text("\n".join(STEPRUN) + "\n")
        p = self.pub()
        self.assertEqual(p.once(), 1)
        idx = json.loads((self.out / "index.json").read_text())["runs"]
        self.assertEqual(idx[0]["id"], "steprun_CSX_2738_forward_20261113_120000")
        self.assertIsNone(idx[0]["outcome"])  # no label on the Pi
        snap = json.loads((self.out / idx[0]["file"]).read_text())
        self.assertEqual(snap["mode"], "live")
        self.assertIsNone(snap["note"])
        self.assertIsNone(p.once())  # nothing new: no rewrite
        with open(log, "a") as fh:
            fh.write("%.3f STOP all steps complete\n%.3f END\n" % (T + 2, T + 2))
        self.assertEqual(p.once(), 1)
        snap = json.loads((self.out / idx[0]["file"]).read_text())
        run = next(r for r in snap["runs"] if r["id"].endswith(idx[0]["id"] + ".log"))
        self.assertEqual(run["status"], "done")

    def test_moveto_logs_are_not_published_and_gone_runs_are_removed(self):
        (self.logs / "moveto_CSX_2738_20261113_120000.log").write_text("%.3f GO x\n" % T)
        log = self.logs / "steprun_CSX_2738_forward_20261113_120000.log"
        log.write_text("\n".join(STEPRUN) + "\n")
        p = self.pub()
        p.once()
        self.assertEqual(
            [f.name for f in (self.out / "runs").glob("*.json")], ["steprun_CSX_2738_forward_20261113_120000.json"]
        )
        (self.out / "runs" / "stale_old_run.json").write_text("{}")
        log.unlink()  # the publisher sees it leave the listing and drops it itself
        p.once()
        self.assertEqual(list((self.out / "runs").glob("*.json")), [])
        self.assertEqual(json.loads((self.out / "index.json").read_text())["runs"], [])

    def test_a_quiet_unfinished_run_is_republished_every_refresh(self):
        (self.logs / "steprun_CSX_2738_forward_20261113_120000.log").write_text("\n".join(STEPRUN) + "\n")
        p = self.pub()
        now = [T + 10]
        real = pl.time.time
        pl.time.time = lambda: now[0]
        try:
            self.assertEqual(p.once(), 1)
            self.assertIsNone(p.once())  # same refresh window, nothing new
            now[0] += pl.REFRESH_S
            self.assertEqual(p.once(), 1)  # still running: republished for stale/countdowns
        finally:
            pl.time.time = real

    def test_a_failing_poll_is_logged_once(self):
        def bad(cmd):
            raise OSError("no tmp")

        p = pl.Publisher(self.out, fetch=bad)
        import io, contextlib

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            p.once()
            p.once()
            p.once()
        self.assertEqual(err.getvalue().count("no tmp"), 1)

    def test_each_run_shows_only_the_runs_up_to_it(self):
        # the picker must change the chart: an earlier run's view does not hold later runs
        (self.logs / "steprun_CSX_2738_forward_20261113_120000.log").write_text("\n".join(STEPRUN) + "\n")
        later = ["%.3f%s" % (float(l.split(" ", 1)[0]) + 50, " " + l.split(" ", 1)[1]) for l in STEPRUN]
        (self.logs / "steprun_CSX_2121_forward_20261113_120100.log").write_text(
            "\n".join(l.replace("CSX 2738", "CSX 2121") for l in later) + "\n"
        )
        (self.logs / "steprun_CSX_2738_reverse_20261113_120200.log").write_text("")  # just started, no line yet
        (self.logs / "moveto_CSX_2738_20261113_115900.log").write_text("%.3f GO x\n" % (T - 5))
        self.pub().once()

        def held(rid):
            snap = json.loads((self.out / "runs" / (rid + ".json")).read_text())
            return sorted(Path(r["id"]).name for r in snap["runs"])

        self.assertEqual(
            held("steprun_CSX_2738_forward_20261113_120000"), ["steprun_CSX_2738_forward_20261113_120000.log"]
        )
        self.assertEqual(len(held("steprun_CSX_2121_forward_20261113_120100")), 2)

    def test_no_temporary_files_are_left(self):
        (self.logs / "steprun_CSX_2738_forward_20261113_120000.log").write_text("\n".join(STEPRUN) + "\n")
        self.pub().once()
        self.assertEqual(list(self.out.rglob("*.tmp")), [])


class Page(unittest.TestCase):
    def test_the_pi_page_reads_live_files_every_poll(self):
        with tempfile.TemporaryDirectory() as d:
            pl.build_page(d)
            html = (Path(d) / "index.html").read_text()
            m = re.search(r"window\.SM_RECORDED = (\{.*?\});", html)
            self.assertTrue(m)
            cfg = json.loads(m.group(1))
            self.assertEqual((cfg["base"], cfg["poll"]), ("live/", pl.POLL_MS))
            self.assertLess(html.index("SM_RECORDED"), html.index('src="app.js"'))
            for f in ("app.js", "style.css"):
                self.assertTrue((Path(d) / f).is_file())
            for loco, name in cfg["photos"].items():
                self.assertTrue((Path(d) / name).is_file(), loco)

    def test_a_page_without_the_script_tag_stops_the_command_with_the_reason(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pl, "HERE", Path(d)):
            (Path(d) / "static").mkdir()
            (Path(d) / "static" / "index.html").write_text("<html></html>")
            with self.assertRaises(pl.PageError):
                pl.build_page(Path(d) / "out")
            with self.assertRaises(SystemExit) as ctx:
                pl.main(["--build-page", str(Path(d) / "out")])
            self.assertEqual(ctx.exception.code, "static/index.html: expected one app.js script tag")


if __name__ == "__main__":
    unittest.main()
