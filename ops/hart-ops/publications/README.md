# Publications

Rebuild scripts for official HART Railroad operating documents.

Outputs are written to `docs/ops/` in the hart repo. The crew jobs (CI-D749, CI-NVL, CI-CK1), YM-01, DS-01, EQ-01,
the destination colors and the TT-23 back page take their text from the crew master
`ops/hart-ops/data/crew.json` (ADR-039), through `crew_master.py`; the site's `www/data/crew.json` is built from the
same master. Edit the master, then regenerate the docx and the site copy. A `docx` object in the master holds what
only the printed sheet uses, or wording the sheet prints differently from the site (none on colors or the timetable). A job's `site_note` is a sentence only the
site prints, after the summary. The other scripts still hold
their content in their own dicts.

| Script | Publication |
|--------|-------------|
| `rebuild_scale_operating_instructions.py` | EQ-01 Scale Operating Instructions |
| `rebuild_dispatcher_train_list.py` | DS-01 Dispatcher Train List |
| `rebuild_yardmaster_sequence.py` | YM-01 Yardmaster Sequence |
| `rebuild_crew_instructions.py` | CI-D749 / CI-NVL / CI-CK1 (one sheet per job) |
| `rebuild_station_map.py` | SM-01 Station Map (subdivision schematic) |
| `rebuild_station_map_full.py` | The whole-railroad map (`assets/station_map_full.png`) on the primer and the site; its drawing primitives are in `local_station_maps/kit.py` |
| `rebuild_operator_primer.py` | HB-01 New Operator Primer |
| `generate_operator_sheet.py` | Operator Sheet (the site's Industry Spot Sheets) |
| `update_tt23_station_map.py` | Swap SM-01 schematic into TT-23 trifold left panel |
| `hart_pub_helpers.py` | Shared table helpers; diagram + narrow TT-23 page |
| `hart_pub_colorkey.py` | The destination-colour key of the crew sheets (`hart_pub_helpers` re-exports it) |
| `crew_master.py` | Reads the crew master and builds the site and docx views of it (standard library only) |
| `plan_names.py` | The switch number or track name the station maps print for a permanent number |
| `crew_schema.py` | Schema check of the crew master: keys, required fields, references, `docx` fields |
| `build_crew_json.py` | Prints the site's `data/crew.json`, which `jmri/build/site/site_package.py` builds for the site and the preview (not committed); `--check` builds it in memory (the `crew-json` step of `check.sh`) |

```bash
.venv/bin/python publications/rebuild_scale_operating_instructions.py
.venv/bin/python publications/rebuild_dispatcher_train_list.py
.venv/bin/python publications/rebuild_yardmaster_sequence.py
.venv/bin/python publications/rebuild_crew_instructions.py
.venv/bin/python publications/rebuild_station_map.py
.venv/bin/python publications/rebuild_station_map_full.py
.venv/bin/python publications/rebuild_operator_primer.py
.venv/bin/python publications/generate_operator_sheet.py
.venv/bin/python publications/update_tt23_station_map.py
```

The local station map sheets SM-02 to SM-06 are an archive and are no longer rebuilt; the current station maps are drawn from the schematic (`docs/ops/stations/`).

**TT-23 station map archives** (under `publications/assets/`):

- `station_map_subdivision_tt23_original.png` — original linear left-panel diagram
- `TT-23_Route23_NevilleQueen_RevisionA_v6_pre_map_replace.pptx` — full trifold before the swap
