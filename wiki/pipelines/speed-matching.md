# Speed matching

Measured DecoderPro speed profiles, written into each matched loco's roster entry so Dispatcher System station stops are realistic.

**Status:** Live. The re-run on 2026-11-13 profiled both locos (2121 and 2738) in both directions and wrote their roster profiles; the record is in [`docs/jmri/speedmatching/profile-2026-11-13/`](../../docs/jmri/speedmatching/profile-2026-11-13/README.md). Every other live roster loco still has the synthetic 10-step / 400 mm/s profile (from `ensure_dispatcher_roster_profiles.py`, now parked in `archive/code/parked/`). Two things are left:

1. Read both decoders back on the programming track and update the roster; until then the roster holds 2738's old CV66, CV69 and CV70.
2. Track S-R, OS Switch 31, OS Switch 23b and OS Switch 7 on loop 2 are still timed from the plan, with no measured length.

## Inputs

- A job made on the Mac (`speedmatch/make_job.py`) from the club procedure in [`docs/jmri/speedmatching/`](../../docs/jmri/speedmatching/) and the routes in `speedmatch/routes.json`
- The measured block lengths (`block_lengths_measured.csv`, else the plan's)

## Outputs

- The roster speed profile on each matched DecoderPro loco, written by `speedmatch/jython/write_profile.py` and pulled back with `ops/hart-ops/bin/pull_roster.sh` (`make roster-pull`) into `jmri/layouts/hart/roster`

## Run

`speedmatch.py` makes the job, `drop_job.sh` puts it on the Pi and `jmri_cmd_watcher.py` runs it in JMRI. This is the one place an agent may command the layout, as the speedmatch Yardmaster: `drop_job.sh` sets the operating flag first and refuses while another holder has it (R74). Procedure, ledger and limits: [`RUNBOOK.md`](../../docs/jmri/speedmatching/RUNBOOK.md); project notes: [`archive/history/wiki/projects/speedmatching.md`](../../archive/history/wiki/projects/speedmatching.md). Load **Matching**, then **Measuring** (reverse order errors).

Do not run the stock STRR geometry against HART without changing sensors, piece count, radius, and scale.
