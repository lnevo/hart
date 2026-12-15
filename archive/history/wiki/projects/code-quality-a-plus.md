# Code quality to A+ (2026-12-11)

Status: done (2026-12-12)

Goal: Lift the code card from A (9.558) to A+ (9.6, grade point 3.84) by fixing the penalties the grader names in files no other project changes, without gaming the grader. Reached: A+ 9.702 at `104d139f97fa` (Q8). Q7 moved to repo-trim.

## Baseline (2026-12-11, `dbc7e9458`)

`report_cards.py files` over every graded file: 798 files, 189,721 lines, grade point 3.823 (9.558), 24 C and D files. A+ needs about 3,150 more grade-point-lines; the lanes below hold about 10,800.

| Penalty | Grade-point-lines lost |
|---|---|
| Too many arguments | 9,049 |
| Complexity | 6,022 |
| Habits | 5,740 |
| Over the size limit | 4,995 |
| Untyped | 3,002 |
| Long defs | 2,558 |
| Swallowed errors | 1,618 |
| Untested | 521 |

## Left to repo-trim and the other projects

Read [repo-trim](../../../../wiki/projects/repo-trim.md) before adding a lane here. This project does not touch:

- **repo-trim moves and seams:** everything under `jmri/layouts/hart/scripts/` (J1 and J2 move the CPython tools and speedmatch), `tools/signal_twin/` (M2), `factory/status/work.py`, `factory/agent/lanes.py` and `factory/repo/orient.py` (F1), `cats_panel.py`, `device_map_staging.py` and `device_map_masts.py` (X1, X2), `.claude/hooks/shell_parse.py` (X3), `hand_tables.py` and `check_hand_tables.py` (W2), `factory/ci/changed_kind.py`, and any check F2 retires.
- **repo-trim's test work:** no test is cut, moved or folded here (M1, T2–T6). A lane adds a test only for a changed function that has none.
- **repo-trim's dead code (S1):** a lane that finds a dead function reports it in its PR body for S1, and does not delete it.
- **process-followups:** `factory/agent/ready*.py`, `factory/agent/triage.py`, `factory/agent/report_cards*.py` (the grader itself), `.claude/hooks/subagent_guard.py`.
- **pipeline-clarity:** `www/scripts/site_views.py`, `ops/hart-ops/card_pipeline/site_gallery.py`, `jmri/build/schematic/publish_draft.py`, `evolution.py`.
- **Every lane:** `Makefile`, `factory/pipeline/checks.toml`, `factory/check.sh`, `wiki/home.md`, `factory/audit/boundaries_baseline.csv`.

The worst files left out this way (`work.py` 2.20, `changed_kind.py` 2.75, `pom_guard.py` 2.76, about 6,200 grade-point-lines under `jmri/layouts/hart/scripts/`) come back as Q7 once repo-trim has moved them.

## How lanes work

- One named agent per lane, in its own worktree; it ships with `make ready`, and the lead lands the PR with `make land` after `make sync-main`.
- Before and after, the lane runs `python3 factory/agent/report_cards.py files <paths>` and pastes both grades into the PR body. It exits 1 if any file or the set grades lower; a lane never lands a drop.
- A fix counts only if the code is better for a reader:
  - no `noqa`, ruff config, rubric or threshold change; nothing moved to parked or excluded;
  - too many arguments: group the ones that travel together into a real domain type (a frozen dataclass or NamedTuple), never `**kwargs`, a dict bag or `*args`;
  - complexity and long defs: split into named steps that each do one thing; never a table of lambdas that hides the branches;
  - habits and swallowed errors: by `tools/AGENTS.md`; a swallowed error is logged or narrowed, not hidden;
  - no new habits: copied helpers, dated notes, `from None`, `sys.exit` in library code, more comments than at the base.
