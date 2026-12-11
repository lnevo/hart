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

- Land this page.
- Start T0 and R0 now.
- Start R1 and R2 when PMR-L2 lands.
