# Layout files in layers

Status: done (2027-01-01)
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

## Result (2027-01-01)

No file in the folder is in a circle, counted two ways: by the lead's script, and over every module of `hartlib` with every form of import, those inside functions too. The built panels, tables and signals are the same as before. How many test files an edit now runs was not measured again.

## Lanes

Files in any circle: 27 at the start, 0 at the end.

| Lane | What | Files left in any circle |
|---|---|---|
| L1 | Borrowed helpers from where they live; the device master's file names and roles in `device_files` and `device_rows` | 22 (#3929) |
| L2 | Reading the device master in `device_read`, below the fact files that use it | 22 (#3934; the links inside the circle went from 12 to 6) |
| L3 | `place_rows` (stations and interlockings as read) and `layer_read` (layer files as written) at the bottom | 13 (#3935) |
| L4a | The row checks below the loader; the mast name report above `hand_lists` | 4 (#3936) |
| L4b | `railroad_layers` and `wires`, below the rules and row checks that use them | 0 (#3938) |
