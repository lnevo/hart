# Sending STS car moves to JMRI

How to send STS car moves to JMRI Operations Pro so the car roster, manifests and CATS match an STS session.

When you run a session on STS, JMRI Operations Pro can show the same railroad:
every car where STS has it, with the same load and the same next stop. JMRI's
car roster, manifests and CATS then match the session. STS is the master; JMRI
is refreshed from it (ADR-016).

## Before a session

1. Start JMRI on the Pi as usual. The deploy puts `sts_car_sync.py` in its
   Start Up, and the JMRI web server is already on.
2. In STS, open **Operations → Send Cars to JMRI**. The top box should say
   **Ready**. If it says JMRI is not answering, JMRI is closed or its web server
   is off. If it says the script is not running, deploy to the Pi and restart
   JMRI.

## Settings

**Send Cars to JMRI → Settings** holds everything that is particular to HART:
the JMRI address (on the Pi `http://172.17.0.1:12080`, which is the Pi itself as STS's container sees it) and which JMRI
location, track and load each STS location, station and commodity stands for.
**Test connection and load JMRI names** offers JMRI's own names as you type, and
**Check names against JMRI** marks any that JMRI does not have. Save when done.

HART's settings are kept in the repo as
`jmri/layouts/hart/data/sts_jmri_ops_settings.json`, with the JMRI address as
`RPi-JMRI.local`. To restore
them, run `python3 tools/hosts/sts_jmri_ops_settings.py restore`, which prints
the file with `HART_JMRI_JSON` filled in; on the Pi change its `url` to
`http://172.17.0.1:12080` (the other address does not answer from inside the Pi), then paste it into the **Settings file**
box at the bottom of the page and save. After changing the settings on the page,
copy the box into a file and run
`python3 tools/hosts/sts_jmri_ops_settings.py save <file>`, which writes the repo
copy with `RPi-JMRI.local` again, then commit it.

## Refreshing JMRI

Use either:

- **The Operations button.** **Preview** shows what JMRI would change, car by
  car. **Send to JMRI** makes the change and saves Operations in JMRI.
- **The workflow step.** In the session editor, add **Send Cars to JMRI**
  (under *During*) after the steps that move cars, or at the end of the session.
  It runs with the session. If JMRI is off, the step is skipped and the session
  carries on.

Sending twice is harmless: the second send changes nothing.

## What to look at in the preview

- **Not sent.** `Unavailable` cars, and cars with no STS location. Out of
  service still reaches JMRI through `bin/cars publish`.
- **"JMRI would refuse it on …".** STS has the car on a track JMRI does not
  allow for that car type. The car goes where STS has it anyway. Fix the car in
  STS if it is a slip. As of 2026-11-03 there are three: BO 11027 and BO 11137
  (coke hoppers at Aristech Chemical Unload) and NW 12986 (at Shenango).
- **"left alone by JMRI".** The car is on a built JMRI train. Terminate or reset
  that train in JMRI and send again.

## After the session

JMRI has saved the new car state into the Pi's Operations files. Run
`make ops-pull` and commit before the next deploy, or the deploy replaces it
(ADR-015).

## Reference

- Plugin and the full STS-to-JMRI table:
  `external/sts-plugins/plugins/jmri_ops/README.md`
- Saved settings: `external/sts-docker-data/config/jmri_ops.json`; HART's copy
  in `jmri/layouts/hart/data/sts_jmri_ops_settings.json`
- Track scale settings: **Track Scale → Settings** shows and edits
  `track_scale_config.json`
- JMRI side: `jmri/layouts/hart/scripts/sts_car_sync.py`, tested by
  `jmri/layouts/hart/scripts/tests/test_sts_car_sync.py`
