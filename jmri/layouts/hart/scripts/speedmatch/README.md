# Speed-match tools

`speedmatch.py --help` (or `make speedmatch ARGS=--help`) lists the one command over these tools.
Runbook, how each piece works and the Part D steps: [`docs/jmri/speedmatching/RUNBOOK.md`](../../../../../docs/jmri/speedmatching/RUNBOOK.md).

`route_blocks.csv` defines the test routes: their blocks in running order by permanent number, the start switch, the half-way block and the pinned and located switches (`route_blocks.columns.csv` describes each column). After a change to it run `build_routes.py`, which writes `routes.json`; every script reads the routes from there.

Logs and data recorded before 2026-11-13 name the extension tracks "BS East Main Ext" and "BS West Main Ext". `rename_extension_tracks.py FILE...` shows what would change; `--apply` rewrites the files to "East Ext" and "West Ext".
