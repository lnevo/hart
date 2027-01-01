# Crew sheets to the website

The crew jobs, colors, timetable, spot sheet and station map text go from one master to the public crew pages.

**Status:** Live ([ADR-039](../decisions/ADR-039-data-masters-in-git.md)).

## Inputs

- The master, `ops/hart-ops/data/crew.json`: the owner edits it. A `docx` object in it holds what only the printed sheet uses.
- Industry names and anchors from `ops/hart-ops/data/industries.csv`; the schematic's revision and date from its title block.

## Outputs

- The site's `data/crew.json`, the master less its `docx` objects. It is not committed (ADR-036): `jmri/build/site/site_package.py` builds it.
- The revision and source file of each crew sheet, TT-23 and EQ-01 on the publications shelf (`hartops.map_revision`). `www/data/publications.json` leaves them out; do not type them there.
- The site build copies them into the public pages (`www/scripts/prepare_site.py`), and `www/scripts/deploy_hartrailroad.sh` publishes them.

## Run

```bash
python3 ops/hart-ops/publications/build_crew_json.py --check   # exit 1 when it does not build
```

`crew_master.py` checks the master (`crew_schema.py`) before it builds, and stops on any problem. The printed crew sheets come from the same master: [ops-publications.md](ops-publications.md).
