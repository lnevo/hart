# Repo trim history (2026-12-11 to 2026-12-13)

Status: archived 2026-12-13; the page as it stood before the restart rewrite, kept whole
Parent: [repo-trim](../../../../wiki/projects/repo-trim.md)

This is the full text of the repo-trim page on 2026-12-13: decisions D1 to D13, the lane detail, the 12-11 replan, the hand-offs and the lessons. The live page keeps the plan. Where the two differ, the live page and the owner answers it cites (`make answer`) win.

Goal: A slimmer, cleaner repo after platform-modularity: rules printed by domain, tests in their domain and cut on proof, Factory consolidated under a ceiling, files split at seams, and docs and Layout scripts sorted by subject. Planned; T0a measuring.

## Why

An architecture review at `f7158f4`, after platform-modularity:

- **Tests outweigh code.** There are 162k test lines against 161k of code. Factory has 65.6k test lines for 42.5k of code, nearly all of them in `factory/audit/tests`.
- **Every agent gets every ruling.** There are 57 rulings, and 30 are `scope = "all"`. Nothing reads `scope`, so every brief links all of them.
- **About 26k test lines sit outside the domain they test.** `tools/hartlib/tests` (mapped to Core) tests Layout and Ops, and `factory/audit/tests` tests the other domains. 161 of the 248 boundary-baseline rows start in a test.
- **`tools/` still holds four domains:**
  - Core: hartlib core, `env`
  - Layout: `signal_twin`, `hartlib/layout`
  - Control: `hosts`, `mqtt`, `mqtt-mimic`, `hartlib/control`
  - Site: `promo`, `ctc_history`
- **Core holds two modules that belong elsewhere.** `film_pace.py` is Site timing, and `hand_tables.py` reads a data master.
- **`hartlib.layout` is published whole.** It has 52 modules, of which other domains use about 10.
- **47 baseline rows are Control → Layout reads.** These are the deploy package's reads, which Layout never declared as published.
- **The domain ids in `domains.toml` are not ADR-044's names:** `hosts` is Control, `website` is Site, `agents` is Factory, and `extras` is a map lane.
- **28 non-test files have 700 lines or more,** split at the 800 cap rather than at seams.

The advisor (Fable) designed the rules and test parts; its full report is in this page's PR.

## Decisions (2026-12-11)

