# Car cards pipeline

Raw photos → crop → OCR → car records → printed cards. The day-to-day tool is `ops/hart-ops/bin/cars` (ADR-013); the runbook is [`wiki/pipelines/intake-stages.md`](../../../wiki/pipelines/intake-stages.md). **Legacy raw `Images/` (~1 GB) are not mirrored.**

## Workspace layout

After `bash ops/hart-ops/bin/setup_car_cards_workspace.sh`:

```text
ops/car-cards/
  incoming/          ← drop new light-box photos here (JPEG/PNG); review and intake move them to incoming/added/ (nothing reads it)
  Images/            the copies the pipeline works from (review and intake copy new photos here)
  CarImages/         generated card crops
  CarImagesFinal/    → symlink to ../car-images/CarImagesFinal
  OcrZoom/           OCR debug bands
  data/              → symlink to ../../hart-ops/data
ops/hart-ops/card_pipeline/   scripts (SoR)
```

## Pipeline steps

```bash
ops/hart-ops/bin/cars status          # what is queued
ops/hart-ops/bin/cars intake          # crop, OCR and match new photos in incoming/
ops/hart-ops/bin/cars cards           # print cards for queued cars and locos
```

`bin/cars --help` lists every step (review, approve, fill, publish, compare and the rest).

## Environment

`tools/env/load_env.sh` sets `HART_CAR_CARDS_ROOT` (`ops/car-cards`) and `HART_CAR_IMAGES_FINAL` (`ops/car-cards/car-images/CarImagesFinal`); override them in `tools/env/hart.env`. [`ops/hart-ops/bin/setup_car_cards_workspace.sh`](../../../ops/hart-ops/bin/setup_car_cards_workspace.sh) creates the folders and links above.

## STS photos

`bin/cars publish` sends a new car's photo from `CarImagesFinal/` to STS (`add_hart_cars.py`). The STS seed is retired (2026-12-09).

## Print artifacts (templates + generated)

| Location | Contents |
|----------|----------|
| `ops/hart-ops/card_pipeline/assets/` | **Poker Size Sticker Sheet Template.docx** (git) |
| `ops/hart-ops/card_pipeline/output/` | Equipment template, spot waybills (git) |
| `ops/hart-ops/docs/print/waybills/` | Session CC/WB label decks (git) |
| `ops/car-cards/print/` | Full `HART_All_Car_Cards.docx` mirror (~345 MB, not git) |

Regenerate the blank equipment-card template:

```bash
./ops/packages/car-cards/run_generate_print.sh
GENERATE_ALL_CARDS=1 ./ops/packages/car-cards/run_generate_print.sh   # also the full fleet deck (large)
```

**Waybills to print** (`make waybills`) and the session scripts: [`WAYBILL_SCRIPTS.md`](WAYBILL_SCRIPTS.md).
