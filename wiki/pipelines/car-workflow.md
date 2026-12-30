# Car workflow

Add a car once, then feed the cards, STS and Operations Pro from it. Decision: [ADR-013](../decisions/ADR-013-car-repository.md).

Run everything from `ops/hart-ops`.

New photos (cars and locomotives) go through the staged flow in [intake-stages.md](intake-stages.md): `bin/cars review`, `approve`, then `records`. The one-step `bin/cars intake` was retired on 2026-12-12.

## Add cars

1. **With a photo:** put the photos in `ops/car-cards/incoming/` and follow [intake-stages.md](intake-stages.md). `bin/cars review` copies each photo into `ops/car-cards/Images/` and moves the original to `incoming/added/` (nothing reads it, so it can be emptied); `records` writes the approved rows into the repository.
2. **Without a photo:** run `bin/cars add` and answer the questions. When a photo arrives later, `records` attaches it to the same car and queues a new card.

`bin/cars status` shows the queue at any time.

## Print cards

1. `bin/cars cards` writes `ops/car-cards/print/HART_New_Car_Cards_<date>.docx` for every queued car.
2. After printing, run `bin/cars cards --mark-printed`.

The whole fleet's cards (a sticker sheet, 9 per page) come from `.venv/bin/python card_pipeline/generate_all_cards.py` in `ops/hart-ops/` (set up its `.venv` as in its README). It reads `data/HART_MergedCarRoster.xml`, `data/locos.csv` (maker, model and length of loco cards), `data/image_metadata.csv` and the photos in `CarImagesFinal/`, and writes `card_pipeline/output/HART_All_Car_Cards.docx`. Related scripts in `card_pipeline/`: `generate_card_template.py`, `build_merged_car_roster.py` and the image crop and OCR helpers. Agent notes: `ops/hart-ops/AGENTS.md`.

## Publish

Run `bin/cars publish`. It:

1. Rebuilds the rosters from the repository and copies `image_metadata.csv` and the merged roster into `external/sts-helpers/seed/inputs/`, which the sts-helpers tools of step 2 read. The STS seed itself is retired (2026-12-09); nothing else reads those copies.
2. Adds new cars to the running STS database (`add_hart_cars.py`), and sets the out-of-service flags there (`sync_hart_status.py`). The car joins at South Yard, Empty, with the pools of another car of the same code, as `<Type> <length>ft` in its remarks.
3. Writes new cars and out-of-service flags to the Operations Pro roster in `jmri/layouts/hart/operations/` (ADR-015).

`car_queue.csv` gets the `sts` date only for a car the running STS lists after step 2. If STS was down, `add_hart_cars.py` writes only its own seed files, publish prints `Not recorded as sent to STS`, and `bin/cars status` keeps listing the car. Publishing again does not add it, because `add_hart_cars.py` skips a car already in its seed: add the car by hand in STS, then publish again to record it.

## Install in Operations Pro

The repo roster is the master ([ADR-015](../decisions/ADR-015-operations-files-in-repo.md)), and the Pi holds live session state.

1. Before publishing, close JMRI on the Pi and run `make ops-pull`, then commit anything it brings in.
2. `bin/cars publish`, then commit `jmri/layouts/hart/operations/` in the hart repo.
3. Deploy: `./tools/hosts/sync_hart_package.sh --all`, then restart JMRI so it loads the roster.

## Out of service

Change it in the repository, not in STS or JMRI. The next publish overwrites a change made there.

1. `bin/cars service out <id>...` or `bin/cars service in <id>...`.
2. `bin/cars publish`. The running STS updates at once, with cars in use listed to check by hand.
3. Commit and deploy the Operations Pro roster with the steps above.

## Compare

`bin/cars compare` lists differences between the repository and the Operations Pro roster, including out-of-service flags, and with `--live-sts` the live STS cars. It reports only. The STS seed is not read.

`bin/cars sync` sends the repository's identity fields (road, number, length and colour, as `compare` maps them) for cars both sides hold. It is a dry run by default; `--apply` writes the Operations Pro roster in the repo (refused when the Pi's Operations files differ). With `--live-sts --sts-url URL` it also patches the live STS `remarks` (`PATCH /cars/{id}`, one car at a time, each read back) after a backup, and refuses while the operating flag is set. Only remarks in the `<Type> <length>ft` form that publish writes are compared and sent; a remark in another form (`MOW crane car`) has no master column and is left as it is. Position, load and destination are never sent (ADR-016).

`bin/cars fix-ops` brings the Operations Pro roster up to the repository: missing cars are added and out-of-service flags set to match. It renames no car: the ten misread ids it once corrected were fixed in the master and every copy (ADR-039 lane L7, 2026-11-25), and it lists, without changing them, the cars whose id the repository lacks (`compare` shows them under "Not in repository"). It leaves STS and the queue alone. Commit and deploy the result as in the steps above.

## Do not

- Regenerate or restore the retired STS seed (`archive/history/wiki/pipelines/sts-seed.md`). It drops the cars added since, and the live STS backups are the restore path.