| # | Decision | Chosen |
|---|---|---|
| D1 | How rules are divided by domain | One registry, `wiki/rulings.toml`, filtered by `scope`; no file per domain. `scope` is `"all"`, `"session"` or a list of globs, each glob in one domain. `make rules FILE=` or `DOMAIN=` prints the active rows that apply; lane briefs carry it (advisor) |
| D2 | Which rulings print | A row is dormant when a hook, check, tool gate or required test stops the act without the row being read, or when the only normal path is a tool or skill that carries it (`carried_by`). Dormant rows keep their text and enforcer and never print. `check_rulings.py` refuses `dormant` on a judgment-only row without `carried_by`, and fails a dormant row that loses its enforcer (advisor; the owner delegated it) |
| D3 | R20 (Sheets push) and R11 (no decompiling) | Withdrawn (owner). R20: the Sheets pipeline is abandoned. R11: a fact, kept in `cats/AGENTS.md`. The root `AGENTS.md` Safety line drops "(R20)" |
| D4 | Test deletions | The owner approves the criteria and the proof once; each PR lists what it removed and why |
| D5 | Dead code and one-off script deletions | Criteria once, as D4 (owner): no caller in the repo or on the hosts, and no run in 60 days. Each PR lists what it deleted against them |
| D6 | How far tests shrink | At most 0.85 × code repo-wide and 1.0 per domain (Control excluded: its tests cover shell), or stop when the proven-redundant list is empty. The 0.85 is corrected after T0 measures (owner) |
| D7 | The 800-line cap | Unchanged, no new gate. Files of 700+ lines are an indicator, split at seams inside move PRs (advisor) |
| D8 | Out of scope | The Factory plugin extraction (deferred, D9) and R60's bootstrap blocks. Amended 2026-12-11: the owner put the review's other items in scope (D9 to D13) |
| D9 | How Factory shrinks | Consolidate and set a ceiling (owner): one shared git and GitHub helper; one reader of PR, lane and ETA state for `orient.py`, `work.py` and `lanes.py`; checks with no catch in 60 days that guard no ruling are retired (criteria once, each listed with its catch count); a ceiling on Factory's non-test lines that only moves down. The plugin stays deferred; its trigger is in [F0 to F3](#f0-to-f3) |
| D10 | The Wiring domain | Called "Documents", as P-1 (#2171) labelled it (the owner answered through Dispatch on 2026-12-11); it owns `docs/wiring`, `docs/ap` and `docs/benchwork`. Seven domains stay. The other `docs/` folders go to their subject's domain (ADR-044 decision 1: the manifest wins) |
| D11 | Files near the cap | Redesigned at a real seam, not trimmed: the seven files of the seam table below, each to at most 600 lines (advisor) |
| D12 | `jmri/layouts/hart/scripts` | Holds only Jython that runs inside JMRI and its `run_*.sh` launchers. CPython tools go to `jmri/build/<area>/`, speedmatch whole to `jmri/speedmatch/`. The nine host-shipped Jython files stay, so host paths do not change (ADR-044 decision 8) (advisor) |
| D13 | `docs/` by subject | A `docs/` folder belongs to its subject's domain; a file a check reads as a master lives with that check. `docs/data` leaves `docs/`: `entities.csv` and `retired_keys.csv` to `factory/data/`, `prototype_tracks.csv` to Layout's data folder (W2 confirms by its readers). The root files (README, Makefile, `requirements.txt`, LICENSE, `mypy.ini`, `ruff.toml`) stay Factory's, named in `wiki/platform.md` (advisor) |

Rulings by the advisor's test (D2), at `c0ccbced1`:

| Class | Rows |
|---|---|
| Active, global (4) | R2, R21, R26, R54 |
| Active, session (2) | R22, R58 |
| Active, Layout (8) | R9, R10, R12, R29, R30, R32, R40, R48 |
| Active, Control (2) | R1, R16 |
| Active, Ops (3) | R15, R31, R50 |
| Active, Site (1) | R25 (and R15) |
| Active, Wiring (1) | R49 (and R40) |
| Dormant, carried (3) | R23 (`make capacity`), R24 (`whats-left` skill), R55 (`owner-preview` skill) |
| Dormant, guarded (31) | R3, R4, R5, R6, R7, R8, R13, R14, R17, R18, R19, R27, R28, R33, R34, R35, R36, R37, R38, R39, R41, R42, R46, R47, R51, R52, R53, R56, R57, R59, R60 |
| Withdrawn (2) | R11, R20 |

`main_guard` and `edit_guard` are project PreToolUse hooks with no subagent exemption, so they bind lane agents too. Cursor runs no Claude hooks; the `.cursor` mirror keeps the root Safety list.

## Definition of done

1. **Rules.** At most 4 rows are global and printed (from 30 `"all"`). No scope glob crosses domains. `make rules` exists with a test and feeds lane briefs. A one-domain task prints at most 12 rows.
2. **R31, R48 and R49 go dormant,** each behind a small guard: an `Operations.xml` check, a test over every panel generator, and an `edit_guard` rule on `docs/ap/electrical/**`.
3. **Agent docs.** Every domain has an `AGENTS.md` (new: `www/`, `tools/hosts/`, `docs/wiring/`). Root plus one domain file is under about 800 words. All 60 check steps carry an ADR domain id.
4. **Tests in place.** No test file imports only another domain's code (38,727 lines at T0a). Imports of Core don't count: the target is 0 of the other 6,652 lines (Replan, Q2).
5. **Crossings.** The boundary baseline is at most 40 rows (from 248), each with a reason. None starts in a test, and none goes from Control to Layout.
6. **Tests trimmed.** Test lines are at most 0.85 × code repo-wide and at most 1.0 per domain except Control, or the proven-redundant list is empty.
7. **Protection kept.** Per-domain line and branch coverage is no lower than T0. The seeded-mutant kill set is not smaller. The test files named as ruling enforcers are intact. `tests_held.py`'s `fewer_tests` becomes "coverage not lower".
8. **Code.** Non-test Python is at most 155k lines (provisional until S1 measures). `hartlib.layout` publishes at most 12 modules. Core holds no Site or data module. `tools/` holds only Core and Control: `hartlib.layout` and `hartlib.ops` leave it too, after an ADR-044 amendment (Replan, Q3).
9. **Size.** Files of 700 lines or more number at most 14 (from 28), and the code report card score is not lower.
10. **Moves.** Every move PR shows the W0 snapshot byte-identical.
11. **Scoreboard.** `make trim-score` prints each criterion above with its value and target.
12. **Factory size.** The Factory code that existed at F0 is at most 45,000 non-test Python lines (49,608 at F0). That count is Factory's lines less the growth of each file listed in `factory/audit/factory_since_f0.csv`, where every tool added or grown since F0 has a reason row (Q1 (1), E1). A ceiling check fails a PR that raises Factory's lines without a row giving the reason.
13. **Factory helpers.** One `git()` wrapper, one `main_checkout()` and one PR-list reader in `factory/`, and one each in `.claude/hooks` (from 17, 10 and 16). `orient.py`, `work.py` and `lanes.py` read one work-state module.
14. **Checks earn their place.** Every `checks.toml` step has a catch in the last 60 days, names a ruling it enforces, or is younger than the 60-day window (re-measured 2027-01-25; Replan, Q4); each retired step is listed with its count. `make trim-score` prints each Factory folder's change days in 28 and the plugin candidates.
15. **Seams.** The seven files of the seam table are each at most 600 lines. Each PR names its seam and shows W0 byte-identical, or tests unedited and passing with the golden or replay compare.
16. **Layout scripts.** `jmri/layouts/hart/scripts` holds only Jython and `run_*.sh`, kept by a test. Speedmatch is at `jmri/speedmatch`. The `--stage-only` package and W0 are byte-identical, and the host caller sweep finds no old path.
17. **Docs by subject.** `docs/data` is gone. Every `docs/` folder is in its subject's domain, and Documents owns only `docs/wiring`, `docs/ap` and `docs/benchwork`. `wiki/platform.md` names the root files.
18. **Close-out report** (asked through the desk, 2026-12-11). Whoever closes the project publishes a private claude.ai artifact that the owner shares, written at a high-school level with diagrams, after reading the artifacts guide's pages, design and diagrams topics: (1) the repo's architecture as a diagram of domains and pipelines; (2) what repo-trim changed, before and after, with a diagram; (3) what's good now; (4) what would be better; (5) recommended next steps; (6) the metrics over the project's days as charts (`make trim-score` against its targets, files and lines, suites, test counts and coverage, crossings, the code card score). The link goes to the desk and the owner.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| T0 | Measure: per-test coverage contexts, the redundant-test list, per-domain code and test lines, a seeded-mutant sample tool (heavy runs on the Windows box), `make trim-score` | process-engineer | now | | |
| R0 | Draft the three new `AGENTS.md` files and the scope edits on paper (the table above) | docs-keeper | now | | |
| R1 | `rulings.toml`: scope lists, `state = "dormant"`, `carried_by`, R11 and R20 to `[[withdrawn]]`; `check_rulings.py` rules (D1, D2); `make rules`; brief injection in `lane.js`; drop "(R20)" from root `AGENTS.md`; tighten R17 and R50 to one domain | process-engineer, high review | PMR-L2 | | |
| R2 | Domain ids to ADR-044 names (`control`, `site`, `factory`); every check step gets a domain id | process-engineer, high review | PMR-L2 | | |
| R3 | Guards that let R31, R48 and R49 go dormant | process-engineer | R1 | | |
| M1 | Tests to their domain: `tools/hartlib/tests` split by subpackage; `factory/audit/tests` into `factory/{agent,status,repo,pipeline}/tests` and out to the other domains. One PR per domain, W0 byte-identical | tool-fixer | R2 | #2279 (Layout) | Layout merged; Ops, Site, Control, Factory left |
| M2 | `tools/` split: `signal_twin` → `jmri/build/`, `promo` and `ctc_history` → `www/`; `film_pace` and `hand_tables` out of Core | tool-fixer, schematic-builder (Layout) | M1 | | |
| M3 | Narrow Layout's published modules to at most 12; declare the deploy package's reads as Layout publishes | schematic-builder | M2 | | |
| T1 | `fewer_tests` becomes coverage-not-lower | process-engineer, high review | T0 | | |
| T1b | GitHub measures coverage on a PR that cuts tests (`check.yml`) | process-engineer, high review | T1 | #2240 | merged |
| T1c | `trim_coverage.py` measures all 14 suites on Windows and GitHub (9 fail under coverage at main's base; Ops' venv lacks coverage); one real base/head run as proof; T1b's review nits (own job, nightly's schematic cache key, pip cache) | process-engineer, high review | T1b | #2273 | merged |
| R4 | The longest AGENTS.md chain at 800 words or fewer | docs-keeper | R1 | #2224 | merged |
| T2–T6 | Trim per domain (Factory, Layout, Core and tools, Ops, Site) by the criteria below | tool-fixer | M1, T1 | | |
| S1 | Function-level dead code and one-off scripts, by D5's criteria | tool-fixer | M1 | | |
| F0 | Measure, change nothing: catches per check step over 60 days (from GitHub check-run failures and land logs), Factory lines by folder, helper copies, change days per folder, whether report cards v1 is superseded; add the rows to `make trim-score`; correct the 42k | process-engineer | T0 | | |
| F1 | One shared git and GitHub helper; one work-state reader for `orient.py`, `work.py` and `lanes.py` (seam 1) | process-engineer, high review | M1, R2, F0 | | |
| F2 | Retire zero-catch checks by D9's criteria, with their `checks.toml` steps, map boxes and tests | process-engineer, high review | F0, R2; before T2 | #2300 | merged |
| F3 | The Factory ceiling check, set at the measured level | process-engineer, high review | F1, F2, T2, S1 | | |
| X1 | `cats_panel.py` by binding kind (seam 2) | schematic-builder | M3 | | |
| X2 | `device_map_staging.py`, then `device_map_masts.py` (seams 3 and 4), one PR each | schematic-builder | X1 | | |
| X3 | `shell_parse.py`: the scanner apart from wrapper unwrapping (seam 5) | process-engineer, high review | R3 | | |
| J1 | CPython tools out of `jmri/layouts/hart/scripts` to `jmri/build/<area>/`, their tests with them, callers rewritten (`factory/repo/move_path.py`), `retired_paths.csv` rows, a test that the folder holds only Jython and `run_*.sh` | tool-fixer; schematic-builder reviews | S1, M2 | | |
| J2 | Speedmatch to `jmri/speedmatch/`; `stage.sh`'s source path; `docs/jmri/speedmatching` links | tool-fixer | J1 | | |
| Q7 | Raise the code grade of the files repo-trim moved, graded where they now live: speedmatch (`jmri/speedmatch/`), the CPython tools J1 moved to `jmri/build/<area>/`, `signal_twin` (M2), and `work.py` if F1 leaves it low; about 8,000 grade-point-lines. Added at code-quality-a-plus's request when it closed (12-12); brief below | tool-fixer; schematic-builder reviews the `jmri/build` parts | J1, J2, M2, F1 | | |
| P1 | Live progress on long checks: step N of M, percent done and an ETA in the logs of `make ready`, `make test` and the coverage runs (brief below). Added at the owner's request through the desk (12-12) | process-engineer, high review | F42, F43 (same files: `ready.py`, `ready_tools.py`, `lane.js`) | | |
| W1 | `domains.toml` paths by subject (D13), the ADR-044 table corrected, the Wiring domain's ADR-044 name set to Documents (D10), the root files named in `wiki/platform.md`; R2's leftover wording (ADR-044 decision 1's ids, the map page's "hosts lane" note, the comment that `FACTORY` in `check_boundaries.py` stays `agents`) | docs-keeper | R2, P-5A | | |
| W2 | `docs/data` to `factory/data/` and Layout's data folder; `hand_tables.py` to Factory (its only caller is `check_hand_tables.py`); ADR-039 decision 2's path line; baseline rows removed | data-lane | W1, M2 | | |
| S3 | The `merge`-marked rows outside Factory in `wiki/projects/pipeline-clarity-lone-scripts.csv` (cats, docs/wiring, schematic, jmri scripts, hosts, mimic, www), each joined to its one importer; the desk found 8 with no owner after P-12 closed. Not `tools/hosts/deploy/ci_log.py` (code-quality-a-plus Q6) or `portal_nojs_shelf.py` (its Q3) (desk, 2026-12-11) | tool-fixer; schematic-builder for the schematic row | S1, X1, J1 | | |
| S2 | Stretch: Factory's checks read only what their `checks.toml` step declares in `inputs` and `quiet_inputs`; `free_reads` stays for tests only | process-engineer, high review | M3 | | |

