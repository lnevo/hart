#!/usr/bin/env python3
"""Publish the speed-match runs on the Pi as files JMRI's web server serves. Python 3 standard
library only; runs on the Pi as the user service hart-speedmatch-live.

    publish_live.py [--out ~/JMRI_UserFiles/web/speedmatch/live] [--interval 1.5]
    publish_live.py --once            one pass, then exit (tests, a manual check)
    publish_live.py --build-page DIR  write the page itself (index.html, app.js, style.css, photos)

Every interval it reads the newest run logs in the Pi's /tmp the way the Mac dashboard does
(dashsources.SshSource, with the same ls, stat and tail commands run locally instead of over
ssh), feeds them through dashstate, and writes index.json and runs/<id>.json in the shape
export_site_runs.py writes for the website (run_view, shared). The page at /web/speedmatch/ is
the dashboard's own client in its recorded mode, re-reading those files every 1.5 s. Files are
written under a temporary name and renamed, so the page never reads half a file. Nothing here
writes anywhere but --out, and it never touches JMRI, the layout or MQTT.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from collections.abc import Callable

HERE = Path(__file__).resolve().parent
# why: run as a script, its own folder is first on sys.path; tests and importers put dashboard/ there themselves
import dashsources as sources  # noqa: E402
import dashstate as state  # noqa: E402
import export_site_runs as ex  # noqa: E402

DEFAULT_OUT = Path.home() / "JMRI_UserFiles" / "web" / "speedmatch" / "live"
POLL_MS = 1500
REFRESH_S = 5.0  # republish an unfinished run this often even if its log is quiet (stale, countdowns)
# where the Pi bundle puts the CSV: data/ beside scripts/ (the repo has it three folders up too, in jmri/layouts/hart)
REF_IN_BUNDLE = Path(os.path.normpath(HERE / ".." / ".." / ".." / "data" / "speed_by_step_2026-11-08.csv"))
ROSTER = sources.REPO / "jmri" / "resources" / "roster"  # the repo's roster photos


class PageError(Exception):  # why: build_page raises it; main turns it into the exit message
    pass


def local_fetch(cmd: str, timeout: float = 10) -> bytes:
    """The SshSource fetch, run on this machine: the commands are ls, stat and tail on /tmp."""
    p = subprocess.run(["bash", "-c", cmd], capture_output=True, timeout=timeout)
    if p.returncode != 0:
        raise OSError((p.stderr or b"command failed").decode("utf-8", "replace").strip()[:200])
    return p.stdout


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_lines(path: str | Path) -> list[str]:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


class Publisher:
    def __init__(
        self,
        out: str | Path,
        fetch: Callable[[str], bytes] = local_fetch,
        read: Callable[[str], list[str]] = read_lines,
    ) -> None:
        self.out = Path(out)
        self.src = sources.SshSource(fetch)
        self.store = state.Store()
        self.read = read
        if REF_IN_BUNDLE.is_file():  # on the Pi the repo is not there; the bundle carries the CSV
            sources.REF_CSV = REF_IN_BUNDLE
        self.reference = sources.reference_curves()
        self.seen: tuple[Any, ...] | None = None  # (path, bytes) of every run last written
        self.last_msg = None

    def once(self) -> int | None:
        """One poll. Rewrites the files only when a log grew, a run appeared or one went away.
        Returns the number of runs published, or None when nothing changed."""
        ok, msg = self.src.poll(self.store)
        if not ok:
            if msg != self.last_msg:  # once per kind of failure, not every poll
                print("publish_live: %s" % msg, file=sys.stderr)
            self.last_msg = msg
            return None
        if self.last_msg:
            print("publish_live: reading the logs again", file=sys.stderr)
        self.last_msg = None
        listed = set(self.src.listed)
        for rid in [r for r in self.store.runs if r not in listed]:  # gone from /tmp or aged out
            self.store.drop(rid)
            self.src.offsets.pop(rid, None)
            self.src.carry.pop(rid, None)
        rids = [rid for rid in self.store.runs if state.kind_of_log(Path(rid).name) in ex.PUBLISH]
        running = any(self.store.runs[r].t_end is None for r in rids)
        tick = int(time.time() // REFRESH_S) if running else None
        seen = (tuple(sorted((rid, self.src.offsets.get(rid, 0)) for rid in rids)), tick)
        if seen == self.seen:
            return None
        (self.out / "runs").mkdir(parents=True, exist_ok=True)
        index, files = [], set()
        for rid in rids:
            run = self.store.runs[rid]
            if run.t_last is None and run.t0 is None:
                continue  # nothing readable yet
            lines = self.read(rid) if run.kind == "stoptest" else []
            moment = ex.Moment(None if run.t_end else time.time(), "live")
            snap, entry = ex.run_view(self.store, ex.RunLog(rid, lines), self.reference, None, moment)
            write_atomic(self.out / entry["file"], json.dumps(snap, separators=(",", ":"), sort_keys=True) + "\n")
            files.add(Path(entry["file"]).name)
            index.append(entry)
        index.sort(key=lambda r: (-(r["start"] or 0), r["id"]))
        write_atomic(self.out / "index.json", json.dumps({"runs": index}, indent=1, sort_keys=True) + "\n")
        for f in (self.out / "runs").glob("*.json"):  # runs whose log is gone (a reboot clears /tmp)
            if f.name not in files:
                f.unlink()
        self.seen = seen
        return len(index)


def build_page(dest: str | Path) -> Path:
    """The Pi page: the live dashboard's index.html, set to read live/ every POLL_MS, plus
    app.js, style.css and the roster photos of the two locos."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    static = HERE / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    photos = {}
    for loco in ("2121", "2738"):
        jpg = ROSTER / (loco + ".jpg")
        if jpg.is_file():
            shutil.copy2(jpg, dest / jpg.name)
            photos[loco] = jpg.name
    cfg = '<script>window.SM_RECORDED = %s;</script>\n<script src="app.js"></script>' % json.dumps(
        {"base": "live/", "poll": POLL_MS, "photos": photos}
    )
    html, n = re.subn(r'<script src="app\.js"></script>', cfg, html)
    if n != 1:
        raise PageError("static/index.html: expected one app.js script tag")
    html = html.replace("<title>Speed-match live</title>", "<title>Speed-match live (Pi)</title>")
    (dest / "index.html").write_text(html, encoding="utf-8")
    for f in ("app.js", "style.css"):
        shutil.copy2(static / f, dest / f)
    return dest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="where index.json and runs/ go")
    ap.add_argument("--interval", type=float, default=POLL_MS / 1000.0, help="seconds between polls")
    ap.add_argument("--once", action="store_true", help="one poll, then exit")
    ap.add_argument("--build-page", metavar="DIR", help="write the page into DIR and exit")
    a = ap.parse_args(argv)
    if a.build_page:
        try:
            page = build_page(a.build_page)
        except PageError as e:
            raise SystemExit(str(e)) from e
        print("page written to %s" % page)
        return
    state.warm_caches()
    pub = Publisher(a.out)
    while True:
        try:
            n = pub.once()
            if a.once:
                print("published %s runs in %s" % (n if n is not None else 0, a.out))
                return
        except Exception as e:  # keep serving: the next poll starts again
            print("publish_live: %s: %s" % (e.__class__.__name__, e), file=sys.stderr)
            if a.once:
                raise
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
