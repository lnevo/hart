"""The Pi publisher of live speed-match runs (publish_live.py), with a fake /tmp."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/speedmatch/dashboard")
import publish_live as pl  # noqa: E402

T = 1794300000.0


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
        return pl.Publisher(self.out, self.logs)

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

    def test_only_the_runs_that_changed_are_written_again(self):
        now = pl.time.time()
        logs = {}
        for i, name in enumerate(
            ("steprun_CSX_2738_forward_a", "steprun_CSX_2738_reverse_b", "steprun_CSX_2121_forward_c")
        ):
            logs[name] = self.logs / (name + ".log")
            t = now - 90 + 30 * i
            lines = ["%.3f RUN loco=CSX 2738 direction=forward" % t, "%.3f STEP 8" % (t + 1)]
            logs[name].write_text("\n".join(lines + ["%.3f END" % (t + 2)] * (i < 2)) + "\n")
            os.utime(logs[name], (t, t))
        names, p, wrote = list(logs), self.pub(), []
        real = pl.write_atomic
        with (
            mock.patch.object(pl, "write_atomic", lambda path, text: (wrote.append(path.stem), real(path, text))),
            mock.patch.object(pl.time, "time", lambda: now),
        ):
            self.assertEqual(p.once(), 3)
            self.assertEqual(sorted(wrote), sorted([*names, "index"]))
            wrote.clear()
            self.assertIsNone(p.once())
            now += pl.REFRESH_S  # the running one alone is written again
            p.once()
            self.assertEqual(wrote, [names[2], "index"])
            wrote.clear()
            now += pl.state.STALE_S  # once more to say it is stale, then no more
            p.once()
            self.assertEqual(wrote, [names[2], "index"])
            snap = json.loads((self.out / "runs" / (names[2] + ".json")).read_text())
            self.assertTrue(next(r for r in snap["runs"] if r["id"] == str(logs[names[2]]))["stale"])
            now += pl.REFRESH_S
            self.assertIsNone(p.once())
            wrote.clear()
            logs[names[0]].unlink()  # the later runs' files showed it too
            self.assertEqual(p.once(), 2)
        self.assertEqual(sorted(wrote), sorted([*names[1:], "index"]))
        self.assertEqual({r["id"] for r in json.loads((self.out / "index.json").read_text())["runs"]}, set(names[1:]))
        self.assertEqual({f.stem for f in (self.out / "runs").glob("*.json")}, set(names[1:]))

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


if __name__ == "__main__":
    unittest.main()
