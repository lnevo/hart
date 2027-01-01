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

## Lanes

One after the other: they change the same files. Each keeps every built output byte-identical and the names callers import.

| Lane | What | Files left in the circle |
|---|---|---|
| L1 | Borrowed helpers: errors and `read_rows` from where they live; the device master's file names, roles and `master_path` in a low module of their own | fewer than 25 |
| L2 | Reading the device master (`load`, `index`, `user_names`) below the fact files that use it, apart from writing and checking it | to be counted |
| L3 | Track names, layer files, places, station facts and hand lists, each reading down only | to be counted |
| L4 | Checks and reports at the top: `name_report`, `check_rows`, `device_changes`, `railroad_invariants`; then `wiring` and `wiring_rows` | 0 |
