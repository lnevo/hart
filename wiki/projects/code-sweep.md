# Code sweep: size limits and the lowest grades (2026-12-08)

Status: done (2026-12-08)

Goal: clear what the project card's Organization area and the code card still name. On 2026-12-08 the owner asked for it after asking whether the project card's notes still held ("4 Python files over 1,000 lines ... 32 C and D files"). Then the code card and the project card are rescored, method unchanged.

Where it stands at `afa746da` (main, 2026-12-08):

- Python files over 1,000 lines, tests left out: 3 (4 on 12-07). `railroad_facts.py` is already split, now 551 lines. Still over: `jmri/layouts/hart/scripts/gen_ctc_track_plan.py` 1,395 (parked, not graded), `tools/hartlib/src/hartlib/layout/devices.py` 1,258 and `jmri/layouts/hart/scripts/speedmatch/analyze.py` 1,063.
- Source files over the 800-line limit (`check_py_sizes.py`): 10, and 26 test files. The other 7 source files: `docs/wiring/scripts/lcos_head_rules.py` 972, `tools/promo/tiktok_promo.py` 963, `jmri/layouts/hart/scripts/check_bean_comments.py` 919, `tools/agent/ready.py` 892, `tools/ops/orient.py` 880, `jmri/layouts/hart/scripts/speedmatch/dashboard/dashstate.py` 833 and `tools/hartlib/src/hartlib/operations.py` 817.
- Close to the limit: `www/scripts/portal_nojs_crew.py` 784 and `www/scripts/tests/test_portal_nojs.py` 780.
- C and D files, automatic grader: 7 of 694 (32 of 656 on 12-07, a different scale). They are `infer_block_lengths.py` 2.30, `ops/hart-ops/sts/sts_push.py` 2.58, `speedmatch/analyze.py` 2.58, `jmri/scripts/sml_events.py` 2.58, `tools/schematic/build_device_map.py` 2.60, `docs/ops/session4/make_signs.py` 2.60 and `tools/schematic/device_map_schematic.py` 2.69.

## Lanes

| Lane | Job | Owns | Starts after | Agent, review |
|---|---|---|---|---|
| S1 Over 1,000 | Split `gen_ctc_track_plan.py`, `hartlib/devices.py` and `speedmatch/analyze.py` under 800 lines each, behaviour unchanged. Show it: the outputs each one builds are byte-identical before and after (for `gen_ctc_track_plan.py`, the CTC plan it writes; for `devices.py`, `make device-map` and the tables build). `analyze.py` is also a C file: raise its grade in the same lane. | the three files and the modules split out of them, their tests | this page | `schematic-builder` for `devices.py`, `tool-fixer` for the other two; high review |
| S2 Over 800, source | The other 7 source files over 800 lines, each under its limit, behaviour unchanged; the two near the limit get room (each under 700). | the 9 files and the modules split out of them | this page | `tool-fixer`, `site-builder` for the two `www/scripts` files; low review |
| S3 C and D files | Raise the other 6 C and D files to B or better on the grader (`python3 tools/agent/report_cards.py files <paths>` before and after), behaviour unchanged, a test for each script that has none. | the 6 files, their tests | this page | `tool-fixer`, `schematic-builder` for the two `tools/schematic` files; high review for `sts_push.py` (it writes to STS; the lane runs no push) |
| S4 Over 800, tests | The 26 test files over 800 lines split by subject, no test lost (the count of tests the same before and after). | the 26 test files | S1 to S3 (they touch some of the same tests) | `tool-fixer`; low review |
| S5 Rescore | The code card, then the project card, from `origin/main`, with the rescore workflow and the method of 12-07 and 12-08, except that the grader's number is taken as measured with no bias correction (owner, 2026-12-08; R57). | `docs/report-cards/scores.json`, `wiki/report-cards.md` | S1 to S4 | rescore workflow |

## Rules for the lanes

- No behaviour changes. A split keeps every public name importable from where it was, or changes every caller in the same PR.
- Check each PR's grade with `python3 tools/agent/report_cards.py files <paths>` before it lands: the code card's margin over A- is small, and a split that lowers a file's grade counts against it.
- No lane deploys, runs a layout host, or pushes to STS.
- A lane edits only the files in its row and opens its own PR from its own worktree. Fix rounds use the lane workflow with `apply: true` when the brief carries work.

## Result (2026-12-08)

S1 to S4 landed in 13 PRs (#1955, #1956, #1958, #1959, #1960, #1961, #1962, #1963, #1964, #1965, #1966, #1967), with S6 in #1957. No graded `.py` file is over 800 lines, and the 7 C and D files are B or better. S5 (#1970): code A 9.5 (was 9.41), project A- 9.2, no slip.

Learned: one lane workflow per lane. With five lanes in one run, four ready PRs waited about 40 minutes for the fifth, and their ETAs passed.

Loose ends, looked into on 2026-12-08:

- The 2 failed CI runs were on lane branches and were fixed in the same PRs before they merged: S6 (#1957), a test that expected a same-day ETA and failed when +50 minutes crossed midnight (the test now accepts a date); S4b (#1964), `test_eta_ship` read `SLUG` from the split `test_land` (it now imports `land_case`). `make ready` ran neither on the Mac, since it runs only the tests that match the changed files; `tools/ci/github_parity.py` keeps what only GitHub caught.
- The 2 "re-landed" lane PRs are second PRs of a lane, not failed lands: #1761 (SH-L3, the crew-call bump after #1758) and #1804 (the process-reset rescore under `Lane: process-reset P-L53`). `agent_outcomes.py` counts any second merged PR with the same Lane line.
- The 17 turn-limit stops are 12-02 to 12-05; the 11 of 12-04 hit limits of 30 to 80 turns, since raised to 150 and 300. None since 12-06.
- `POM_GUARD.md` now lists the four split test files and the coordinate skill says to start one `lane` run per lane.
