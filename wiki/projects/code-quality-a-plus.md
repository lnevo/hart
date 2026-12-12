# Code quality to A+ (2026-12-11)

Status: active (lanes written 2026-12-11). Lanes start as edit slots free up, in the Dispatch desk's slot order.
Lead: Code quality project planning, since 2026-12-11 20:37

Goal: Lift the code card from A (9.558) to A+ (9.6 or more, grade point 3.84) by fixing the penalties the grader names in the files no other project is changing, without gaming the grader. The card is the scoreboard: R62 records the day's best full run on origin/main, so each landed lane shows up the same day.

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

Read [repo-trim](repo-trim.md) before adding a lane here. This project does not touch:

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
- Each PR body starts "Lane <id> of wiki/projects/code-quality-a-plus.md" and ends "Ready: <head sha>, review done" when ready. Lane agents don't edit this page; the lead updates the rows.

## Lanes

| Lane | Work | Agent | Starts after | Grade-point-lines | PR | State |
|---|---|---|---|---|---|---|
| Q1 | Ops publications: `hart_pub_helpers.py`, `rebuild_station_map.py`, `hart_pub_styles.py`, `station_compass.py`, `rebuild_crew_instructions.py` (mostly too many arguments) | tool-fixer | desk's go | 1,828 (5 files at 3.043) | | running since 21:00, PR ETA 22:30 |
| Q2 | Ops card pipeline and STS: `crop_span.py`, `process_car_images.py`, `card_template_docx.py`, `intake_stages.py`, `drift_kinds/waybill.py`, `sts/sts_push.py` (split, below), `sts/sts_snapshot.py` | tool-fixer | Q1 (same domain's outputs) | 2,108 (7 at 3.366) | | |
| Q3 | Site build scripts: `build_layout_index.py`, `portal_search_index.py`, `check_portal_build.py`, `serve_portal.py`, `tables_page.py` (split, below), `portal_nojs_library.py`, `portal_photos.py`, `portal_nojs_crew.py`, `wiring_inventory.py`; folds `portal_nojs_shelf.py` with `portal_nojs_photos.py` (taken from repo-trim's S3) | site-builder | desk's go | 2,412 (9 at 3.528) | | |
| Q4 | Schematic files outside repo-trim's seams: `staging_device_map.py` (split, below), `mast_plan.py`, `panel_stamps.py`, `plan_lengths.py`, `pi_dialog.py`, `device_map_level_masts.py`, `jmri/build/anyrail/levels_page.py` (split, below; keep `check_site`'s `levels_svg --check` call working) | schematic-builder | not while X1 or X2 runs (shared folder) | 1,849 (7 at 3.557) | | |
| Q5 | Factory files outside F1 and F2: `factory/status/build.py`, `ux_changed.py`, `ux_measure.py`, `factory/audit/traced.py`, `land.py` | process-engineer, high review for `land.py` | F2 (#2300, merged); `land.py` only after clean-merges' CM-3 merges (CM-1 and CM-3 change it) | 1,529 (5 at 3.287) | | |
| Q6 | Control: `tools/hosts/deploy/ci_pass.py` (the deploy gate), `hartlib/control/hosts.py` (habits), `tools/hosts/mac/dispatcher/route_table.py`; joins `tools/hosts/deploy/ci_log.py` into `ci_pass.py` (taken from repo-trim's S3) | tool-fixer, high review | desk's go | 1,070 (3 at 3.068) | | |
| Q7 | The files repo-trim moved, graded where they now live: speedmatch, the CPython tools from `jmri/layouts/hart/scripts`, `signal_twin`, `work.py` if F1 leaves it low | brief written then | J1, J2, M2, F1 | about 8,000 | | |
| Q8 | Rescore the code card on origin/main; this page's result | lead | Q1–Q6 | | | |

Q1, Q3 and Q6 touch separate domains and can run together when slots allow. Q2 follows Q1 because both regenerate the publications in the snapshot. Only one lane runs while the Mac has one editing slot.

**Splits taken from repo-trim (desk, 2026-12-11).** Four files over 700 lines that repo-trim's split waves would have reached are split here instead: `sts_push.py` (Q2), `tables_page.py` (Q3), `staging_device_map.py` and `levels_page.py` (Q4). Each lane:

- splits its file at a real seam, confirmed against the call graph, to at most 600 lines (repo-trim's D11);
- shows `make snapshot` byte-identical;
- tells the repo-trim lead when its PR lands, as the split counts toward both projects.

## Next

- The lead writes each lane's brief from the row above when it starts and launches it on `make capacity` and the desk's go.
- First in the queue: Q1, then Q3, then Q6.
