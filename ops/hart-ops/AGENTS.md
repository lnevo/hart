# AGENTS.md — hart-ops

Car inventory, cards, waybills, publications and industries for HART. Part of the hart repo (ADR-019); it was the separate hart-ops repo until 2026-11-09.

## SoR

- **`data/image_metadata.csv`** is the one car repository: every car, with a blank `source_image` until it is photographed. Not the JMRI Operations Pro GUI.
- Use **`bin/cars`** to add cars and publish them. See `wiki/pipelines/car-workflow.md`.
- `data/car_queue.csv` tracks which new cars still need a card, STS or Operations Pro.
- Do not run `process_car_images.py`: it rewrites the repository from `Images/`.
- **`HART_CAR_IMAGES_FINAL`** — local path to `CarImagesFinal/` (not in git).

## Plugins

The `car-cards` and `operations-pro` plugins are off by default: enable one for the task with `--scope local`, say so, and disable it after.

## STS

Session scripts live in **`external/sts-helpers`** (a submodule of the hart repo). Its seed is retired here (2026-12-09): nothing in hart reads it, and `make drift` compares the car master with the live STS directly.

`sts/sts_snapshot.py` reads the live STS (GET only, through the sts-helpers client and readers) into the built folder `data/sts_snapshot/` and compares it with the STS-shaped masters: `make sts-snapshot`, `make sts-compare`. It never writes to STS. `sts/sts_push.py` pushes the masters to a stack through the same client: `diff` (read-only, the default), `apply` (one confirmed write at a time; the sts-docker #23 routes use the admin token in `STS_ADMIN_TOKEN_FILE`, the rest the editor token), `review` (`make sts-review`, after a session).

## Documents

Created documents live in the hart repo's `docs/` (publications in `docs/ops/`, ADR-010). The scripts in `publications/` generate them. Only the car-card print archive stays here, in `ops/hart-ops/docs/print/`.

## Golden car

**NW32800** — `tests/golden/NW32800.docx`

## Do not commit

- `CarImagesFinal/`, `Images/`, `card_pipeline/output/` (except golden in `tests/golden/`)
- `.venv/`

## Related

- Layout hub: `hart` repo
- ADR: `wiki/decisions/ADR-013-car-repository.md`
