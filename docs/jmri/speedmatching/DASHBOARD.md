# Speed-match live dashboard

Describes the read-only browser dashboard on the Mac that shows a speed-match run live, and how to start it.

A browser page for the Mac that shows a speed-match run while it happens on the layout:
which loco, which throttle step, how fast it is going, which block it is in, and how the
speed curve is filling in. It only reads. Nothing is sent to JMRI, the layout or MQTT, and
nothing is written on the Pi.

Code: [`jmri/layouts/hart/scripts/speedmatch/dashboard/`](../../../jmri/layouts/hart/scripts/speedmatch/dashboard/)
(Python 3 standard library and plain HTML, CSS and JS; no build step). Steps for running a
profile are in [`RUNBOOK.md`](RUNBOOK.md).

## Start it

```
python3 jmri/layouts/hart/scripts/speedmatch/dashboard/server.py
```

Open <http://127.0.0.1:8765/>. Every 1.5 seconds the server runs `ls`, `stat` and `tail`
over ssh on the Pi (host from `HART_PI_SSH`, default `pi`, the same as `drop_job.sh`) and
reads the new bytes of the newest `steprun_*.log`, `stoptest_*.log`, `pass_*.log` and
`preflight_*.log` in `/tmp`. If the Pi cannot be reached the page says "Pi not reachable,
retrying" and carries on when it comes back.

| Option | Meaning |
|---|---|
| `--host 0.0.0.0` | listen on the LAN, so a phone can open it (default 127.0.0.1) |
| `--port 8765` | port |
| `--pi NAME` | ssh host, overrides `HART_PI_SSH` |
| `--interval 1.5` | seconds between polls |

## Preview without the layout

```
python3 jmri/layouts/hart/scripts/speedmatch/dashboard/server.py --demo
python3 jmri/layouts/hart/scripts/speedmatch/dashboard/server.py --replay /tmp/sm/steprun_*.log --rate 20
```

`--demo` makes up logs in the shape the distance-mode runner writes: CSX 2121 and CSX 2738,
both directions, on loop1 with the default steps 8, 16, 24, 32, 48, 64, 96 and 126, a 60 s
warm-up at step 48 before each loco's first run only, the momentum settle time, and at the end
two Switch 13 passes (steps 24 and 48) on loop2. Speeds are the 2026-11-08 result scaled by
1.122 (the loop was 12% longer than first thought), block lengths come from
`data/block_lengths.csv`, with a little noise. The step end rule is the runner's own, so the
slowest steps end as `max` and show as not valid. `--replay` plays real logs back with their own timestamps sped up by `--rate`
(default 20). Gaps longer than two minutes of log time are shortened so logs recorded days
apart play straight through. Add `?theme=dark` or `?theme=light` to the address to force a theme;
the Theme button does the same.

## What each panel means

- **Top bar.** Live, replay or demo mode, and whether the Pi answers. A red or amber banner
  appears for `STOP`, `ERROR`, `ABORTED` and `NO GUARD`; it stays until the run is replaced.
- **Which run is shown.** The newest `RUN` by start time. An unfinished run with no new line for five minutes shows "No updates (stale)" and does not take focus; click a run in the list to look at another. `NO GUARD` is an amber notice ("No guard sensors on this run"); an error or abort keeps its red banner even if a `STOP` follows.
- **Hero.** The loco on the run (photo from `jmri/resources/roster`, model from the roster file),
  direction, route and status: warming up, settling, measuring, done, stopped or error with
  its reason. Throttle step out of 126 with a bar (ticks mark the steps of the run), live speed
  in mm/s and in HO scale mph (mm/s x 3.6 x 87 / 1609.34), elapsed time and a rough time left.
  The time left is the mean time of the steps done so far times the steps remaining, so it runs
  long early on, because the slow steps take the longest.
- **Step results.** A step that ends `settled` or `timed` is a measurement and goes on the
  curve. One that ends `max` (time ran out) or `stalled` is flagged and left off the curve, and
  a step with no reading (`n=0`) is a gap, never 0 mm/s. The flagged steps are listed above the
  chart. `EXTRA` (one more reading because the blocks spread too much) shows in the current-step
  panel.
- **Freeze.** After `FREEZE` the step takes no more blocks (late `BLOCK` and `SENS` lines are ignored) and the page says "step n done, computing" until `STEPDONE`.
- **Pass jobs.** A `pass_*` log shows a pass view in place of the step panel: the stretch
  from the `PATH` line (the sensors from the first to the last of the pass) (Switch 5 to Switch 15 for Switch 13) with the time
  each sensor lit after the pass started, the time across each block and the speed. The pass
  ends `passed`, or is flagged with its reason (`max`, `stalled`, `killed`, a guard). `wrong_way` gives a red banner, "pass went the wrong way, loco stopped".
- **Track.** The route's blocks in running order (reversed for a reverse run), width in
  proportion to length, with the name and length in inches. The block the loco last entered is
  outlined. Blocks crossed during the current step are tinted and show the measured mm/s.
  A hatched block has no known length.
