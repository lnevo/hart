# Model Railroad Engineer – Electrical: SOQ package

Index of the Model Railroad Engineer Electrical SOQ package: its source, builders, photographs and the frozen submitted PDF.

**Submitted 15 November 2026 and frozen.** The SOQ was emailed to the member's evaluator that day. If the evaluator asks for changes, make them as a one-off edit by hand to the PDF or the member copy, and note it here. The public build is `MRE-Electrical-SOQ.pdf` (commit 18eb9478, SHA-256 `c05a7c7d63bbafc59a56f70028820f476967306cd28dd59684bc82f77bdd56da`). The member copy (form filled, signed) is in `~/Documents/NMRA AP/submitted/`, outside the repo, SHA-256 `a01e041122d470364ab3470f1554d2649db62f38e7e164809b17a8c602ab1ed8`; it was regenerated two minutes after the emailed attachment, so its bytes may differ, and the file sent is in Mail's Sent folder. The build is kept as a record and is not run or tested (owner, 2026-11-25): its tests were removed and no check builds it.

**Not part of the pipeline (owner, 2026-11-22).** Nothing reads from this folder, and the build is not kept working against the live sources it once read (`block_lengths.csv` has since gained part rows, so its 43-section check would now fail). An evaluator's change is a one-off edit by hand. The layout documentation that grew out of the SOQ is maintained on its own at `www/behind/layout-docs.html` (`www/scripts/build_layout_docs.py`) and follows the live data (owner, 2026-11-25).

The Statement of Qualifications for the NMRA Achievement Program certificate, rebuilt 2026-11-15 as one bound PDF for review by the member's evaluator. Checklist and rules: [www/ap/index.html#electrical](../../../www/ap/index.html) (live at hartrailroad.com/ap/#electrical).

| File | What it is |
|------|------------|
| `MRE-Electrical-SOQ.pdf` | The package: ticked NMRA form, title page, contents, six short chapters (introduction, checklist, Requirements 1 to 5), landscape drawing plates D1 to D6, and Appendices A to F (labels, to-scale plan and detected sections, parts list, features not claimed, radio node grid, wiring records). Written in plain first person (owner, 2026-11-15). Tagged PDF with bookmarks. |
| `soq.html`, `soq.css` | In [`archive/code/ap-electrical/`](../../../archive/code/ap-electrical/) since 2026-12-15, kept as a reference for a future AP certification. Source of the document. Numbers, cross-references, contents and page numbers are filled in by the build. |
| `build_soq.py` | In [`archive/code/ap-electrical/`](../../../archive/code/ap-electrical/) since 2026-11-25; kept as a record, not run. Built the PDF: drawings, numbering, two Chrome print passes for page numbers, the form ticks, Keynote export of the two wiring decks, footers and bookmarks. `--html-only` writes `build/` without printing. |
| `make_drawings.py` | In [`archive/code/ap-electrical/`](../../../archive/code/ap-electrical/) since 2026-11-25; kept as a record, not run. Wrote plan clips P1 to P5 (the staging level copied from the system schematic, its own names removed, generic labels added) and drawings D1 to D6. The build also wrote P0, the staging level to scale from `www/build/track-plan.html`. |
| `PHOTO_PUNCH_LIST.md` | In [`archive/history/docs/ap/electrical/`](../../../archive/history/docs/ap/electrical/PHOTO_PUNCH_LIST.md): the photographs the SOQ needed, all in it since 2026-11-15. |
| `photos/` | Photographs used, downsized from `media/photos-layout` (IMG_7226, 7471, 7813, 8070, 8414, 8415, 8940, 8947, 8954, 9231, 9288). |
| `MRE-Electrical-SOQ-form.pdf` | The blank NMRA 2025 fillable form. The build ticks the claimed items and fills Region and Division only. |
| Tests | Removed 2026-11-25 (`test_build_soq.py`, `test_make_drawings.py`; git history keeps them): the SOQ is frozen and its build is not kept working. |

How it was built (Mac, record only; it refuses to build): `/Users/lnevo/hart/.venv/bin/python archive/code/ap-electrical/build_soq.py`. It needed Google Chrome, Keynote and PyMuPDF (in the root `.venv`).

## Claims

- Requirement 1 on the staging level and helix: DCC; 43 gapped and detected sections in six protected districts; reverse loop RS-2 (K-1 / K-2) and RS-1 (Main West); passing siding Scale (Switch 5 to 7, owner-confirmed 2026-11-15; West Ext beside East Lead is named as a second passing place); engine storage EH-1 to EH-3; yard S-R to S-4 with Barn as its lead.
- Requirement 2: Turnout (powered frogs through the MP4 contact), Crossover (7, 23, 35), Other (two reversing sections on auto-reversers).
- Requirement 3: (a) turnout position, (b) track occupancy, (v) the LCOS-to-MQTT bridge (owner's choice, 2026-11-15). CTC, computer control, computerized block detection and computerized operation are listed in Appendix D, not ticked.

The document uses generic labels (RS-1, Y1–Y5, E1–E3 and so on); Appendix A maps them to the layout's names. The drawings are kept apart from the railroad's own schematics and wiring docs (owner, 2026-11-14).

Owner facts (2026-11-15): the bus or an auto-reverser feeds a DNCT2B's rail input (both rails), each of its two outputs feeds one section's feeders, and a DNCTA links up to four DNCT2Bs to a client node (D2, D5); RS-2 is K-1 and K-2, on the two outputs of one DNCT2B, and they change polarity together (D5). A crossover's two position contacts are wired in series to one N/R input pair, so the panel shows Inconsistent when the halves disagree (drawing D4, confirmed by the owner against the wiring 2026-11-15). The AR-10 is an NCE AR10 and RS-2 is on a DCC Specialties PSXX-AR; one TCS B-106 booster is installed, a second is planned if needed (the wiring deck's power district page shows the planned B2).

## Open before submission

All photographs are in (punch list complete, 2026-11-15).

1. Member details: filled 2026-11-15 (form and the title page's Member line) from `~/Documents/NMRA AP/soq-member.toml` with `build_soq.py --member`. Run it again after every rebuild so the private copy matches; it refuses a stale PDF and anything inside a git checkout.
2. The witness visit and the evaluator's signature (SOQ submitted 2026-11-15).

Sources: `docs/wiring/Layout Documentation.pptx` and `docs/wiring/Wiring_Schematic.pptx` (inventory v86), `docs/ops/schematic-system-draft.svg`, `jmri/layouts/hart/data/block_lengths.csv`, `www/build/track-plan.html`, `external/lcos-bridge` (bridge facts), form from nmra.org/electrical.
