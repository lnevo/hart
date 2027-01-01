# Waybills

The waybills the owner prints are HART-CCWB-001 labels, filled from STS shipments (`generate_cc_waybill_labels.py`) and drawn by the car-cards plugin. The spot waybill deck HART-WB-001 is retired (data review ruling 4, 2026-11-28).

**Status:** Live in `ops/hart-ops/`, same tree as car cards. `data/HART_Spot_Waybills.csv` stays as the frozen input of the STS seed ([sts.md](sts.md)).

## Waybills to print

Printing waybills is a step of preparing a session, run when the owner asks for it, not part of the pipeline (ruling 5). After STS has generated the session:

```bash
make waybills ARGS="--list-only"   # the shortfall per shipment code, no docx
make waybills                      # the shortfall and the shipments never printed, as a label docx
make waybills ARGS="--record"      # the docx, and its pairs added to the inventory
```

The command counts the open waybills of `GET /car-orders` per shipment code on the live STS (the Pi), subtracts `on_hand_pairs` of `ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv`, and prints the shortfall plus one pair for each shipment with none on hand. Details and the other options (`--shipments`, `--json`, `--stack`, `--session`): [`ops/packages/car-cards/WAYBILL_SCRIPTS.md`](../../ops/packages/car-cards/WAYBILL_SCRIPTS.md).

## Inputs

- STS REST API v1 of a named stack (`live`, the Pi, by default), GET only, through `external/sts-helpers/lib/sts_api.py`: shipments, locations, stations, commodities, car codes, car orders (`card_pipeline/cc_waybill_api.py`)
- `docs/print/waybills/HART_CC_Waybill_Inventory.csv`: the pairs on hand per shipment code
- `operator_logos/` for labels

## Outputs

- CC/WB label docx (default `archive/docs/HART_CC_Waybill_Labels.docx`, or `--output`); the printed sheets are kept in `docs/print/waybills/`

## The retired spot deck

The deck's scripts (`generate_waybill_cards.py`, `waybill_data.py`, `waybill_deck.py`, `waybill_sheet.py`, the card template `card_template_waybill.py` and `hartlib.waybills`), their tests and goldens are in [`archive/code/waybill-wb001/`](../../archive/code/waybill-wb001/). The rule CSVs (`waybill_loads.csv`, `waybill_parties.csv`, `waybill_empty_returns.csv`) with their sidecars and the last deck `HART_Spot_Waybills.docx` are in [`archive/data/waybill-wb001/`](../../archive/data/waybill-wb001/). Nothing runs the deck.
