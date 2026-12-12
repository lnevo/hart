# Repo trim R0: ruling scopes and drafts (2026-12-11)

Status: archived 2026-12-12; lane R1 (#2205) used it
Parent: [repo-trim](../../../../wiki/projects/repo-trim.md), lane R0

Goal: Paper proposal for lane R1 of repo-trim: a class and `scope` for each of the 57 rows in `wiki/rulings.toml`, the restatements that can be cut to an id, and drafts of three folder `AGENTS.md` files. The coordinator folds it into R1's brief, then archives it.

Every glob below was matched against `git ls-files` with the owner lookup of `factory/pipeline/domains.py`, and each matches tracked files of one domain. Classes follow the table in repo-trim.md (D2). Class names: **A-global**, **A-session**, **A-domain** (active, by domain), **D-guarded** (dormant, an enforcer stops the act), **D-carried** (dormant, `carried_by`), **W** (withdrawn).

## Counts

| Class | Rows |
|---|---|
| A-global | 4 (R2, R21, R26, R54) |
| A-session | 2 (R22, R58) |
| A-domain | 15 (Layout 8, Control 2, Ops 3, Site 1, Wiring 1) |
| D-guarded | 31 |
| D-carried | 3 (R23, R24, R55) |
| W | 2 (R11, R20) |

The table of repo-trim.md matches all 57 rows. Classes I would look at again are under "Classes to check".

## Rulings

The last column holds the enforcer that stops the act for a dormant row, and `carried_by` for the three carried rows.

| Id | Class | Proposed scope | Dormant: enforcer or carried_by |
|---|---|---|---|
| R1 | A-domain (Control) | `["tools/hosts/**"]` | |
| R2 | A-global | `"all"` | |
| R3 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:operating-flag` |
| R4 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:private-name`, `check:public-text` |
| R5 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:main-checkout`, `hook:.claude/hooks/edit_guard.py:edit-main-checkout` |
| R6 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:push-to-main`, `commit-on-main` |
| R7 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:force-push` |
| R8 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:admin-merge` |
| R9 | A-domain (Layout) | `["jmri/build/schematic/**"]` | see "Classes to check" |
| R10 | A-domain (Layout) | `["jmri/**", "cats/**"]` | |
| R11 | W | none (moves to `[[withdrawn]]`) | |
| R12 | A-domain (Layout) | `["jmri/**", "cats/**"]` | |
| R13 | D-guarded | `["jmri/layouts/hart/parked/**", "docs/parked/**"]` | `check:parked` |
| R14 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:kill-shared-name` |
| R15 | A-domain (Ops, Site) | `["ops/**", "www/**", "docs/website/**"]` | |
| R16 | A-domain (Control) | `["tools/hosts/**", "external/lcos-bridge", "jmri/AGENTS.md"]` | |
| R17 | D-guarded | `["external/lcos-bridge"]` (narrowed) | `hook:.claude/hooks/edit_guard.py:edit-vendor` |
| R18 | D-guarded | `"all"` | `check:tracked-policy` |
| R19 | D-guarded | `"all"` | `hook:.claude/hooks/main_guard.py:stage-everything` |
| R20 | W | none | |
| R21 | A-global | `"all"` | |
| R22 | A-session | `"session"` | |
| R23 | D-carried | `"session"` | `carried_by` = the `capacity` target of the `Makefile`, which runs `factory/agent/capacity.py` (neither names R23 yet) |
| R24 | D-carried | `"session"` | `carried_by` = `.claude/skills/whats-left/SKILL.md` (does not name R24 yet) |
| R25 | A-domain (Site) | `["www/**", "docs/website/**"]` | |
| R26 | A-global | `"all"` | |
| R27 | D-guarded | `"all"` (as the lane brief says; see "Classes to check") | `check:habits`, `hook:.claude/hooks/check_after_edit.py:comment_problem` |
| R28 | D-guarded | `[".claude/skills/coordinate/**"]` | `check:agent-docs` |
| R29 | A-domain (Layout) | `["jmri/build/anyrail/**"]` | |
| R30 | A-domain (Layout) | `["jmri/**"]` | |
| R31 | A-domain (Ops) | `["ops/**", "jmri/layouts/hart/operations/**"]` (the file is under `jmri/`) | |
| R32 | A-domain (Layout) | `["jmri/layouts/hart/data/**"]` | |
| R33 | D-guarded | `["jmri/**"]` | `check:name-copies` |
| R34 | D-guarded | `["www/**"]` | `test:www/scripts/tests/test_industry_ids.py` |
| R35 | D-guarded | `["docs/wiring/scripts/**"]` | `test:factory/audit/tests/test_lcos_standard.py::SyntheticTest` |
| R36 | D-guarded | `["docs/wiring/scripts/**"]` | `test_lcos_standard.py::OverflowRuleTest` |
| R37 | D-guarded | `["docs/wiring/scripts/**"]` | `test_lcos_standard.py::OverflowRuleTest` |
| R38 | D-guarded | `["docs/wiring/scripts/**"]` | `test_lcos_standard.py::OverflowRuleTest` |
| R39 | D-guarded | `["jmri/build/schematic/**"]` | `tool:jmri/build/schematic/check_approved.py` |
| R40 | A-domain (Layout, Wiring) | `["jmri/build/schematic/**", "jmri/layouts/hart/data/**", "docs/wiring/**"]` | |
| R41 | D-guarded | `[".claude/**"]` | `check:agent-docs`, `test_agent_docs_descriptions.py` |
| R42 | D-guarded | `"all"` | `check:rulings`, `test_check_rulings.py::OwnerMarks` |
| R46 | D-guarded | `["jmri/layouts/hart/data/**"]` | `test_lcos_routes.py`, `test_wiring_freeze.py::TheNodes` |
| R47 | D-guarded | `["tools/hosts/remote/**"]` | `test:tools/hosts/tests/test_build_remote_profile.py` |
| R48 | A-domain (Layout) | `["jmri/layouts/hart/scripts/**"]` | |
| R49 | A-domain (Wiring) | `["docs/ap/electrical/**"]` | |
| R50 | A-domain (Ops) | `["external/sts-*"]` (narrowed) | |
| R51 | D-guarded | `["jmri/layouts/hart/data/**"]` | `test:tools/hartlib/src/hartlib/layout/tests/test_devices_pair.py::TheMerge` |
| R52 | D-guarded | `["factory/agent/**"]` | `test:factory/audit/tests/test_land_up_to_date.py::UpToDate` (`make land` reads the setting) |
| R53 | D-guarded | `[".cursor/**"]` | `check:cursor-mirror` |
| R54 | A-global | `"all"` | |
| R55 | D-carried | `"session"` | `carried_by` = `.claude/skills/owner-preview/SKILL.md` (names R55) |
| R56 | D-guarded | `["factory/agent/**"]` | `tool:factory/agent/eta.py`, `test_eta_ship.py` |
| R57 | D-guarded | `["docs/report-cards/**"]` | `tool:factory/agent/report_cards.py`; see "Classes to check" |
| R58 | A-session | `"session"` | |
| R59 | D-guarded | `["docs/report-cards/**"]` | `tool:factory/agent/report_cards_gate.py` |
| R60 | D-guarded | `["tools/hartlib/*", "tools/env/**"]` (see "Classes to check") | `check:hartlib-not-installed` |

Notes on the scopes:

- R17: the hook matches `external/lcos-bridge/(lcos|reference)`, but `external/lcos-bridge` is a submodule, so the only tracked path is the folder itself (owned by Control). `check_rulings.py` can only match that one path.
- R50: `external/sts-*` matches the three submodule paths. `external/sts-*/**` adds `external/sts-docker-data` (81 files, Ops). `external/**` as a whole spans Factory, Ops and Control, so it cannot stay.
- R16: the bridge runs as a host service (Control); `jmri/AGENTS.md` is where agents read about it, so the proposal names that file as a Layout glob.
- R23, R24, R55 get `"session"` because the R1 check allows `"all"` only on safety rows and R21, R42, R54.
- R31: `ops/**` holds none of the `Operations.xml` files. They are `jmri/layouts/hart/operations/` (Layout), so the scope names both.
- The `carried_by` check needs the file to name the id. `.claude/skills/owner-preview/SKILL.md` names R55 now. `.claude/skills/whats-left/SKILL.md` names no id, and neither the `capacity` target nor `factory/agent/capacity.py` names R23; R1 adds the ids there.

## Classes to check

The page's class looks wrong, or open to a decision, for these rows. I did not change any.

- **R9 (active, Layout).** Enforced by `check_approved.py`, `gate.sh` and a test that refuses a bare approve, and the row has no `gap`. By D2 that reads as dormant guarded. The part no check sees is an agent approving for the owner.
- **R42 (dormant, `"all"`).** The check stops a new owner mark without a row and a row leaving outside `[[withdrawn]]`. The first sentence, "a correction fixes the work, not the rules", has no gate (`why` is not set; the enforcer is a check). Root `AGENTS.md` carries the rule at length. Dormant is defensible; an agent still needs the sentence, so the root line stays.
- **R13 (dormant).** The row's own `gap` says listing a parked feature as pending is judgment; `check:parked` covers files only. Close to active.
- **R57 (dormant, Factory).** The `gap` says no check compares a score in `scores.json` with the grader at its commit. A score with an adjustment added passes. That is judgment with a test on the grader only, so active (Factory) is closer than dormant.
- **R60 (dormant).** The `gap` lists hand-typed installs and `pip` or `uv` lines in scripts as unchecked. It is an owner row, so `"all"` is refused by the R1 rule, and it spans Core, Layout and Ops. I proposed the Core files, where the packaging lives.
- **R27 (dormant, `"all"`).** An owner row, so the R1 check ("all" only on safety rows and R21, R42, R54) would refuse it. The brief says R27 becomes `"all"`. Either R1 adds R27 to that list or R27 takes a Python glob per domain; `**/*.py` alone spans seven domains, so it cannot stay.
- **R1 (active, Control).** Enforced by `gate.sh` and two tests. The `gap` is only "the gate cannot tell who set the discard variable". Borderline; keeping it active is safe.
- **R52 (dormant).** Its `gap` says the strict setting lives outside the repo and `make land` only warns when it is off. GitHub stops the act and no repo tool does. Fine as dormant, but a repo-only reader cannot confirm it.
- **R3 and R14.** Both are guarded by hooks that match patterns. Dormant is right, but the hooks do not bind a plain shell outside Claude (Cursor has no hooks).

## Restatements that can be cut to an id

Places where a dormant row's text is written out in an `AGENTS.md` or a skill. No edits made.

| File and line | Row | What it says | Cut to |
|---|---|---|---|
| `AGENTS.md:32` | R42 | "A correction fixes the work, not the rules. Only a ruling the owner says stands ... becomes a row in `wiki/rulings.toml`, with its enforcer (R42)." | A line naming `wiki/rulings.toml` and R42 (keep the example words; they are the rule's trigger) |
| `AGENTS.md:12` | R5 | "the main checkout is read-only" | `(R5)`; short already |
| `AGENTS.md:23`, `:25`, `:27` | R3, R4, R17 | The Safety list names each act and its id | Stay as ids only; they are not long. If Safety is cut to an id list, drop the act names, since the hook message says it |
| `AGENTS.md:37` | R23 | "Launch on `make capacity CAN=light\|edit` (R23)" | Keep the command; drop nothing else |
| `jmri/AGENTS.md:9` | R13 | "Parked features live in `jmri/layouts/hart/parked/`. Do not list or fix them; see `docs/parked/UNPARK.md`." | "Parked features: `jmri/layouts/hart/parked/` (R13)" |
| `cats/AGENTS.md:5` | R11 | Never decompile `cats.jar` | Kept by D3 as a fact; no cut |
| `.claude/skills/dashboard/SKILL.md:16` | R56 | The refusal rule: "refuse while its lane or project ETA has passed, printing the command again with `ETA=`", the `ETA=` forms, and the merged-outside-`make land` note | Keep the `ETA=` forms (how to use the tool); cut the sentence that restates the refusal to "(R56)" |
| `.claude/skills/coordinate/merging.md:7` | R8, R52 | "never with `--admin`" and the `strict` reading and WARNING | `(R8)`; the strict text is in R52 |
| `.claude/skills/coordinate/merging.md:9` | R52 | "`main` requires `check` to pass on the PR's head and the branch to be up to date with main (`strict`; R52 ...)" | "Up to date with main and `check` green on the head (R52)" |
| `.claude/skills/coordinate/merging.md:11` | R7 | "never rebase; force-push is blocked" | `(R7)` |
| `.claude/skills/session-lifecycle/SKILL.md:32` | R14 | "stop each by its id or PID (never `pkill -f` on a shared name)" | "stop each by its id or PID (R14)" |
| `.claude/skills/tables-pull/SKILL.md:23` | R5 | "The split refuses the main checkout." | Leave: it is a tool fact |
| `.claude/skills/operating-flag/SKILL.md:20-30` | R3 | The list of what the guard blocks | Keep: the skill carries the how-to for setting and clearing; only the "What it blocks" list restates R3 and ADR-025 |
| `.claude/skills/signals/SKILL.md:43-49` | none | Not a dormant row | None |

I found no skill that repeats R4, R6, R18, R19, R27, R41, R46, R47, R51, R53, R57, R59 or R60 at length. The longer duplicates of dormant text sit in `docs/agent/folder-rules-background.md` and `.claude/agents/*.md`, which this lane did not read.

## Drafts

The three drafts are `www/AGENTS.md`, `tools/hosts/AGENTS.md` and `docs/wiring/AGENTS.md`, each in its own folder. Word counts are in the PR body.

## Follow-ups from the report-card gate (2026-12-11)

- The ax measure `agents_md_words` sums every `AGENTS.md`, so the three new files lowered it (accepted in `docs/report-cards/drops.csv`, advisor verdict). After PR #2168 lands, the measure becomes root `AGENTS.md` plus the largest sum on one directory chain below it, with bands `[[800,10],[950,9],[1200,8],[2000,6]]` (advisor; a process call). This belongs to R1.
- The schematic chain (root, `jmri/`, `jmri/build/schematic/`) loads 889 words, over DoD item 3's "about 800". A later repo-trim lane trims it; the Control chain is 829 after this PR's trim.