- **Proof of no change:** existing tests pass unedited unless a test pinned a private signature; the lane's outputs are byte-identical by `make snapshot` at base and head and its compare (heavy slot, about 4 minutes; on Windows when the Mac is full). The PR body shows the compare.
- Each PR gets `/code-review medium` (high for `land.py` and `ci_pass.py`). Every finding goes through `finding-verifier` before it is fixed.
- No lane deploys, acts on a layout host, publishes to MQTT or pushes to STS (R1, R2, R3).
- Each PR body starts "Lane <id> of archive/history/wiki/projects/code-quality-a-plus.md" and ends "Ready: <head sha>, review done" when ready. Lane agents don't edit this page; the lead updates the rows.

## Lanes

| Lane | Work | Agent | Starts after | Grade-point-lines | PR | State |
|---|---|---|---|---|---|---|
| Q1 | Ops publications: `hart_pub_helpers.py`, `rebuild_station_map.py`, `hart_pub_styles.py`, `station_compass.py`, `rebuild_crew_instructions.py` (mostly too many arguments) | tool-fixer | desk's go | 1,828 (5 files at 3.043) | #2331 | merged: 3.044 → 3.996 |
| Q2 | Ops card pipeline and STS: `crop_span.py`, `process_car_images.py`, `card_template_docx.py`, `intake_stages.py`, `drift_kinds/waybill.py`, `sts/sts_push.py` (split, below), `sts/sts_snapshot.py` | tool-fixer | Q1 (same domain's outputs) | 2,108 (7 at 3.366) | #2370 | merged: 3.371 → 3.934; `sts_push.py` split into `sts_plan.py` (read-only plan, 397) and `sts_push.py` (live apply, 438) |
| Q3 | Site build scripts: `build_layout_index.py`, `portal_search_index.py`, `check_portal_build.py`, `serve_portal.py`, `tables_page.py` (split, below), `portal_nojs_library.py`, `portal_photos.py`, `portal_nojs_crew.py`, `wiring_inventory.py`; folds `portal_nojs_shelf.py` with `portal_nojs_photos.py` (taken from repo-trim's S3) | site-builder | desk's go | 2,412 (9 at 3.528) | #2338 | merged: 3.548 → 3.939; `tables_page.py` split into `tables_facts.py` (readers, 517) and `tables_page.py` (writers, 254) |
| Q4 | Schematic files outside repo-trim's seams: `staging_device_map.py` (split, below), `mast_plan.py`, `panel_stamps.py`, `plan_lengths.py`, `pi_dialog.py`, `device_map_level_masts.py`, `jmri/build/anyrail/levels_page.py` (split, below; keep `check_site`'s `levels_svg --check` call working) | schematic-builder | not while X1 or X2 runs (shared folder) | 1,849 (7 at 3.557) | #2396 | merged: each file 3.89 or better (set 3.658 → 3.915 with its callers); `staging_device_map.py` split into `staging_keys.py` (pure keys, 216) and `staging_device_map.py` (readers and rows, 546); `levels_page.py` into `levels_facts.py` (reading and checking, 320) and `levels_page.py` (figures, HTML, CLI, 510); one `plan()` call in `device_map_masts.py` changed (repo-trim's lead agreed) |
| Q5 | Factory files outside F1 and F2: `factory/status/build.py`, `ux_changed.py`, `ux_measure.py`, `factory/audit/traced.py`, `land.py` | process-engineer, high review for `land.py` | F2 (#2300) and CM-3, both merged | 1,529 (5 at 3.287) | #2386 | merged: 3.29 → 3.749; `build.py` 2.90 and `land.py` 3.71 accepted short (below) |
| Q6 | Control: `tools/hosts/deploy/ci_pass.py` (the deploy gate), `hartlib/control/hosts.py` (habits), `tools/hosts/mac/dispatcher/route_table.py`; joins `tools/hosts/deploy/ci_log.py` into `ci_pass.py` (taken from repo-trim's S3) | tool-fixer, high review | desk's go | 1,070 (3 at 3.068) | #2354 | merged: 3.087 → 3.945 |
| Q7 | The files repo-trim moved, graded where they now live: speedmatch, the CPython tools from `jmri/layouts/hart/scripts`, `signal_twin`, `work.py` if F1 leaves it low | moved to repo-trim (its page, wave 3) | J1, J2, M2, F1 | about 8,000 | | moved (desk, 2026-12-12) |
| Q8 | Rescore the code card on origin/main; this page's result | lead | Q1–Q6 | | #2432 | A+ 9.702 (+0.159), recorded by `report_cards_v2.py record --card code` |

Q1, Q3 and Q6 touch separate domains and can run together when slots allow. Q2 follows Q1 because both regenerate the publications in the snapshot. Only one lane runs while the Mac has one editing slot.

**Splits taken from repo-trim (desk, 2026-12-11).** Four files over 700 lines that repo-trim's split waves would have reached are split here instead: `sts_push.py` (Q2), `tables_page.py` (Q3), `staging_device_map.py` and `levels_page.py` (Q4). Each lane:

- splits its file at a real seam, confirmed against the call graph, to at most 600 lines (repo-trim's D11);
- shows `make snapshot` byte-identical;
- tells the repo-trim lead when its PR lands, as the split counts toward both projects.

## Next

**Closing (2026-12-12, lead code-quality).** Q8 recorded the result: the code card is **A+ 9.702** (grade point 3.881) at `104d139f97fa`, up from A 9.558 at the baseline. C and D files went from 24 to 12, and A-range files from 688 to 751 of 817 (#2432). Q7 moved to repo-trim's page as a wave-3 row after J1, J2, M2 and F1 (desk, 2026-12-12), so nothing of this project is left open. The text below is the hand-off history.


Hand-off (2026-12-12, 07:05): lead hart-61 (context about 75%) hands over to the spare the desk named (the cleared session "process-followups lead"). Run `make takeover PROJECT=code-quality-a-plus`. Nothing of this project is running: no lane agent, no open PR, no background job.

- **Done:** Q1 #2331, Q3 #2338, Q6 #2354, and this page (#2314, #2320). The three lanes raised 21 files from about 3.3 to about 3.96. Repo-trim's lead ("Free session dispatcher routing") has had the `tables_page` split and the dead code the lanes found, for its S1: `add_masthead`, `add_numbered_items`, `add_bullet_items`, `add_heading` and `fill_row` in `hart_pub_helpers.py`; `PARKED_NOTE` and `SETTINGS` in `tables_page.py`; `route_table._onward`'s unused `panel` argument.
- **Merged under hart-61:** Q2 #2370, Q5 #2386, Q4 #2396 (07:00), and this page (#2378, #2393). The two splits counted for repo-trim; its lead knows. Dead code for its S1 from Q4: `panel_stamps.PLUGIN`.
- **Q2 detail** (#2370, 03:53). The lead verified the review, fixed two confirmed findings on the PR and compared snapshots from pushed commits. pipeline-clarity (CO-L1, CO-L2, CO-L4) and repo-trim (the split, two dead patterns for S1) were told.
- **Next, one at a time on this project's round-robin turn** (the desk's queue, `~/.cache/hart/desk-queue.md`; launch when `make capacity` passes and `make inflight` shows no overlap, with no separate go):
  1. Q4: merged (#2396); the panels step ran on both sides of its snapshot.
  2. Q5: merged (#2386). Left for a later lane: `build.py`'s root-climb and two `sys.path.insert` habits. The portal build runs origin/main's code from `~/.cache/hart/status-code/<sha>`, which has no `jmri/`, so hartlib must come from the checkout; which hartlib the extracted build uses is a design choice. `land.py`'s two broad catches and `build.py`'s `portal_notice` catch are pinned by tests.
  3. Q7: after repo-trim's J1, J2, M2 and F1 (check its page; write the brief then). The desk said to launch nothing new before the hand-off.
  4. Q8: the rescore.
- **Overnight (desk, 00:50):** the owner is asleep. Park owner questions and previews, and make no deletions, deploys or live writes. Hand off near 70% context.

Lessons so far:

- **The snapshot can skip the panels step.** Q5's snapshot skipped it on both sides because the schematic-maps plugin was not checked out at its pinned commit, and the compare still matched. Read the step list, not only the match: a lane whose files feed the panels has no proof until that step runs.

- **`report_cards.py files` counts only the tests it is given.** `sts_plan.py` showed 3.89 ("untested") alone and 3.99 with `tests/test_sts_plan.py` named too. Name a lane's test files in both grade runs.
- **A snapshot compare proves only a pushed commit.** Q2's agent snapshotted a working tree with uncommitted files; the lead re-ran both sides with `REV=`.

- **Triage hits the process ceiling.** `make triage` waited 30 minutes at the 8-Claude ceiling on Q1 and Q6 and verified nothing. F33 (#2336) changed `make capacity` to count only busy sessions; check that triage does too. Until then, a lane fixes no unverified finding, and the lead reads the findings before landing.
- **A lane's own test run can mislead.** Q6's `tools/hosts` suite shows 89 failures and 5 errors in a worktree without submodules. The merge base shows the same, so compare against the base before blaming the PR.
- **Give lanes a body file name of their own, and have them put the real sha in the Ready line.** Q6 wrote "head as pushed", and the lead had to fix it.
- **`hosts.py` now raises `HostSettingError`, a `SystemExit` subclass,** where it called `sys.exit`. Callers behave the same. Q8 should note it in case a reviewer counts it as grading around the habit.
- **Wiki rows still naming `ci_log`:** `platform-modularity-retro.md` (history, keep) and its row in `pipeline-clarity-lone-scripts.csv` (mark it done).

### Q2 brief (as launched)

Lane Q2 of archive/history/wiki/projects/code-quality-a-plus.md: raise the code grade of the Ops card pipeline and STS files without changing behaviour, and split sts_push.py. Write your PR body to a file of your own, named q2-body.md, in your scratchpad.

Files (grade at 2026-12-11 dbc7e9458, lines; what costs points). Re-measure at origin/main first:
- ops/hart-ops/card_pipeline/crop_span.py: 2.79, 437 (args 1.08, complexity, long defs)
- ops/hart-ops/card_pipeline/process_car_images.py: 3.32, 540 (complexity 0.6, long defs, size)
- ops/hart-ops/card_pipeline/card_template_docx.py: 3.55, 424 (args)
- ops/hart-ops/card_pipeline/intake_stages.py: 3.67, 560 (complexity, long defs, swallowed)
- ops/hart-ops/card_pipeline/drift_kinds/waybill.py: 3.10, 187 (args 0.9)
- ops/hart-ops/sts/sts_push.py: 3.37, 767 (size, long defs, args). Split it as described below.
- ops/hart-ops/sts/sts_snapshot.py: 3.55, 410 (args)
Together: about 3,325 lines at 3.366, about 2,100 grade-point-lines lost. Target: each file 3.8 or better.

**Split sts_push.py** to at most 600 lines at a real seam, confirmed against the call graph (the Dispatch desk moved this from repo-trim's split waves). A likely seam:
- **Plan building**, read-only from a snapshot and the masters: `Change`, `Plan`, `PlanState`, `location_*`, `station_update`, `retire`, the `shipment_*` helpers, `create_change`, `update_change`, `kind_changes`, `plan_from`, `describe`, `print_plan`.
- **Applying to the live STS:** `check_target`, the tokens, `stack_routes`, `hold_back`, `apply`, `review`, `main`.

Name the seam in the PR body. Keep `python3 ops/hart-ops/sts/sts_push.py` working with the same arguments and output, and keep every name its tests and `factory/pipeline/map/{ops,control}.toml` use (update the map boxes for the new file).

Safety (R1, R2, R3, R31):
- Never run sts_push against a live STS. No push, no `--apply`, nothing that writes.
- Prove the plan is unchanged offline: run the plan/dry-run path against a repo snapshot fixture (tests/sts_push_fixtures.py, or a tracked snapshot) at base and head, and show identical output.
- Do not ssh to the Pi or Windows, publish to MQTT, or deploy.

Before you start and before ready:
- Run `~/.cache/hart/venv-3.15/bin/python factory/agent/report_cards.py files <every file you change, add or delete>`. It exits 1 if any file or the set grades lower. Paste both runs in the PR body.
- Run the ops tests with the ops venv (the Q1 lane found `make test` there may use a Python without docx; use the venv that has it and say which). They must pass unedited unless a test pinned a private signature or imports a moved name.
- Run `make snapshot DIR=<empty dir> REV=origin/main` and `make snapshot DIR=<another empty dir>` on your head, then the compare. Car card outputs and publications must match. Say so if the panels step was skipped on both sides. The snapshot holds a heavy slot: wait for `make capacity CAN=heavy`, don't skip it.

How to fix:
- Too many arguments: group the ones that travel together (a crop box, image paths, a card's facts) into a frozen dataclass or NamedTuple. Never **kwargs, a dict bag or *args.
- Complexity and long defs: split into named steps that each do one thing. Never a table of lambdas that hides the branches.
- Swallowed errors: narrow them or report them.
- No noqa, ruff config, rubric or threshold change. No new habits from tools/AGENTS.md: copied helpers, dated notes, `from None`, sys.exit in library code, more comments than at the base.
- Callers of a changed signature change in the same PR (`git grep`).
- A changed function with no test gets one.

Leave alone:
- `ops/hart-ops/card_pipeline/site_gallery.py` (pipeline-clarity) and any card_pipeline file not listed above. car-cards-optimize's lanes wait for this PR and will change them after.
- Any test cut, move or fold, and any dead-code delete. These are repo-trim's: list dead code in the PR body for its S1 lane.
- `Makefile`, `factory/pipeline/checks.toml`, `factory/check.sh`, `wiki/home.md`, the project page.
- Merge rule (until CM-3): never merge `factory/audit/boundaries_baseline.csv` by hand; rebuild it with `check_boundaries.py --list`.

Ship:
- Run `make ready`. It now merges main itself and refuses to re-push a red. The body starts with "Lane Q2 of archive/history/wiki/projects/code-quality-a-plus.md".
- Review: run `/code-review medium`. Write the findings to a file and run `make triage PR=<n> FINDINGS=<file>`. Fix only what it confirms, push, and end the body "Ready: <the actual head sha>, review done". If triage cannot run, say so in the body, list the findings, and fix none.
- Don't land. Report the PR number, both grade runs, the split's seam, the offline plan proof and the snapshot compare.

## Retro

Agent outcomes: 2026-12-11 to 2026-12-12, counted by time, not by project: 204 lane PRs closed, 203 merged (1 re-landed, 14 lanes in a series), 1 closed unmerged; first-time share 0.99; 287 guard blocks, 273 real and 14 false (7.0 a day); 24 review findings, 18 confirmed by finding-verifier (share 0.75); 0 turn-limit stops.

What worked:

- Lanes split by domain, each with a written brief, two grade runs and a snapshot compare, raised 36 files from about 3.3 to about 3.9 with no behaviour change found after merge (Q1–Q6). The code card went from A 9.558 to A+ 9.702 (#2432).
- Taking the four oversized splits from repo-trim's waves (desk, 2026-12-11) let each split land together with its grade work, and each counted toward both projects.
- Running the measure through `capacity.py heavy -- ...` queued it for the heavy slot. Polling `make capacity` lost the slot over and over to test runs.

What to fix, each a lane, a PR or none:

- #2425: the rescore workflow wrote the code point by hand on a 486-file subset, with no `method` or provenance. `.claude/workflows/rescore.js` should call `report_cards_v2.py record --card code` as it already does for ux (reported to the desk for process-followups).
- #2336: `make triage` waited at the process ceiling and verified nothing on Q1, Q6 and Q8; F33 changed `make capacity` to count only busy sessions, and triage should count the same way.
- The snapshot compare passed on Q5 while skipping the panels step on both sides; the briefs now say to read the step list, and Q7's brief on repo-trim's page carries the lesson: none.
