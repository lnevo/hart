# ADR-018 — Staged intake for cars and locomotives

- **Status:** Accepted. Extends ADR-013. Built 2026-11-08. Note (2026-12-15): its rule that each stage is approved by the owner before the next starts is a candidate ruling for `wiki/rulings.toml` (rules-trim lane L1).
- **Date:** 2026-11-08
- **Deciders:** lnevo

## Context

ADR-013 gave cars one repository and one intake. Locomotives had none: the DecoderPro roster, the Operations Pro engine roster, the CS-105 sync and the Dispatcher traininfo files were each updated by hand. Photos, records and live systems were changed in one step, so a bad crop or a misread number could reach STS and JMRI before anyone looked.

## Decision

1. Intake runs in stages, and no stage starts until the owner has approved the one before. Each stage ends with a review sheet.
2. Stages: (1) photo intake, validation and adjustment; (2) repository records; (3) cars into STS and Operations Pro; (4) locomotives into JMRI; (5) cards and public pages; (6) decoder programming and speed matching, per loco, later.
3. Stages 1 and 2 write nothing outside the repository. Stages 3 and 4 take a backup first and show a dry run.
4. Locomotives use a `locos` subcommand in the same hart-ops tool as cars, with the same repository, queue and review sheet.
5. Stage 1 asks the owner only about flagged photos (unreadable number, duplicate, mismatch with the repository). Unflagged photos are approved in bulk from the contact sheet.
6. Each batch records its approval in a committed manifest.
7. The AI review is a manual step before approval. The AI suggests readings and flags disagreements; only the owner approves.
8. Stage 3 runs only when every photo is recorded or rejected. `publish --only ID` tests one car alone. Publish also checks that stage 2 is committed, the Pi's Operations files match the repo, and an STS backup under 12 hours old exists.

## Consequences

- A loco has one entry point and one record, and Stage 4 works from it.
- The repository stays the master (ADR-015); STS stays the master of car position (ADR-016).
- Locos without a decoder programmed yet stop at Stage 4 and wait for Stage 6.

## Amendment 2026-11-12

At the next intake of new cars or locomotives, convert stage 1 (photo intake and review) and the card part of stage 5 to the public car-cards plugin (`external/model-railroad-skills/plugins/car-cards`, 0.1.0) instead of `ops/hart-ops/card_pipeline`. The owner decided this after approving the plugin. Hart's settings go in a `cards.toml` (road display names, known marks, logo, form number `HART-CC-001`, description rules). Stages 2 to 4 (repository, STS, Operations Pro, JMRI) stay in hart-ops and take their input from the plugin's `data/cars.csv` and `data/locos.csv`. Working out that hand-off is part of the conversion.

## Amendment 2026-12-11

Supersedes the amendment of 2026-11-12: HART doesn't convert any stage to the car-cards plugin (owner). The plugin is a generic export of this workflow for other layouts; `ops/hart-ops/card_pipeline` stays HART's source of truth for every stage. The two are kept aligned without HART depending on the plugin ([car-cards-optimize](../../archive/history/wiki/projects/car-cards-optimize.md)).

## Amendment 2027-01-01

Reverses the amendment of 2026-12-11 (owner). The car-cards plugin does the car crop and levelling, the lettering OCR, the loco backdrop, the crop picker and the sharpened print copy, and draws the car cards, the train cards and the CC/WB waybill labels. HART's copies of that code are deleted, with the sync ledger and check that compared the two.

- **The join.** `ops/hart-ops/card_pipeline/card_plugin.py` gives the plugin HART's folders, logo, icons and form numbers. The commands, the review page, `review.csv` and the repository columns stay as they were. There is no `cards.toml`.
- **Still HART's.** What the lettering means: the road and number matched to the roster, and `SCALE TEST` as the type Scale Test Car (`road_marks.py`). The review flags, the repository and every later stage, and the conversion of a photo to PNG. For the cards and waybills: which cars, the text and descriptions, the train card wording, the STS reading, the inventory, the party logos and the colours.
- **Checked before the switch.** On the 13 source photos and the 94 finished pictures, every crop, picker view and cut, loco picture, print copy and OCR reading was identical, pixel for pixel and word for word. The 91 fleet cards, 144 waybill labels and 6 train cards were drawn both ways and compared as PDF pages: the same text, pages and card frames.
- **What changes.** A photo with no car found gets a loose crop and the status `failed` (flag `crop-failed`); HART's code cut a sliver of the backdrop and flagged it `crop-review`. A short, wide flatcar crop is made 671 px tall; HART's code averaged the box car crops on disk and used 671 when there were none, as now. On paper, the EMPTY or FREIGHT title of a waybill sits 0.05 in higher and the three text rows of a card up to 0.006 in higher. A card with no picture says NO PHOTO, where HART's printed the mail-merge placeholder. A shipment with no code or no location stops the print; HART's printed a dash.
- **Gone.** The Word template `HART_Equipment_Card_Template.docx` has no generator any more; it stays as a finished file. The sticker sheet template is not needed: the plugin lays out its own page. The hand adjustments (pan, width, height, rotation, white balance) for 13 older photos. Those cars keep their approved pictures, and their source photos are no longer in `Images/`, so they can't be cut again.