R lanes and M lanes touch different files and can run together. Trims wait for the moves, because they edit the same files. F2 goes before T2, so the tests of a retired check fall under cut criterion 1. J1 waits for S1, so dead one-off scripts are deleted, not moved. X1 and X2 are serial: they share the schematic folder. S2 stays last.

## Lane detail

### T0

Measure; change no test and no code.

**Coverage.** Run the whole CPython suite once under coverage with per-test contexts. `factory/ci/random_order.py --coverage DIR` already runs coverage; add `dynamic_context = test_function` to the rc it writes, or an equivalent. The run is heavy, so send it to the Windows box through `make remote` when `make capacity CAN=heavy` says the Mac is full. Write the results to `~/.cache/hart/trim/t0/`, not into the repo:
- per-domain line and branch coverage, by `domains.toml` (`factory/pipeline/domains.py` maps a path to its domain)
- per-test covered lines

**Redundant-test list.** List the tests whose covered lines and branches are a subset of other tests' in the same domain. Exclude the test files named in a `test:` enforcer of `wiki/rulings.toml`.

**Mutant sample.** Build a tool that applies a fixed, seeded sample of small mutations to chosen lines and records which tests kill each one. It is used later to prove a trim kept protection.
- A small hand-rolled tool is fine; `mutmut` is also fine if it runs on the system Python.
- Lines it may mutate: the ones covered by the redundant tests.
- Sample size: big enough to finish in about 30 minutes on Windows.

**`make trim-score`.** Prints each of the 11 definition-of-done criteria with today's value and its target, read from the repo and the T0 cache. A criterion with no data yet prints "not measured".

**Files:**
- new `factory/repo/trim_score.py` (the scoreboard; its tests in a `tests/` folder beside it)
- new `factory/ci/mutant_sample.py`
- small changes to `factory/ci/random_order.py`
- one Makefile line

**PR body:** each criterion's measured value. Correct D6's 0.85 and DoD 8's 155k if the measurements say otherwise.

### R0

Paper only, in the PR body; no file changes except the three new `AGENTS.md` drafts.
- **Scope proposals.** For every active row in the table above, propose its new `scope`: `"all"`, `"session"` or a list of globs, each glob owned by one domain in `factory/pipeline/map/domains.toml`.
- **Dormant rows.** For each dormant row, name the enforcer that stops the act, or the `carried_by` path.
- **Three new `AGENTS.md` files:** `www/`, `tools/hosts/`, `docs/wiring/`. Each takes only rules that apply there and links rulings by id, and is at most about 300 words so root plus one stays under 800.
- **Restatements.** Mark every place a dormant row's text is restated in `AGENTS.md` files or skills that can be cut to an id.

### R1

Starts after PMR-L2 lands; use its file layout for `rulings.toml`.
- **`rulings.toml`:**
  - the scopes from R0
  - `state = "dormant"` on the 34 rows
  - `carried_by` on R23, R24 and R55
  - R11 and R20 to `[[withdrawn]]` dated 2026-12-11, `why` from D3
  - R17 narrowed to the LCOS bridge and reference paths, R50 to `external/sts-*`
- **`check_rulings.py`:**
  - every scope glob matches tracked files in exactly one domain
  - `"all"` only on safety rows or the owner rows R21, R42 and R54
  - `dormant` refused on a judgment-only row without `carried_by`
  - a dormant row's enforcer must still exist, and its `carried_by` file must name the ruling id
- **`make rules FILE=<path>` or `DOMAIN=<id>`:** prints the active global rows plus the active rows whose scope matches; dormant rows print as ids only on `ALL=1`.
- **Briefs:** `lane.js` puts the output in each brief.
- **Root `AGENTS.md`:** drops "(R20)".
- **Tests** for each check rule and for `make rules`. High review.

### R2

Starts after PMR-L2 lands.
- In `factory/pipeline/map/domains.toml`, rename the domain ids to ADR-044's: `hosts` → `control`, `website` → `site`, `agents` → `factory`. The `wiring` id becomes `documents`, matching its label from P-1. Keep `extras` as a map-only lane, labelled so.
- Rename the map files and every reader:
  - `check_boundaries.py` and its baseline's domain column, if any
  - `map_sources.py`, `domains.py`, `lane.js`, `changed_kind.py`, `eta.py`, the report-card measures
  - the portal
- Add the old file names to `factory/audit/retired_paths.csv`.
- Every step in `factory/pipeline/checks.toml` gets an ADR domain id (28 say `extras` today, 2 `agents`).

PR body: the pipeline map and portal render with the new labels. High review.

### R3

