# hart-ops

HART operations tooling: car inventory SoR, car cards, waybills, publications, and industry routing.

Part of the hart repo since 2026-11-09 (ADR-019); it was the separate `lnevo/hart-ops` repo before, now archived.

## Car inventory SoR (D11)

| File | Role |
|------|------|
| `data/image_metadata.csv` | **Editable** — marks, weights, OCR, photos |
| `data/HART_MergedCarRoster.xml` | Generated canonical full fleet |
| `data/OperationsCarRoster.xml` | Generated export → JMRI Operations Pro |

Add cars with `bin/cars` (`review`, `approve`, `records`, `add`, `status`, `cards`, `publish`, `compare`). Steps are in hart `wiki/pipelines/car-workflow.md`.

The STS seed in `external/sts-helpers` is retired in the hart repo (2026-12-09). Any car of the repository may be in STS; `bin/cars compare --live-sts` lists the STS cars missing from the master, duplicate reporting marks and differing remarks; it does not list a master car missing from STS.

## Photo path (local, not in git)

Set where final car photos live (repo default):

```bash
# hart repo
export HART_CAR_IMAGES_FINAL="$(cd ../.. && pwd)/ops/car-cards/car-images/CarImagesFinal"

```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Print templates & waybills (git)

| Path | Role |
|------|------|
| `card_pipeline/output/HART_Equipment_Card_Template.docx` | Equipment card mail-merge template for Word; a finished file, nothing regenerates it |
| `docs/print/waybills/` | Session CC/WB label sheets |

The car cards, train cards and waybill labels are drawn by the car-cards plugin (`external/model-railroad-skills`), called through `card_pipeline/card_plugin.py`: full Letter sheets, nine cards to a page, cut by hand.

Full fleet print (`HART_All_Car_Cards.docx`, ~345 MB) is kept at `ops/car-cards/print/` (not in git); see [`ops/packages/car-cards/`](../packages/car-cards/README.md).

```bash
python card_pipeline/generate_all_cards.py   # optional; large output
```

## STS session scripts

The session scripts are in the `external/sts-helpers` submodule. The `bin/apply_hart_seed.sh` wrapper is retired with the seed (`archive/code/sts-seed/`).

## Layout

| Path | Pipeline |
|------|----------|
| `card_pipeline/` | 12 Car cards |
| `data/` | 13 Waybills + roster SoR |
| `publications/` | 15 Publications rebuild |
| `docs/print/` | Car-card and waybill print archive |

Published documents live in the hart repo at `docs/ops/`.
| `operator_logos/` | Logos for sheets and labels; where each came from is in the `logo` rows of `www/scripts/archive_catalogue.csv` (`operator_logos/SOURCES.md` points there) |

## Meta-repo

See `wiki/REPOS.md`.
