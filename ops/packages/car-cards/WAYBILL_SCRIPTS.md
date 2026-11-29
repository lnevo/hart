# Waybill scripts (pipelines 13 + 14)

**Do not deploy** layout hosts from here.

## Spot / industry waybills (HART-WB-001, retired)

The owner retired the spot waybill deck on 2026-11-28 (data review ruling 4); `make waybills` no longer builds it. Its scripts are in `archive/code/waybill-wb001/` and its rule CSVs (`waybill_loads.csv`, `waybill_parties.csv`, `waybill_empty_returns.csv`) in `archive/data/waybill-wb001/`.

## Waybills to print (HART-CCWB-001)

Printing waybills is a step of preparing a session, run when the owner asks for it; no pipeline step runs it. After STS has generated the session:

```bash
make waybills ARGS="--list-only"     # the shortfall only: open waybills, pairs on hand, pairs to print
make waybills                        # the same list as a label docx
make waybills ARGS="--record"        # the docx, then the printed pairs added to the inventory
```

`make waybills` runs `ops/hart-ops/card_pipeline/generate_cc_waybill_labels.py --to-print` with the `ops/hart-ops/.venv` Python. It reads `GET /shipments`, `GET /locations`, `GET /stations`, `GET /commodities`, `GET /car-codes` and `GET /car-orders` from the live STS on the Pi (`--stack live`, the default; `uat` and `sandbox` are the Mac stacks), GET only, through `external/sts-helpers/lib/sts_api.py` (`HART_STS_HELPERS` names another sts-helpers checkout; a worktree without submodules sets it to the main checkout's). Each open car order is one waybill. Per shipment code it subtracts `on_hand_pairs` of `docs/print/waybills/HART_CC_Waybill_Inventory.csv` and prints the shortfall, plus one pair for each shipment with no pair on hand. `--session N` counts only the waybill numbers `NNN-` of session N. `--record` updates the inventory when the docx is made: `on_hand_pairs` goes up by the pairs printed, and each printed row's `short_through_s5`, `short_peak_s20` and `status` are recomputed by the file's rule (`cc_waybill_api.inventory_rule`: `not_printed` with none on hand, `fully_covered_s20` at `need_peak_s1_s20`, `ok_s5_short_later` at `need_through_s5`, else `short_s5`).

Other ways to run the label script:

| Command | Output |
|---------|--------|
| `generate_cc_waybill_labels.py --shipments CODE,CODE,...` | A pair for each code named, in that order (a code named twice prints two pairs). This is how `HART_CC_Waybill_Labels_Session5_Missing.docx` was made. |
| `generate_cc_waybill_labels.py --json saved.json` | The labels of a saved shipment list, no API call |
| `generate_cc_waybill_labels.py` | Every STS shipment |

`--output` names the docx (default `ops/hart-ops/archive/docs/HART_CC_Waybill_Labels.docx`). `ops/hart-ops/tests/test_cc_waybill_session5.py` builds the Session 5 sheet's 18 labels from an API fixture cut from the STS snapshot and checks each label's text and shading against that docx.

## STS session waybill pages

| Script | When to use |
|--------|-------------|
| `sts-helpers/diagnostics/rebuild_waybill_pages.php` | Re-render **stored session waybill pages** (sessions 1…500) after print layout changes — does not create new bills |
| STS web UI `printable_ccwaybill.php` | In-session print (runtime; not duplicated here) |

### Rebuild session N waybill pages (already generated, not printed)

```bash
# After STS container is up; re-aggregates frozen session store
docker exec -u www-data sts-docker-web-1 \
  php /var/www/html/sts/../diagnostics/rebuild_waybill_pages.php
```

(Session helpers live in sts-docker runtime; copy `sts-helpers/diagnostics/rebuild_waybill_pages.php` into container or mount helpers for lab.)

## Session number workflow

1. **`begin_session.sh --session N`** — creates/locks session artifacts under `sts-docker-data/backups/`
2. **Warm-start / traffic scripts** — populate orders for session N
3. **`make waybills`**: the waybills to print (above): the open car orders less the pairs on hand, plus shipments never printed
4. **Print** the sticker docx; `--record` adds the printed pairs to the inventory
5. **`rebuild_waybill_pages.php`** — fix page breaks for sessions 1…N without changing snapshot bodies

## Archived session label decks (git)

`ops/hart-ops/docs/print/waybills/`:

- `HART_CC_Waybill_Labels_Sessions_1-4.docx`
- `HART_CC_Waybill_Labels_Duplicates_S3-S4.docx`
- `HART_Session4_Waybill_Labels_Page.docx`
- `HART_CC_Waybill_Labels_Session5_Missing.docx` (9 pairs picked by hand, 2026-11-08)
- `HART_CC_Waybill_Inventory.csv` (the older `.json` copy is in `archive/data/waybill-cc-inventory/`)

## Related

- [`README.md`](README.md) — car cards workspace
- [`../../../wiki/pipelines/waybills.md`](../../../wiki/pipelines/waybills.md)
- [`../sts/README.md`](../sts/README.md)
