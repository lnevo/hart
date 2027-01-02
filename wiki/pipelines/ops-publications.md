# Ops publications

Rebuild official HART crew/dispatcher paperwork from Python content dicts.

**Status:** Live. Sources are in `ops/hart-ops/publications/`; outputs go to `docs/ops/`.

## Inputs

- Content in each `rebuild_*.py`, and `operator_sheet_data.py` for the operator sheet
- Assets under `ops/hart-ops/publications/assets/` (station map PNG, TT-23 trifold)

## Outputs (in `docs/ops/`)

| Pub | File |
|-----|------|
| EQ-01 | `HART Railroad Scale Operating Instructions.docx` |
| DS-01 | `Neville_Island_Dispatcher_Train_List.docx` |
| YM-01 | `Neville_Island_Yardmaster_Sequence.docx` |
| CI-* | `Neville_Island_Crew_{D749,NVL,CK1}.docx` |
| SM-01 | `Neville_Island_Station_Map.docx` |
| SM-02…06 | West Yard / South Yard / East End / Shenango / Barn maps: an archive, no longer rebuilt |
| HB-01 | `Neville_Island_New_Operator_Primer.docx` |
| Industry Spot Sheets | `HART_Operator_Sheet.docx` |
| TT-23 | `TT-23_Route23_NevilleQueen_RevisionB.pptx` (map swap script) |

## Run

```bash
make publications
```

This runs `ops/hart-ops/bin/rebuild_publications.sh`, which creates the `ops/hart-ops/.venv` if needed and runs each `rebuild_*.py` plus `generate_operator_sheet.py` and `update_tt23_station_map.py`.

YM-01's blocking list follows the job's colour order, then the job's `legend_extra` rows (colours with no id, such as NONE); the site shows both (owner, 2026-11-25 and 2026-11-26).

Standards: `docs/ops/HART_Railroad_Publication_Standards_v1.0.docx`. Index: `docs/ops/README.md`.
