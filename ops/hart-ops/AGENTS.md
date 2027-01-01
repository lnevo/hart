# AGENTS.md — hart-ops

Car inventory, cards, waybills, publications and industries for HART. Part of the hart repo (ADR-019). STS snapshot and push scripts, plugins and documents: [`docs/agent/folder-rules-background.md`](../../docs/agent/folder-rules-background.md).

- **`data/image_metadata.csv`** is the one car repository, not the JMRI Operations Pro GUI (ADR-013). Add and publish cars with **`bin/cars`** (`wiki/pipelines/car-workflow.md`).
- The photo crop, OCR, loco backdrop, crop picker and the drawing of car cards, train cards and waybill labels are the car-cards plugin's code (`external/model-railroad-skills`, called through `card_pipeline/card_plugin.py`); fix them there. This works with the plugin switched off in Claude.
- The `car-cards` and `operations-pro` plugins are off by default: enable one for the task with `--scope local`, say so, and disable it after.
- `sts/sts_snapshot.py` only reads the live STS. `sts/sts_push.py` writes to it: `diff` is the default, and `apply` makes one confirmed write at a time.
- Session scripts live in `external/sts-helpers` (a submodule). Documents go in the hart repo's `docs/`; those about this package's code and data (the industry history research) are in `ops/hart-ops/docs/` (ADR-010).
- Do not commit `CarImagesFinal/`, `Images/`, `card_pipeline/output/` (except `HART_Equipment_Card_Template.docx` and its README) or `.venv/`.
