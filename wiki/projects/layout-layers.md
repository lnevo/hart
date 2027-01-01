# Layout files in layers

Status: active (2027-01-01)
Goal: 25 of the 57 files in `tools/hartlib/src/hartlib/layout/` read each other in a circle, so an edit to any of them can affect all of them and runs 238 test files. Put them in layers, each reading only the ones below it.

Done when no circle is left and the built panels, tables and signals are the same as before.

## Decisions (owner, 2027-01-01)

- This is a project. Done is no circles; splitting track names further to run fewer tests is not part of it.
- The measure is the number of files in a circle, counted by the lead after each PR. No check is added for it.
- No backlog item is paired with it.

## What was found

- Count on 2027-01-01 (`68967f5f3`): 25 files and 8,346 lines in one circle, and a second circle of 2 files (`wiring`, `wiring_rows`).
- The imports at the top of the files make no circle. All of it comes from 24 imports inside functions or for types only, 21 of which point up.
- 13 of those point at `devices`. The low files want a file name, the list of roles, or `load` and `user_names`, and get the whole device master with its writers and checks.
- Some borrow only an error class or the CSV reader, which `core.errors` and `fact_rows` already hold.
- Speed is a small part of it: with all 24 gone, last week's merges would have run about 2% fewer test seconds. An edit to `hand_lists` would go from 238 test files to about 116; `track_names` stays near 233, because those tests use it.

## Next

1. L2, one `schematic-builder` worker, then L3, then L4. The brief of L1 worked as it was: what each deferred import uses, what belongs to a later lane, `make static`, `make panels CHECK=1`, `make ready`.
2. L2's list: `railroad_facts.read_lower_level_rows` (`load`, `place`), `switch_rows.switch_names` (`user_names`), `hand_lists` (`user_names`, four places), `device_map_facts` (`device_map_lines`, `index`, `load`), `master_lookup` (`index`, `row_text`), `level_masts.name_report` (`load`). `block_lengths.plan_blocks` also loads the master but is in no circle now. `device_read`, which holds the loading, takes `railroad_facts` from above it.
3. L3's list: `places._switch_places` reads `railroad_facts` (`read_desk_areas`, `read_interlockings`), `station_facts` reads `hand_lists` (`half_letters`), and the pair `track_names` and `layer_files`. `track_names.owner_names` defers `permanent_numbers` with an out-of-date comment; it is in no circle.
4. L4's list: `device_schema` and `device_row_checks`, `device_writes` and `device_changes`, `devices` and `level_masts.name_report`, the pair `railroad` and `railroad_invariants`, the pair `wiring` and `wiring_rows`.
5. Count again after each PR with `python3 ~/.cache/hart/layout-layers/count_circles.py` (on the lead's Mac; it reads the main checkout).

## Lanes

Files in any circle: 27 at the start, 22 after L1 (one circle of 16 and three pairs).

One after the other: they change the same files. Each keeps every built output byte-identical and the names callers import.

| Lane | What | Files left in the circle |
|---|---|---|
| L1 | Borrowed helpers: errors and `read_rows` from where they live; the device master's file names, roles and `master_path` in a low module of their own | 16 (done, #3929) |
| L2 | Reading the device master (`load`, `index`, `user_names`) below the fact files that use it, apart from writing and checking it | to be counted |
| L3 | Track names, layer files, places, station facts and hand lists, each reading down only | to be counted |
| L4 | Checks and reports at the top: `name_report`, `check_rows`, `device_changes`, `railroad_invariants`; then `wiring` and `wiring_rows` | 0 |
