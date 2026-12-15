# docs/ops

Source of record (ADR-010) for the published crew and dispatcher Word and PowerPoint files, with the STS to JMRI notes and the Operations Pro build record. They are generated: run the rebuild scripts below from the repo root (each command changes into `ops/hart-ops/` and uses that folder's `.venv`), and they write the files here. Pipeline notes: [`wiki/pipelines/ops-publications.md`](../../wiki/pipelines/ops-publications.md).

Also kept here: the STS to JMRI notes ([`STS_TO_JMRI.md`](STS_TO_JMRI.md)), the Operations Pro build record (`OPSPRO_DRY_RUN`, `OPSPRO_MAPPING`, `OPSPRO_OPEN_QUESTIONS`, all done 2026-11-02; [`OPSPRO_FOLLOWUP.md`](OPSPRO_FOLLOWUP.md) is the live list; its generated CSVs are in `archive/history/opspro-build/`), the car-card prompt the site links to, and the STRR speed-match SOP the site publishes.

## Scale Operating Instructions

Canonical file: `HART Railroad Scale Operating Instructions.docx` (Revision D).

Body content and layout are defined in
`publications/rebuild_scale_operating_instructions.py`:

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_scale_operating_instructions.py
```

## Dispatcher Train List (DS-01)

Canonical file: `Neville_Island_Dispatcher_Train_List.docx` (Revision E).

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_dispatcher_train_list.py
```

## Yardmaster Sequence (YM-01)

Canonical file: `Neville_Island_Yardmaster_Sequence.docx` (Revision E).

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_yardmaster_sequence.py
```

## Crew Instructions (CI-D749 / CI-NVL / CI-CK1)

One 5×8 sheet per job:

| Pub | File |
|-----|------|
| CI-D749 | `Neville_Island_Crew_D749.docx` |
| CI-NVL | `Neville_Island_Crew_NVL.docx` |
| CI-CK1 | `Neville_Island_Crew_CK1.docx` |

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_crew_instructions.py
```

## Station Map (SM-01)

Canonical file: `Neville_Island_Station_Map.docx` (Revision A).

TT-23-styled subdivision schematic starting at **Brick** (West Yard branch,
Scale–Barn runaround / South Yard lead, East End industries, Princess →
Shenango / McKeesport–McKees Rocks). Asset: `publications/assets/station_map_subdivision.png`.

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_station_map.py
```

## Local Station Maps (SM-02 … SM-06)

Detail schematics with track numbers, switch numbers, and spur names:

| Pub | Area | File |
|-----|------|------|
| SM-02 | West Yard | `Neville_Island_Station_Map_West_Yard.docx` |
| SM-03 | South Yard | `Neville_Island_Station_Map_South_Yard.docx` |
| SM-04 | East End (8×5 landscape) | `Neville_Island_Station_Map_East_End.docx` |
| SM-05 | Shenango | `Neville_Island_Station_Map_Shenango.docx` |
| SM-06 | Barn (Switch 7 / 9 / 11 / 13) | `Neville_Island_Station_Map_Barn.docx` |

Sources: dispatcher panel labels, SM-01 topology, seed industry spot names.

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_local_station_maps.py
```

## New Operator Primer (HB-01)

Canonical file: `Neville_Island_New_Operator_Primer.docx` (Revision A).

Pre-session briefing for new crew.

```bash
cd ops/hart-ops && .venv/bin/python publications/rebuild_operator_primer.py
```

## Related live files

| File | Notes |
|------|-------|
| `HART_Railroad_Publication_Standards_v1.0.docx` | Visual / numbering standards |
| `TT-23_Route23_NevilleQueen_RevisionB.pptx` | Route 23 employee timetable (trifold) |

Remote dispatchers use the invite page at [`www/remote/index.html`](../../www/remote/index.html), made at `/remote/admin/` ([project](../../wiki/projects/remote-dispatch.md)).