- **Current step.** The block readings of the step being measured (length, time, mm/s), their
  sum, the average and the spread (standard deviation as a share of the mean), and the settle
  countdown before measuring starts. Logs from the older mode show their `READ` rows instead.
- **Speed curve.** mm/s against throttle step for the latest run of each loco and direction,
  points added as steps complete. One colour per loco, dashed for reverse. The faint dotted
  line is the 2026-11-08 result times 1.122. Hover for the values at a step; the Table button
  shows the same numbers as a table.
- **2738 against 2121.** Per step, 2738 as a percentage above or below 2121 for both forward
  and both reverse. Cells outside plus or minus 3% are shaded with an arrow.
- **Runs.** Every log seen, with loco, direction, steps done and status. Click one to look at it;
  "Follow live run" goes back to the one still running.
- **Events.** The last 15 lines of the focused run in plain words.

## Log lines it reads

Each line is `<epoch seconds> <message>`. It reads `RUN`, `CFG`, `LENGTHS`, `WARMUP`,
`WARMUP_DONE`, `WARMUP_LAP`, `STEP`, `SETTLE`, `MEASURE`, `SENS`, `BLOCK`, `EXTRA`, `FREEZE`, `READ`, `STEPDONE`, `PATH`,
`PASS`, `PASSDONE`, `STOP`, `END`, `ERROR`, `ABORTED` and `NO GUARD`. Lines it does not know are
skipped. Logs from before distance mode (`READ`, `median=`, `WARMUP ... laps=`) still show.

Tests: `jmri/layouts/hart/scripts/tests/test_speedmatch_dashboard.py`, run by `./factory/check.sh`.

## Recorded runs on the website

The same client shows finished runs on the public site at `ai/speed-runs.html`, linked from the
Backstage and `ai/locomotives.html`. There it reads static JSON instead of polling
`/api/state` (`window.SM_RECORDED` is set on that page), with a run picker, newest first, and a
label for each run (used, superseded or not used, with the reason). The site build publishes the
dashboard's own `static/app.js` and `static/style.css` (`jmri/build/site/published-files.json`), so
there is no second copy.

Regenerate the data after a session (the logs stay outside the repo):

```
python3 jmri/layouts/hart/scripts/speedmatch/dashboard/export_site_runs.py ~/speedmatch-logs/<date> \
    --labels docs/jmri/speedmatching/profile-<date>/site_labels.json
```

It feeds each `steprun_`, `pass_` and `stoptest_` log through `dashstate` and writes
`www/data/speedmatch/index.json` and `runs/<id>.json`, keeping runs of earlier sessions. Every
published log needs a label in the session's `site_labels.json` (used, superseded or not-used,
with a headline and the reason; the export stops otherwise); logs under `skip` are left out. It
builds next to the output and swaps it in at the end, so a failed export changes nothing. The
website page repeats the live page's panels; a test checks that every id `app.js` needs is on
both. Positioning (`moveto_`) logs
are never published. The live view is not on the public site.

Each run also gets `runs/<id>.frames.json`, its replay: the run as the live page drew it after
every log line that changed it, the first frame whole and the rest as changes only
(`diff_frame`; `applyFrame` in `app.js` undoes it, and the export checks every frame rebuilds).
The page fetches it only when Replay is pressed, plays it at ×10, ×30 or ×100 with waits over
a minute cut short, and has a position slider; Show the result goes back to the published
snapshot. The website's Replay replaces the `--demo` and `--replay` modes of the Mac server for
anyone without the logs.

## Live view on the Pi

The live view also runs on the Pi itself, so no Mac is needed during a session:
`http://RPi-JMRI.local:12080/web/speedmatch/`, served by JMRI's web server from
`~/JMRI_UserFiles/web/speedmatch/`. It works from the house network and from the throttle Wi-Fi
(port 12080 is open there); it is not on the public site, which links to it as home-network only.

- **Publisher:** `dashboard/publish_live.py`, the user service `hart-speedmatch-live` on the Pi.
  Every 1.5 s it reads the newest run logs in `/tmp` (the files the Mac
  dashboard reads, listed and read without a shell), feeds them through `dashstate`, and writes `index.json` and
  `runs/<id>.json` into `web/speedmatch/live/` in the website export's shape (`run_view()` in
  `export_site_runs.py`, shared). It rewrites only the runs whose log grew (or
  that show a run that changed) and, every 5 s, one still running and not stale; each file is written under a
  temporary name and renamed. It writes nowhere else.
- **Page:** the live page's own `index.html`, `app.js` and `style.css`, built by
  `publish_live.py --build-page` with the recorded mode set to re-read `live/` every 1.5 s. It
  follows the newest run, and the run picker switches to any run still in the Pi's `/tmp` (since
  its last boot). Runs carry no label there; labels are added for the website.
- **Install:** the Pi deploy (`sync_hart_package.sh --pi`) ships the page and a bundle of the
  publisher with the files it reads (`analyze.py`, `liverule.py`, the dashboard modules,
  `data/block_lengths.csv`) into `~/speedmatch/publisher/`, installs the unit
  (`tools/hosts/pi/hart-speedmatch-live.service`) and restarts it.
- **Check it:** `ssh pi systemctl --user status hart-speedmatch-live`, and the page.
