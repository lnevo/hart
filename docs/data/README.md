# Data masters

`entities.csv` lists each kind of record on the layout and says which one file in this repo is the master.

## Columns of `entities.csv`

- `kind`: the kind of record, such as loco, industry or block.
- `key`: the column whose value names one record. It is assigned once and never reused, and it does not depend on row order or on a public name.
- `master`: the one repo file that owns the records. A change to a record is made here first.
- `copies`: other repo files that hold the same records, such as a column in another file or a file built from the master. Each copy is built from the master or checked against it.
- `outside_tools`: programs that keep their own copy of the records, such as STS, Operations Pro, JMRI, DecoderPro, CATS and the website.
- `wins_in_session`: which side is right while the layout is operating. Identity and design data come from the repo. State that the layout creates, such as where a car is, comes from the tool that records it.

Items inside a cell are separated by `;`. A cell that holds a comma is in double quotes, so every row keeps its six columns.

## Master and copy

A master is the file a person edits. A copy is never edited by hand. A copy in the repo is written from the master by a script, or a check fails when it disagrees. A copy in an outside tool is brought into line by a reconcile step (phase 2 of ADR-039).

A spreadsheet, a slide deck or a JSON file for the site is never a master. It is written from the masters.

## Masters the owner chose (2026-11-25)

- **Locos:** `ops/hart-ops/data/locos.csv`, extended to every loco that runs. The engine rosters and the `engine` column of the train list are copies.
- **Decoder settings (2026-11-26):** the DecoderPro roster in `jmri/layouts/hart/roster/` (ADR-039 amendment). `locos.csv`'s `dcc_address` and `long_address` are its copies.
- **Industries:** a new `ops/hart-ops/data/industries.csv` (`industry_id`, name, public name, slug, and the public `blurb`, added by the owner later the same day). `spot_assignments.csv` stays the master for spots and refers to `industry_id`.
- **Trains:** a new `ops/hart-ops/data/trains.csv`, keyed on `train_symbol`. `cats/data/hart_trains.csv` is built from it for CATS, and the site reads it.
- **Crew jobs and their text:** a new `ops/hart-ops/data/crew.json` (crew jobs keyed on `code`, destination colors keyed on `id`, TT-23, the spot sheet, EQ-01 and the station map text). `www/data/crew.json` and the crew, YM-01, DS-01 and EQ-01 docx are built from it; the spot sheet's industry names come from `industries.csv`.
- **Stations and control points:** two files with new ids. `schematic/stations.csv` owns stations (`station_id`) and `schematic/interlockings.csv` owns control points (`cp_id`). Every `cp` cell then holds ids.

## Retiring a key

A key is given once and never reused. To rename, merge, split or remove a record, add a row to `retired_keys.csv` in the same change: the `kind` as this catalogue names it, the `old_key`, the `new_key` it became (empty when it was removed or split with no one successor), the `date`, the `commit` (empty until the change is committed) and a `note` saying why. A key of several columns is written with `/` between its values (`2/switch:35`). The `data-schemas` step (`tools/ops/retired_keys.py`, run by `check_data.py`) fails when a master holds a key listed as retired for its kind, and when a key a master held at the merge base of `origin/main` is gone with no row. Only the masters of a kind here are checked; a master that went from one file to a pair, or back, is read at the base in its old shape. Rows are kept: the step fails when a row of the base is gone or its `new_key` changed. To bring a renamed key back to the same record, rename the record back, delete the old row and add a row retiring the `new_key`; the step checks that the master holds the old key again and no longer holds the `new_key`. A row whose `new_key` is empty stays.

## Railroad data in code

A table typed into a script that holds the railroad's own names is a copy of a master or a fact with no master.
`tools/audit/check_hand_tables.py` (job `hand-tables`) fails on a new one: it takes the names from the key and name
columns of every CSV master in `entities.csv` (`hartlib.hand_tables`), so a new master here widens the check. It
measures against the base commit: a railroad table may not be added, and when the entries of the counted tables rise in
total, each one that grew fails. Code settings and tables of sentences (a guard's rules) are not counted; a table that
was railroad at the base is counted as railroad after its names are dropped. Entries moved from one file to another
pass, and one table may grow while another shrinks by as much: the rule is on the total by design.
`python3 tools/audit/check_hand_tables.py --list` prints every table it finds, with its class and why.

The owner's review set the rule for the rest: a table stays in code unless its values are re-used by another table, a
master or a copy elsewhere, so moving does not make a data file for one script. A table other scripts already import
is one source and stays. The tables the owner marked move during the review stay move whatever their reason says. Where tables in several files
are the same table, they become one shared source: for tables only the website's JavaScript reads, a shared file under
`www/js/`, as `game-engine.js` is, not a CSV with a build step (the track warrant form is `www/js/track-warrant.js`).
Tables of a parked feature (Entry/Exit, the Dispatcher System, the USS CTC machine; `hartlib.parked`) and Jython
that runs inside JMRI (it cannot import hartlib) stay in code until the feature is unparked; so do a game's own story
text and the tables the owner kept because no other file re-uses them. Tables that are different selections of the same things stay apart, and a test holds their names together: the
Chartiers stations of `www/play/road-engine.js` ST, `pir.js` POINTS and `warrant.js`' form choices
(`www/scripts/tests/play_through_test.js`).

Which script writes or reads a given file is in the pipeline map: `python3 tools/ops/pipeline_query.py node <path>`. The rule is in [ADR-039](../../wiki/decisions/ADR-039-data-masters-in-git.md).
