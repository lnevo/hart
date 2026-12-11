# Repo trim (2026-12-11)

Status: active
Coordinator: Hartlib platform architecture, since 2026-12-11 01:05

Goal: A slimmer, cleaner repo after [platform-modularity](platform-modularity.md): rules printed by domain, tests in their own domain and cut only on proof, and fewer crossings and leftovers in `tools/`. Planned; lanes start after PMR-L2 lands.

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
| D8 | Out of scope | Moving `jmri/layouts/hart/scripts` (a host runtime path), reshaping "Wiring and docs" (ADR-044 D4), the Factory plugin, R60's bootstrap blocks |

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
4. **Tests in place.** No test file imports only another domain's code.
5. **Crossings.** The boundary baseline is at most 40 rows (from 248), each with a reason. None starts in a test, and none goes from Control to Layout.
6. **Tests trimmed.** Test lines are at most 0.85 × code repo-wide and at most 1.0 per domain except Control, or the proven-redundant list is empty.
7. **Protection kept.** Per-domain line and branch coverage is no lower than T0. The seeded-mutant kill set is not smaller. The test files named as ruling enforcers are intact. `tests_held.py`'s `fewer_tests` becomes "coverage not lower".
8. **Code.** Non-test Python is at most 155k lines (provisional until S1 measures). `hartlib.layout` publishes at most 12 modules. Core holds no Site or data module. `tools/` holds only Core and Control.
9. **Size.** Files of 700 lines or more number at most 14 (from 28), and the code report card score is not lower.
10. **Moves.** Every move PR shows the W0 snapshot byte-identical.
11. **Scoreboard.** `make trim-score` prints each criterion above with its value and target.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| T0 | Measure: per-test coverage contexts, the redundant-test list, per-domain code and test lines, a seeded-mutant sample tool (heavy runs on the Windows box), `make trim-score` | process-engineer | now | | |
| R0 | Draft the three new `AGENTS.md` files and the scope edits on paper (the table above) | docs-keeper | now | | |
| R1 | `rulings.toml`: scope lists, `state = "dormant"`, `carried_by`, R11 and R20 to `[[withdrawn]]`; `check_rulings.py` rules (D1, D2); `make rules`; brief injection in `lane.js`; drop "(R20)" from root `AGENTS.md`; tighten R17 and R50 to one domain | process-engineer, high review | PMR-L2 | | |
| R2 | Domain ids to ADR-044 names (`control`, `site`, `factory`); every check step gets a domain id | process-engineer, high review | PMR-L2 | | |
| R3 | Guards that let R31, R48 and R49 go dormant | process-engineer | R1 | | |
| M1 | Tests to their domain: `tools/hartlib/tests` split by subpackage; `factory/audit/tests` into `factory/{agent,status,repo,pipeline}/tests` and out to the other domains. One PR per domain, W0 byte-identical | tool-fixer | R2 | | |
| M2 | `tools/` split: `signal_twin` → `jmri/build/`, `promo` and `ctc_history` → `www/`; `film_pace` and `hand_tables` out of Core | tool-fixer, schematic-builder (Layout) | M1 | | |
| M3 | Narrow Layout's published modules to at most 12; declare the deploy package's reads as Layout publishes | schematic-builder | M2 | | |
| T1 | `fewer_tests` becomes coverage-not-lower | process-engineer, high review | T0 | | |
| T2–T6 | Trim per domain (Factory, Layout, Core and tools, Ops, Site) by the criteria below | tool-fixer | M1, T1 | | |
| S1 | Function-level dead code and one-off scripts, by D5's criteria | tool-fixer | M1 | | |
| S2 | Stretch: Factory's checks read only what their `checks.toml` step declares in `inputs` and `quiet_inputs`; `free_reads` stays for tests only | process-engineer, high review | M3 | | |

R lanes and M lanes touch different files and can run together. Trims wait for the moves, because they edit the same files.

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
- In `factory/pipeline/map/domains.toml`, rename the domain ids to ADR-044's: `hosts` → `control`, `website` → `site`, `agents` → `factory`. Keep `extras` as a map-only lane, labelled so.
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

### T2–T6 and S1

After M1 and T1, briefs written when they start:
- **T2–T6:** one domain each, by the cut criteria below and the T0 redundant list.
- **S1:** D5's criteria, with the hosts sweep from W7 (Pi, Windows, the Mac's cron, LaunchAgents and desktop) for callers.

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

## Next

- Hold (Dispatch, 2026-12-11): repo-trim is fifth in priority. No edit lanes until multi-lead and platform-modularity-retro have landed; Dispatch sends the word.
- Then T0 and R0 on the owner's go; R1 and R2 once PMR-L2 lands.