After R1. Three guards, each letting a row go dormant:
- **R31:** a check that reads `mainMenu` and `closeOnSave` in `Operations.xml` (the row's own `gap`).
- **R48:** a test over every panel generator, not only the CTC board snapshot.
- **R49:** an `edit_guard` rule on `docs/ap/electrical/**`, like the vendor rule.

Set each row dormant in the same PR.

### M1

After R2. One PR per domain, in this order: Layout, Ops, Site, Control, Factory. Each one:
- `git mv` each test to a `tests/` folder in the domain of the code it imports. The hartlib layout and ops tests go to `tools/hartlib/src/hartlib/{layout,ops}/tests/` or a sibling folder, whichever the test runner and `check_after_edit` already find. Check `factory/ci/` first.
- Split `factory/audit/tests` into `factory/{agent,status,repo,pipeline}/tests` and out to the other domains.
- Shared fixtures move to the domain or are duplicated only if under 30 lines.
- Shrink `factory/audit/boundaries_baseline.csv` by the rows that left.
- Show the W0 compare and the full test count unchanged.

### T1

After T0. Change `fewer_tests` in `factory/audit/tests_held.py` (and its caller in `check_habits.py`):
- **Now:** a PR may lower the test-function count only when per-domain line and branch coverage is not lower than the base. Coverage is computed for the domains the PR touches, by the T0 runner.
- **Fallback:** when coverage cannot run (no Windows and the Mac is busy), the old rule holds.
- **Tests:** a trim with equal coverage passes; a trim that loses a line fails.

High review.

### F0 to F3

- **F0** measures only. Catch counts come from GitHub check-run failures on PRs and the land logs (`~/.cache/hart/land/*.log`); there is no catch log. Count a catch when a step failed on a PR and the next push changed files the step reads. Also report the helper copies (`git()` wrappers, `main_checkout()`, `gh pr list` callers, `git worktree list` parsers) and the functions that `work.py` and `lanes.py` both define (`apply_lane_event`, `pr_lane`, `eta_at`, `pull_requests`).
- **F1** builds one helper module per side (`factory/` and `.claude/hooks`, which must stay importable from a hook) and one work-state reader. `orient.py`, `work.py` and `lanes.py` become renderers of it, and coordinator and takeover leave `lanes.py`. Proof: tests unedited except import lines; `make orient` text and `work.json` identical from a fixed fixture of events and PRs.
- **F2** lists every step with its catch count in the PR body. A step that enforces a ruling stays whatever its count. The advisor's verdicts (`~/.cache/hart/trim/f0/advisor-f2-verdicts.md`), applying D9 literally:
  - **Retire:** `phase02` (after a test proves `panels-tables`, `panel-contracts` and `panels-device-master` catch a duplicate block name and a missing OS block), `digicon-disabled` (the deploy gate runs the same script), `mqtt-static`. Drop both from `after_edit` too.
  - **Merge:** `levels-svg` into `levels-page`; `devices-one-path` into `data-readers` (its 2026-12-08 failure alone must still fail); `goal-lines` into `coordinator-lines`.
  - **Keep** the other 33: most are younger than the data window, unlogged guards, or skipped in CI (`portal`). Add `check:portal` and `check:wiring-json` to R47 and R26.
  - **Catch rule for the body:** retire only with no ruling, a measurable step (older than the window, run in CI, logged locally) and zero catches on PRs (outputs counted), locally and on main.
  - **Follow-ups in the same PR:** `guards.sh` and `docs_checks.sh` write timing rows; `step-timings.tsv` gains a worktree column; `trim_catches.py` reads push runs on main and counts `outputs`.
  - **Re-measure:** 2027-01-25, when the local log reaches 60 days.
- **Plugin trigger (D9):** `make trim-score` lists a Factory folder as a plugin candidate when it changed on at most 4 of the last 28 days and imports nothing of HART but `hartlib.root`. Nothing moves without the owner.
- **F3** stores the ceiling beside the boundary baseline, and it may only shrink unless a row gives the reason.

### Seam table (D11)

| # | Files | Seam | Proof |
|---|---|---|---|
| 1 | `factory/agent/lanes.py`, `factory/status/work.py`, `factory/repo/orient.py` | One work-state reader; the three become renderers (F1) | Tests unedited, golden `make orient` and `work.json` |
| 2 | `jmri/build/schematic/cats_panel.py` | By binding kind: block and track naming, dark and unbound, signals and masts; the level builder and switches stay | W0 byte-identical |
| 3 | `jmri/build/schematic/device_map_staging.py` | Every level's trial keys and `line_cp` leave; staging names apart from staging rows | W0 byte-identical |
| 4 | `jmri/build/schematic/device_map_masts.py` | The mast plan (entries, virtual masts, interlockings) apart from the row writers | W0 byte-identical |
| 5 | `.claude/hooks/shell_parse.py` | The scanner (quotes, heredocs, substitutions) apart from wrapper unwrapping (`env`, `su`, `flock`, `find -exec`, shells) | Tests under Python 3.9, plus a replay of every command in the hook logs giving the same `simple_commands` |

The advisor read the seams from each file's outline and docstrings; each lane confirms its seam against the call graph before it splits the file.

### J1 and J2

Nine files at `jmri/layouts/hart/scripts` run on the hosts: the eight in `tools/hosts/pi/jython_scripts.txt` and `discover_sml.py`. They are all Jython and stay. `stage.sh` copies speedmatch to `cats/speedmatch-live/`, so speedmatch's repo path is not a host path. `audit_panel_contracts.py` and `disable_digicon_sml_in_tables.py` move to `jmri/build/`; `tools/hosts/deploy/gate.sh` follows in the same PR, and Layout publishes them. `main_guard`'s speedmatch send rule matches the program name, not a path, and its guard test must still pass. Before the PR is ready, run the W7 host caller sweep (Pi, Windows, the Mac's cron, LaunchAgents and desktop) and show the `--stage-only` package byte-identical.

### W1 and W2

| Folder | Domain |
|---|---|
| `docs/jmri`, `docs/ctc` (but `history`), `docs/parked` | Layout |
| `docs/ctc/history` | Site (its reader `tools/ctc_history` moves to `www/` in M2) |
| `docs/wiring`, `docs/ap`, `docs/benchwork` | Documents (`docs/benchwork` stays published for the Site) |
| `docs/data` | gone: `entities.csv`, `retired_keys.csv` and their sidecars to `factory/data/`; `prototype_tracks.csv` to `jmri/layouts/hart/data/` if its readers agree |

The rename touches the map and portal label. W2 amends ADR-039 decision 2's path for `entities.csv`.

### T2–T6 and S1

After M1 and T1, briefs written when they start:
- **T2–T6:** one domain each, by the cut criteria below and the T0 redundant list.
- **S1:** D5's criteria, with the hosts sweep from W7 (Pi, Windows, the Mac's cron, LaunchAgents and desktop) for callers.

**Q7** (from code-quality-a-plus, with the rules of its "How lanes work"):

- Re-measure at origin/main: `~/.cache/hart/venv-3.15/bin/python factory/agent/report_cards.py files <files> <their tests>`, naming the test files in both runs (untested files grade low). Target each file 3.8 or better. Paste the before and after runs in the PR body; the tool exits 1 on any drop, and a drop never lands.
- Fixes make the code better to read: arguments that travel together become a frozen dataclass or NamedTuple (never `**kwargs`, a dict bag or `*args`); long or complex functions split into named steps (never a table of lambdas); swallowed errors narrowed or reported. No `noqa`, ruff config, rubric or threshold change, and no new habits from `tools/AGENTS.md`.
- Proof of no change: existing tests pass unedited, and `make snapshot` at base (`REV=origin/main`) and at the pushed head compare byte-identical (heavy slot); the panels step ran on both sides when the files feed the panels.
- Speedmatch and Jython: no runs on the layout and no MQTT (R2, R3).
- Review: `/code-review` medium; every finding goes through `make triage` or finding-verifier before it is fixed.
- Lessons from Q1–Q6: a snapshot compare proves only pushed commits; compare a lane's test failures with the merge base before blaming the PR; each lane gets its own PR body file and the real head sha in its Ready line.

**P1** (live progress on long checks):

- `make ready`, `make test` and the coverage runs print a progress line at each step into their logs (`~/.cache/hart/jobs/ready-<wt>.log` and the full log): step N of M, percent done (tests run of total for the unit and coverage runs) and an ETA from past run times.
- A lead quotes the percent in its notes; the owner can `tail -f` the log.
- Inside the existing runners: no wrappers, no new daemons.
- The owner previews the log output before it lands.

## Cut criteria for tests (D4)

A test may be cut when one of these holds, in this order:

1. Its tool was deleted.
2. It calls no code and pins text that a check already covers.
3. It is coverage-redundant: with per-test contexts, its lines and branches are a subset of other tests' in the same domain, and it alone kills no sampled mutant.
4. It is the same shape as other tests: fold them into one table-driven test.

Never cut a test file named as a ruling enforcer, or a test that carries a rule's reason. Each trim PR shows:

- per-domain coverage before and after
- the mutant kill sets before and after
- the list of what it removed, with the criterion for each

## Rules for the lanes

- No lane deploys, acts on a layout host, publishes to MQTT or pushes to STS (R1, R2, R3).
- A move changes no behaviour, and its PR body shows W0's compare.
- Lane agents don't edit this page; they put what was built in the PR body, and the coordinator updates the rows.
- A guard, hook or `rulings.toml` change takes a high review.
- Each PR body starts "Lane <id> of wiki/projects/repo-trim.md" and ends "Ready: <head sha>, review done" when it is ready.

## Replan (2026-12-11, 21:10)

The advisor (Fable) replanned the 22 lanes left at the desk's request; the owner answered its questions through the desk:

- **Q1 (b):** all five hard targets stand (baseline ≤ 40, code ≤ 155k, ≤ 12 Layout modules, ≤ 14 files of 700+ lines, Factory ≤ 45k); the project runs until they are met.
- **Q2 (a):** criterion 4 doesn't count imports of Core; the target is 0 of the other 6,652 lines.
- **Q3 (c):** criterion 8 as written: `hartlib.layout` and `hartlib.ops` leave `tools/`, after an ADR-044 amendment (H0, the owner approves it).
- **Q4 (a):** criterion 14 gets the 60-day grace for young checks; re-measure 2027-01-25.
- **Q5 (b):** `docs/data` moves now (W2).
- **Slots:** quick wins first, then round-robin across projects: plan on one slot per turn.

Rule for each lane (from `factory/audit/trim_score.py`): a lane that moves no criterion is dropped; a criterion that counts ownership is met in `domains.toml`; one that counts where a file sits or its lines takes a real edit.

| Wave, ETA at 1 slot | Lane (agent) | Moves, by criterion |
|---|---|---|
| 1, 12-12 01:45 | **O** (process-engineer, high): ownership in `domains.toml`, scoreboard fixes, baseline reason column | C5 Control→Layout 40 → 0 (baseline 193 → about 153); C4 33,232 → 6,652 counted; C3 7 of 7; C1 13 → 12 |
| | **X3** (process-engineer, high) | C15, C9 |
| | **F1a** (process-engineer, high): one git, `main_checkout` and PR-list helper per side | C13 |
| 2, 07:45 | **F1b** (process-engineer, high): the work-state reader | C15, C9, C12 |
| | **M-b** (tool-fixer): M1 Control, Ops, Core tests that really cross | C4, C5 |
| | **S1-P** (tool-fixer): dead product code, measured and reported before cutting | C8 |
| | **H0** (docs-keeper, high review for `rulings.toml`): ADR-044 amendment for the hartlib moves, as answered on 12-12 (option A, below) | Q3 |
| | **OS1** (tool-fixer; added at the desk's request on 12-12): `generate_operator_sheet.py` and `operator_sheet_data.py` from `ops/hart-ops/card_pipeline/` to `ops/hart-ops/publications/`, with `tests/test_operator_sheet.py`'s path and `test_ops_library_callers.py` | A move by subject; no criterion counts it |
| 3, 15:15 | **J** = J1 + J2 (tool-fixer; schematic-builder reviews) | C16 157 → 0 |
| | **M-a** (tool-fixer): M1 Site + M2, also `film_pace.py` | C8 stray −30; C4 |
| | **X1**, **X2** (schematic-builder) | C15, C9 |
| | **Q7** (tool-fixer), after J1, J2, M2 and F1: code grade of the moved files | code card |
| | **P1** (process-engineer, high), after F42 and F43: progress lines in long runs; the owner previews the log | none (asked for by the owner) |
| | **T-A** (tool-fixer): Factory trim, 1,919 listed tests | C6 |
| 4, 21:15 | **T-B** (tool-fixer): the other domains' trim, 2,065 listed | C6 |
| | **W2** (data-lane): `docs/data` → `factory/data` and Layout's data folder, `hand_tables.py` out of Core | C17 10 → 0; C8 |
| | **L12** (tool-fixer): Layout publishes 12 modules, the rest re-exported | C8 51 → 12 |
| | **K1** (tool-fixer, high): Site's reads published, archive reads not counted | C5 about −22 |
| 5, 12-13 04:45 | **X4** (process-engineer, high), **X5** (schematic-builder) | C9 20 → 14 |
| | **H1** then **H2** (tool-fixer, high): `hartlib.ops`, then `hartlib.layout`, out of `tools/` (H1 is the pilot) | C8 stray → 0 |
| | **F3** (process-engineer, high): Factory ceiling check, moved ahead of S1-F (launched 12-12 07:5x) | C12 ceiling |
| | **S1-Fa** (tool-fixer; schematic-builder reviews): Layout fact checks (`check_layout_*`, `layout_facts_*`, `check_sml_invariants`, `check_occupancy_lamps`, `check_wiring_crosswalk`, `check_name_copies`) to Layout, `check_train_symbols` to Ops; W0 byte-identical | C12 about −2,490 |
| | **S1-Fb** (process-engineer, high): deletions approved through the desk on 12-12: `report_cards_rebaseline.py`, 14 dead functions, `mutant_sample.py` after T-A and T-B; merged #2439, `mutant_sample.py` still left | C12 about −675 |
| | **S1-Fc** (process-engineer, high): report cards v1 out (`report_cards.py`, `report_cards_measure.py`), shared parts kept | C12 −400 to −600 |
| | **S1-Fd** (process-engineer, high, after F1c): one shared entry point for the `check_*.py` mains | C12 −300 to −450 (estimate) |
| | **S1-Fe** (site-builder; process-engineer reviews, after S1-Fa: one `domains.toml` lane at a time): UX measuring core (`ux_measure`, `ux_cdp`, `ux_page`, `ux_page_cache`, `ux_contrast`, `ux_dark`, `ux_strict`, `ux_timing`, `ux_pages`) and `screenshot.py` to Site; `ux_changed` and `ux_remote` stay | C12 about −2,150 |
| | **E1** (process-engineer, after F3): a reason row for each tool added since F0; merged #2471 | C12 ceiling |
| 6, 12-13 10:45 | **K2** (tool-fixer): baseline to ≤ 40 | C5 |
| | **F4** (only if S1-F falls short; open, see the S1-F replan), close | C12; the close-out report |

About 24 PRs, about 36 slot-hours: done about 18:00 on 12-13, or 12-14 with round-robin waits; review adds about 20%.

- **With a second slot:** X1, X2, X3, X5 and H0 run beside any move; X4 after F1a; T-A beside T-B. Never two lanes on `domains.toml` at once: O, M-b, M-a, J, W2, L12, K1, H1 and H2 go one at a time.
- **Dropped:** M1 Factory's split into `factory/{agent,status,repo,pipeline}/tests` (same domain; no criterion moves); T5 Ops (no Ops rows in `redundant.csv`).
- **Deferred:** S3 and S2 (no criterion moves). S1's open-ended function scan becomes S1-P and S1-F, measured first.
- **To code-quality-a-plus (desk, 21:05):** four 700+ line files go to its Q2–Q4, split at a real seam to at most 600 lines: `sts_push.py`, `tables_page.py`, `staging_device_map.py`, `levels_page.py`. X4 and X5 skip them.
- **OS1 (operator sheet):**
  - The script still imports `car_paths`, `car_repo` and `card_errors` from `card_pipeline/`. pipeline-clarity's car-cards lanes keep all three (its lead, 12-12), so OS1 keeps the imports and can run any time. Only `factory/pipeline/map/ops.toml` is shared with its CO-L2: whichever lands second regenerates it.
  - `publications/` is also being edited by another worktree: run `make inflight` before launching.
  - The PR shows the operator sheet `.docx` built byte-identical, or text-identical, before and after the move.
- **S1-F replan (12-12, advisor; answers through the desk):**
  - Factory is 56,658 at `d9b7fd7da` (50,119 at F0's page commit): about 45 new process files of 60 to 365 lines in a day, not one big tool. Dead code is 2 modules (523 lines); duplication about 135 lines.
  - Q2 answered (a): the Layout and Ops checks move to their domains (S1-Fa). Q3 answered (a): the four deletions are approved (S1-Fb, S1-Fc).
  - The lanes above reach about 50,500 to 52,000 (advisor, about 70%); the gap to 45,000 is 5,500 to 7,300 lines.
  - Q1 answered (1), after a wider advisor pass: no honest mix of moves, shared modules and data-driven checks reaches 45,000 (best about 49,500). Chosen: the honest moves (S1-Fa with `check_name_copies`, S1-Fe) and the shared check entry (S1-Fd), about 50,400 in all, then E1: 45,000 stays the bar for what existed at F0, and each tool added since F0 (+6,539 lines) gets a reason row under the F3 ceiling, which only moves down. F4 (retiring live tools) and counting statements only were not chosen.
  - Order: F3, then S1-Fb (running) and S1-Fc; S1-Fa, then S1-Fe (`domains.toml`, one at a time, after M-b's turn); S1-Fd after F1c; E1 after F3. The dead functions in `work_check.py` and `events.py` go after F1b.
- **Gaps:**
  - code: 167,133 now; Factory at 45,000 gives 8,856 of the 12,133, so S1-P must find 3,277.
  - Factory: 53,856 now.
  - baseline: about 56 after K1 (estimated), K2 takes the rest.
- **Risks:**
  - H2 is the hardest lane: `hartlib.layout` is 114 modules (about 28k lines with tests) imported by 387 files.
- **H0, answered 12-12 (option A):**
  - `hartlib.layout` becomes its own package, `jmri/lib/hartlayout/`, and `hartlib.ops` becomes `ops/lib/hartops/`.
  - Callers import `hartlayout.x` and `hartops.x`. The bootstrap lines add those folders beside `tools/hartlib/src`. Nothing is installed (R60).
  - H0 writes the ADR-044 amendment and R60's new scope.
  - H1 (ops: 8 modules, 56 importers) is the pilot, then H2 (layout). Each rename is scripted, with W0 byte-identical.
  - The deploy package copies only `hartlib.control` (`stage.sh`), so neither move changes what reaches the Pi.
  - Not chosen: keeping the `hartlib.*` names as a namespace package over three folders (B), or leaving the code in `tools/` and rewording criterion 8 (C).
  - S1's yield is unknown: if it falls short, more lanes and a later date.
  - F1 changes `orient`, `lanes` and `work` under five live projects: its golden compare gates it.
  - Each T PR needs a `trim_coverage.py` base/head run and the Windows mutant replay.

## Next

**State at 00:55, 2026-12-13.** Lead: "repo-trim" (about 60% context). Still on hold: idle slots only, owner site one-offs first.

- **Merged since 20:20:**
  - LE-T (#2493): the three Layout Editor test files share one levels "all" build (the staging drawing it makes inside was byte-identical to a standalone one), and github parity runs them once (`github_parity.ONE_ZONE`, local time only). That is 8 builds down to 1. Earlier `make ready` runs had timed out on Windows (600 s) every time.
  - S1-Fa (#2484): Layout checks to Layout; `check_name_copies` stays in Factory.
  - SA-0 (#2501): the staging-alone Layout Editor build is gone (no `levels` argument, no staging-only tests). The three levels draw at `le_stretch` 1.06767578125, today's grid (note in `preferences.json` `_le_stretch`), so `tables.xml` came out byte-identical. The panel is drawn twice per build: the first drawing gives both measures, and a guard redraws only if Main's depth moved. New `le_structure.py`: le-panel approval is now structural (`approved_le_panel.structure`, `check_approved.py --restamp le-panel` for a panel that only moved). Owner ruling R63 (2026-12-12): a panel change that keeps the structure needs no owner approval when the strict audit, mast, SML and layout-facts checks pass; a structure change goes to the owner.
  - S1-Fe (#2503): the UX measuring core, `screenshot.py` and `ux_probe.js` to `www/scripts/` (Site). C12 Factory lines 55,236 to 52,983 (−2,253). Crossings go through named published files, never a folder. No live UX measure was run; the moved tests pass.
- **Owner's label-pattern idea, assessed in LE-T's PR body:** not built. A library could only keep the panel byte-identical as an exact memo of the solver's inputs (cut 1's cache dependence). The AnyRail run's "lighter search" is not a pattern library and changes output.
- **Next, on idle slots:** S1-Fd, the dead functions in `work_check.py` and `events.py`, `orient.py` under 600 lines, P1, Q7 and the waves. A possible follow-up to S1-Fe: `ux_rubric*.toml` and `ux_facts.py` to Site, so UX scoring stops reaching back into Factory.
- **Worktrees to remove (owner's go; the classifier refused agents):** `agent-a375aa9d936d0f260` (LE-T, merged; `FORCE_LOCK=1`), `wf_0d7f9a61-a06-4` (its one commit is on main through S1-Fa). The SA-0 and S1-Fe lane worktrees also go now that their PRs merged.
- **Process gaps found (for the desk):**
  - `make ready` sends heavy checks to Windows whenever the Mac's load is over 3, and a heavy-slot shortage counts as busy too (`capacity.Snapshot.busy`), so `HART_BUSY_LOAD` alone cannot keep a run on the Mac.
  - A worktree made by Claude Code's Agent tool has an empty `external/model-railroad-skills`. Lanes that need the plugin then fail, and the classifier refuses `git submodule update --init` for them; the owner ran it by hand for LE-T.
  - A plugin cache keyed by the grid goes cold when `le_stretch` changes, so the first runs after such a change rebuild from scratch (SA-0's first `make ready` timed out on Windows that way).

**Hand-off at 20:20, 2026-12-12.** The lead "repo-trim takeover" hands off; the desk names the next session, which runs `make takeover PROJECT=repo-trim`. Still on hold: idle slots only, and web-page PRs land first.

- **Merged since 17:30:**
  - H-A (#2483), code card headroom: `changed_kind.py`, `work.py` and `build.py` use the standard bootstrap, so the card rose from 9.707 to about 9.72. Its lane review came back empty, so an in-session agent reviewed it directly and found nothing important.
  - S1-Fc (#2481): report cards v1 out; the parts v2 uses are in `report_cards_code.py`.
- **S1-Fa #2484 (open):** the fix round's work is in worktree `wf_082b31ec-23e-4`, and `make ready PR=2484` was running from it at 20:20 (log `~/.cache/hart/logs/ready-wf_082b31ec-23e-4.log`).
  - The work: the `test_mast_cells.py` import fix (a confirmed finding), and `check_name_copies` stays in Factory.
  - **Lead's decision; the owner may reverse it:** moving `check_name_copies` to Layout made Layout name `www/data`, a new crossing the boundary baseline refuses. The lane had published `www/data` whole, which hid 8 real write crossings (for example `crew.json` from `publish_draft.py` and `crew_master.py`). C12 loses about 336 lines of the planned trim.
  - Earlier `make ready` runs stopped only because `test_le_cutover.py` timed out (600 s) on the Windows box; it passes on the Mac in about 300 s. Run `make ready` when `make capacity` shows the Mac free, so parity runs locally.
  - Then review the fix commits `f51135aa7` and `cca54e901` directly (the fix round's second review did not run, since the head never moved), and `make land PR=2484`. `checks.toml` may still be claimed by this lane: `make unclaim FILE=factory/pipeline/checks.toml` with the land.
- **S1-Fe:** the desk has given its go, and ux-facts' UF-1 and UF-1b have merged. It starts once S1-Fa merges (one `domains.toml` lane at a time); sync with main first.
- **Then, on idle slots:** S1-Fd, the dead functions in `work_check.py` and `events.py`, `orient.py` under 600 lines, P1, Q7 and the waves. More code-card headroom is in the files still losing a grade point to habits (for example `jmri/.../speedmatch/pom_guard.py`, `factory/status/build.py` if any is left, `render_le_layout.py`).
- **Worktrees to remove once S1-Fa lands:** `wf_0d7f9a61-a06-4` (superseded, unpushed), `wf_082b31ec-23e-4`, `wf_1ab26cbc-65a-1` (E1), `wf_5c278826-6dd-1` (S1-Fb).
- **Process gaps found (for the desk):**
  - The lane workflow's review agent can return empty, and the lane then reports "0 findings" (H-A).
  - A lane's fix agent cannot get past a Windows parity timeout and has no way to push from the Mac, so two S1-Fa fix rounds ended with the head unmoved.
  - A subagent cannot take over another worktree's unpushed commits; the main session has to push them.

**State at 17:30, 2026-12-12.** Lead: "repo-trim takeover". Still on hold: idle slots only, and web-page PRs land first.

- **Merged since 11:45:**
  - R0's page archived (#2449). Lane R1 (#2205) had used it.
  - S1-Fb (#2439). Lines its deleted tests had covered got new tests, and the advisor accepted the `code_grade_point` drop (one file graded 4.0 deleted).
  - E1 (#2471), with `factory/audit/factory_since_f0.csv` and `trim_since_f0.py`. The rows leave out the files split out of an F0 file (moved lines are F0 code).
- **C12 now:** Factory 57,330; added since F0 with a reason row 7,696 (101 rows); F0-scope 49,634, against the bar of 45,000.
- **Running:** S1-Fa (tool-fixer, high review; launched 16:42).
- **Held:** S1-Fe and S1-Fc wait for ux-facts' UF-1 (shared UX measuring files and `report_cards_v2.py`; about 18:00 at the earliest). UF-1's lead messages when it merges.
- **Then, on idle slots:** S1-Fd, the dead functions in `work_check.py` and `events.py`, `orient.py` back under 600 lines, P1, Q7, and the waves.
- **Gap found:** a lane that grows a graded file can lower the code card by rounding (E1 did, 9.707 to 9.705). Check `report_cards_gate.py` before `make ready` on a lane that adds lines to a large file.

**Hand-off at 11:45, 2026-12-12.** The lead "Free session dispatcher routing" is at about 84% context and hands off; the desk puts a fresh session on `make takeover PROJECT=repo-trim`. The idle rule (owner, through the desk): take a slot only when `make capacity` has one free and no closing project or site one-off is waiting; web-page PRs land first.

- **Merged since 10:05:**
  - F3 (#2412): the Factory ceiling check.
  - M-b (#2429): Control, Ops and Core tests moved to their domains. W0 identical; the lead reviewed it directly (0 important findings, 2 nits).
  - F1b's WSL test fix (#2435).
- **S1-Fb #2439** (the approved deletions): reviewed directly by the lead, with 0 important findings and 1 nit; 432 tests in the touched files pass. Its PR body has the Ready line, and a `drops.csv` accept row (advisor verdict) covers the `tested_share` drop. `make land` stopped at the habits guard on the merged tree. **It waits for process-followups' F44** (make land skips habits when `--fewer` says fell=true; ETA about 12:19). Then run `make land PR=2439` again; no coverage record is needed.
- **Next lanes, one at a time on an idle slot:**
  - **E1** (process-engineer, high): the brief is below. Q1 (1) also changes criterion 12's wording: update the criterion line once E1 lands.
  - **S1-Fc** (report cards v1 out): after S1-Fb merges, since both touch `report_cards_v2.py`.
  - **S1-Fa** (`domains.toml`): moves the Layout checks and `check_name_copies`. Then **S1-Fe** (UX measuring and `screenshot.py` to Site), on the desk's go after ux-aa closes. ux-aa's dark-on-card lane touches the same UX files.
  - **S1-Fd**: a shared `main()` helper; the in-process runner was measured and rejected.
  - The dead functions in `work_check.py` and `events.py`, now that F1b has merged.
  - `orient.py` is 605 lines: 5 over seam C15.
  - **P1** (live progress in long checks): after process-followups' F42 (merged) and F43 (`lane.js`). The owner previews the log output before it lands.
  - **Q7** (code grade of moved files): after J1, J2, M2 and F1. The brief is on this page.
  - Then H2, J1, J2, M-a, X1, X2, T-A and T-B, as in the waves.
- **Review workaround until F43 lands:** the lane workflow says "0 findings" when the reviewer returned nothing or triage starved. Read each lane's `left` text and the journal. If the review is empty or barely ran, review the PR directly with an in-session agent, and verify each finding with an in-session finding-verifier before fixing it.
- **Close-out:** the owner wants a report artifact (criterion 18) before `make close-project`. It should cover what each criterion moved, the lanes and PRs, the S1-F replan and its Q1 answer, the process gaps found (F42, F43, F44), and what was not done.

**E1 brief** (process-engineer, high review): the owner's Q1 answer keeps 45,000 as the bar for the Factory code that existed at F0, and gives each tool added since F0 a reason row.

1. Add `factory/audit/factory_since_f0.csv`, separate from `factory_ceiling.csv`, whose new rows count as a PR's allowance. It gets one row per Factory non-test `.py` that is new or grew since F0 (page commit `03ab1888c`), with columns `path`, `lines_at_f0`, `lines_now`, `project` and a one-line `reason`. Count lines the way `trim_score.py` does, by importing its functions.
2. `trim_score.py` criterion 12 prints three numbers: Factory lines now, the lines added since F0 with a reason row (capped at each file's real growth), and the F0-scope count against 45,000. A row whose file is gone, or whose claimed growth is larger than the real growth, is reported. Each case gets a test.
3. Every row's path must be a Factory non-test `.py` file. Check it in an existing test, not in a new `checks.toml` step.

The PR adds its own `factory_ceiling.csv` reason row; whoever lands second keeps both rows.

State at 10:05, 2026-12-12: **on hold** at the owner's request through the desk, so that the other projects can close first. No new lanes, and no heavy or Windows slots, until the desk sends "go: repo-trim". Lead: "Free session dispatcher routing", since 21:29 on 12-11.

- **Merged since 05:50:**
  - OS1 (#2404): the operator sheet scripts moved to `ops/hart-ops/publications/`; the `.docx` is content-identical.
  - F1c (#2400): C13 `git()` copies 15 → 9. Five review findings were verified: 3 confirmed and fixed, 2 wrong.
  - F1b (#2417): C13 "one work-state module" is now yes, through `work_state.py`, with `lead_takeover.py` split out of `lanes.py`. C12 is +39. `orient.py` is 605 lines, still 5 over seam C15.
  - Page PRs: the S1-F replan (#2405), Q1 (#2407), Q7 (#2418) and P1 (#2422).
- **Open, and what each needs on "go":**
  - **F3 #2412** (the ceiling check): the one exception to the hold. Two findings were verified and fixed (row parsing, and the example date); 3 were wrong and 1 pre-existing. It lands once `make ready` passes, before clean-merges' CM-5c.
  - **M-b #2429** (tests to their domain): review done, with 0 important findings and 2 nits that won't be fixed. It needs the W0 snapshot, base `f506ba1ef` against head `9bd52736b` (script: `mb-snap.sh` in the lead's scratchpad; `make snapshot` twice, then `make snapshot-compare`). Eight tests stay where they are, because moving them would add crossings; see the PR.
  - **S1-Fb** (the approved deletions; branch `agent/claude/s1-fb`, worktree `wf_5c278826-6dd-1`, no PR yet): `make ready` stops at the habits ratchet when tests are deleted. If F42 (#2423) has landed, run `make ready` again. Otherwise build the trim records on Windows with `make remote CMD="python3 factory/ci/trim_coverage.py <base> <head>"` (python3: the script isn't executable on WSL), then `make ready`. The PR body is in the lead's scratchpad, `s1fb-body.md`. Kept: `graph_file`, since tests use it.
- **Queue after "go":**
  - S1-Fc: after S1-Fb, since both touch `report_cards_v2.py`.
  - S1-Fa: `domains.toml`, after M-b.
  - S1-Fe: after S1-Fa, and on the desk's go once ux-aa closes.
  - S1-Fd: a shared `main()` helper; the in-process runner was measured, and saves under 1 s of wall time and 5 to 7 s of CPU.
  - E1: after F3.
  - The dead functions in `work_check.py` and `events.py`: after F1b, which has now merged.
  - P1: after F42 and F43; the owner previews the log.
  - H2, J1, J2, M-a, X1, X2, T-A and T-B, Q7: as in the waves above.
- **Process gaps found today:**
  - The lane workflow reported "0 findings" when triage starved at the 8-process cap. Filed as F43. Until it lands, read each lane's `left` text and verify findings with in-session finding-verifier agents.
  - `make ready` with deleted tests: filed as F42.
- **Measures (`make trim-score`, 09:30):**
  - C12: 56,848.
  - C13: `git()` 9 and 1; `main_checkout()` 7 and 2; PR-list readers 12 and 0; work-state yes.
  - C15: 4 seam files over 600 lines.

- **O merged (#2325, 23:01).** `make trim-score` after it:
  - C1 12; C3 7 of 7.
  - C4 8,157 counted, against 6,652 in the target text. The gap is not explained yet.
  - C5 169 rows: 89 start in a test, 22 go from Control to Layout.
  - C8 2 Site or data modules in Core.
  - C14 52 of 52 kept, all younger than 60 days (re-measure 2027-01-25).
- **O left for later lanes:**
  - `hartlib/layout/tests/master_edit.py` is published by name until M-b moves the two Factory tests that import it.
  - The baseline reason column is not required yet (K2).
  - The `fewer_tests` reading, and `still_there`'s id resolution.
- **Done since the 17:33 hand-off:** M1 Layout (#2279), T1c (#2273), F2 (#2300), the replan (#2322), O (#2325).
- **F2 as merged:** retired `digicon-disabled` (deploy gate G5 still runs it) and `mqtt-static`; merged `levels-svg` into `levels-page`, `devices-one-path` into `data-readers`, `goal-lines` into `coordinator-lines`; `check:portal` and `check:wiring-json` added to R26 and R47. **`phase02` kept:** its ISIS-sensor, secondary-OS-block and crossover-row checks have no other checker (verified); the seeded-fault test stays. Follow-ups in: timing rows from `guards.sh` and `docs_checks.sh` (runner `docs`), a worktree column, `trim_catches.py` reads main push runs (without `quiet_inputs`) and counts outputs. Real run: 4,865 runs, no catches for the six steps. Re-measure 2027-01-25.
- **F2 left:** `www/behind/agents.html` still lists the retired names; `levels-page` logs `skipped` where the plan is missing (honest, not fixed).
- **Measured, in `~/.cache/hart/trim/`:** `t0/` (coverage, `redundant.csv`, `mutants-0.json`, `redundant_killers.txt`), `f0/` (`catches.json`, `advisor-f2-verdicts.md`), `f2/catches.json`. Mutant replay on the box: `make remote CMD="python3 factory/ci/mutant_sample.py --replay $HOME/t0run/mutants-0.json --out $HOME/t0run/out"`.
- **Desk rules (2026-12-11):** launch only on `make capacity` and a desk go; lanes that share files go one at a time; `make sync-main` right before `make land`; claim `checks.toml`, `check.sh` and `unit_decls.py` before editing them, and unclaim in the same step as `make land`; message the desk only for owner questions, blockers, shared-file collisions, project start or close. After a session rename, run `make takeover PROJECT=repo-trim` again so the Lead line carries the new name (until ML-L4).
- **Next:** the waves in "Replan" above (O merged 23:01). Superseded order: M1's remaining PRs (Ops, Site, Control, Factory), X3; after M1: M2, M3, S1 (P-11's dead rows from the lone-scripts CSV; sweep the hosts' crontabs before deleting), F1, T2–T6 (each with the mutant replay), X1, X2, J1 (skip the four scripts P-11b handled), J2 (also `export_site_runs.py`), S3, W2, F3, S2.
- **Close-out:** the report of criterion 18 before `make close-project`.
- **T1c follow-ups (nits left out):** make the guards read the trim job's fall decision; `no-sysmon` hides coverage's slower-core warning on every run.
- **Sessions:** hart-61 (pipeline-clarity; P-7 #2305 lands after F2). When the `sml_snapshot.py` move leaves `docs/wiring/scripts`, put the scopes of R27, R30, R32, R33, R35–R38, R40, R46 and R51 back to `docs/wiring/scripts/**`.
- **Rule of thumb:** a high review on every guard, hook, `checks.toml` or `check.yml` change; each finding through finding-verifier before it is fixed.

## Lessons so far (2026-12-11)

What worked:

- **Measure before cutting.** T0 and F0 changed the plan. 137 tests on the "redundant" list kill a mutant, and most zero-catch checks were too young to judge, so F2 retires 3 checks, not 39.
- **An advisor (Fable) for process calls.** R0's ruling classes, F2's verdicts and D10 came back fast and reasoned, so the owner got only the real choices.
- **Verifying review findings before fixing them.** About half of the high-review findings were nits or wrong; the verified ones (T1's test-file counting, R1's scope edge cases, R3's zero-lamp pass) were real bugs.
- **Replanning with the advisor once an ETA slipped by a day.** The 12-11 replan made the gaps measurable: each lane names the criterion it moves.

What broke, and why:

- **T1 and T1b passed review but were never run on real data.** Another session found that 9 of the 14 suites fail under coverage, and that Ops' venv has no coverage module. That cost a lane, T1c. A tool that gates other people's PRs needs one real end-to-end run in its own PR.
- **One wide PR held twelve lanes.** RP-L5 (#2248, 231 files) blocked M1, T2–T6, S1, J1–J2 and X1–X3 for hours. Waiting was right, but that idle time should have gone to the plan and briefs.
- **A stale claim.** R2's claim on `checks.toml` stayed after #2251 merged, and the desk saw it as held. Release a claim in the same step as `make land`.
- **`boundaries_baseline.csv` conflicts on nearly every move.** M1 conflicted twice: with main and then with W1. Rebuild it from `check_boundaries.py --list` and keep only the rows that still cross; never merge it by hand.
- **Moved test helpers.** M1 moved `master_edit.py` and its siblings, and three tests in other domains still loaded them through `hartlib.root.use("tools/hartlib/tests")`. `move_path.py` doesn't rewrite that string. Before moving a tests folder, grep for its path.
- **Shared scratch files.** Two lane agents wrote their PR body to the same scratchpad `body.md`. Give each lane its own file name.
- **Publishing whole folders.** It clears baseline rows cheaply but hides crossings into `tests/`. O published the files the deploy reads, by name.
- **An owner note on a project page read as a ruling.** The rulings check took an owner-and-date note in parentheses for a new standing rule. Cite the replan's question instead.

What I'd change:

- In each lane brief, say "prove it on real data in this PR" for any tool that judges other PRs.
- Plan lanes so they touch the boundary baseline one at a time, or have a lane rebuild it as its last step.
- Hand off at about 60% context rather than 70%. Any lane still running at hand-off reports to the old session.
- **A seeded-fault proof covers only what it seeds.** F2's `phase02` proof seeded 2 faults; the review found 3 more the check caught and nothing else did. List every assertion of a check before retiring it, and seed each one or keep the check.
- **Releasing a shared-file claim early works when the diff is only deletions.** F2 released `checks.toml` once its edits were final so P-7 could start; F2 still landed first.
