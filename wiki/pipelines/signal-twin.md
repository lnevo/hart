# Signal twin

The signal twin checks the Signal Mast Logic of the real `tables.xml` in a twin JMRI on the Mac, with no layout, broker or host. It is a manual validation tool: run it to validate the schematic plugin and any new layout, to see what is wrong. Once the wiring and block scenarios pass, it needs no change unless a major change breaks it (owner, 2026-11-28; [future directions](../../archive/history/wiki/projects/future-directions.md), part B, decision 4).

## What it does

- `tools/signal_twin/twin_tables.py` writes a twin copy of `jmri/layouts/hart/output/tables.xml` with every hardware device renamed to an internal one, so nothing can reach MQTT; `twin_profile.py` writes a JMRI profile that loads only that copy, with the JSON server on a loopback port.
- `tools/signal_twin/scenarios.py` starts PanelPro on that profile (`--jmri gui`; `JmriFaceless` loads no Layout Editor panel, so no SML pair resolves), dumps every SML pair as JMRI resolved it, and checks each pair: clear route (a proceed aspect), each protected block occupied (Stop, then proceed again), and one conflicting turnout (Stop). It compares the pairs with the tables and `discovered_sml.xml`.
- Before each case is judged, the twin reads every turnout it set back over JSON and posts again where JMRI's known state differs, up to three times, then stops with an error naming the turnout. The tables' start-up LogixNG (`IQ$HART:C3:BlockSensorsClear`) sets the turnouts' start positions and can run after the twin set every turnout closed; the 2026-11-29 probe found 227 and 229 left thrown that way. A sensor post whose JSON reply does not carry the state set stops the run with an error naming the sensor.
- `run_twin.py` is the one-mast spike the scenarios build on. Both refuse while the operating flag is set and while any JMRI app or CATS runs, and stop the twin JMRI by its process group on exit, Ctrl-C, SIGTERM or SIGHUP.

## Run

```bash
make twin     # about an hour on the Mac; the report is in .cache/hart/twin/<date-time>/scenarios.txt
```

After a run, `make sml-snapshot RUN=.cache/hart/twin/<date-time>` stores its resolved pairs and clear-case aspects in `jmri/layouts/hart/data/schematic/sml_resolved.json` (`tools/wiring/sml_snapshot.py`), the source of the LCOS mast sheets (`tools/wiring/lcos_head_rules.py`, [project](../../archive/history/wiki/projects/lcos-mast-sheets.md)); `sml_snapshot.py --check` fails when masts.csv has a mast added, removed or renamed since.

Leave the twin's PanelPro window open while it runs: closing it ends the run. `scenarios.py --only "Mast 4RA"` or `--limit 5` runs a few pairs by hand. A failure only warns for now.

`--probe` adds a read-only look at each pair's Signal Mast Logic after its clear case. It adds a round trip per pair, so it suits a run narrowed with `--only`. JMRI's JSON server reports a mast's aspect but not its logic, so the twin profile also runs `tools/signal_twin/jython/sml_probe.py`, which answers request files in the profile's `probe/` folder through stock getters. `probe.txt` and `probe.json` in the run folder give, per pair: the destination's enabled, active and valid flags, the source's active destination, the path's maximum speed, both masts' aspects, the facing and protecting layout blocks with their sensors (and the other layout blocks on the same sensor), and each required block, turnout, sensor and mast state that does not hold (`probe.json` keeps every check). If the script does not answer, the first pair waits `--probe-wait` seconds and the rest are marked skipped. Without `--probe` the run is unchanged.

## When to run it

Never in CI or `make ready`: a full run takes about an hour. Run it by hand before relying on the signals after a change to what it validates. `tools/signal_twin/twin_warning.py` names those changes and prints one line, never a failure:

> signal twin: this change touches the block layer data; run `make twin` (about an hour, on the Mac) before relying on the signals

The line shows in `make ready`'s gate line and in GitHub Actions, as a notice and in the job summary, from an always-passing step of the `plan` job on every pull request. The triggers (`TRIGGERS` in the script): `tables.xml` (tables, Layout Editor panel and SML), `discovered_sml.xml`, `block_overrides.csv`, `block_numbering.csv`, `signals.json`, the `plan_*.json` files, the device master and field files (`hartlib.devices`), `wiring.csv`, the `external/model-railroad-skills` pin and `tools/signal_twin/` itself.
