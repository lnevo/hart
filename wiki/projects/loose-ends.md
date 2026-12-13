# Loose ends (2026-12-12)

Status: done (2026-12-13)

Goal: Close what the last projects left open, in the owner's order (make answer D1212-d545): source-kind weighting for Facts sourced first, then the still-open items, then the friction fixes, then the 12 C and D code-card files. Groups 0 and 1 are done; group 2 waits on repo-trim's P1 for its last ready.py lanes, and group 3's code-card lanes are merged.

## Why

- Owner ruling D1212-7d53: a citation that exists in the register counts, and sources are rated by kind (Wikipedia only rates lower). Third-party links are never fetched to score. ux-facts closed with every resolving source counted the same.
- car-cards-optimize, process-followups and ux-facts each closed with items in their Next or Left open lists. The ux-facts and repo-trim retros named friction that costs runs.
- The code card is A+ 9.702 with 12 C and D files. H-A's standard bootstrap (#2483) is the lever that raised three of them.

## Lanes

Groups run in order (0, 1, 2, 3). Inside a group, lanes run on `make capacity` and a `make inflight` check, with at most two editing lanes at once while the Mac's load is over 3. Lanes that share a file run one after another (the Starts after column). Findings go through finding-verifier, and the lead lands each PR with `make land`.

### 0. Source-kind weighting

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| LE-0 | This page and the Active projects line | lead | | #2496 | Merged |
| LE-1a | `docs/data/site_sources.csv`: split `web` into `wikipedia`, `blog`, `company` and `ad`, and add `EPA` and `government` to the kind enum. Update the sidecar and `check_data.py`'s enum if it holds one. Each reclassified row is listed in the PR body | data-lane | | #2500 | Merged (35 of 69 rows changed kind; six classification questions go to the owner with LE-1b) |
| LE-1b | Facts sourced weighted by tier. Tiers: primary (ICC, STB, SEC, Federal Register, court, RRB, EPA, government), secondary (published, press, historical society) and weak (wikipedia, blog, company, ad). A fact takes its best source's tier. The weights are proposed in the PR for the owner, plus the card's score under them. Nothing is fetched. Files: the ux-5 facts scorer, its test, `factory/agent/report_cards_v2.toml` | process-engineer, high review | LE-1a | #2504 | Merged (high review: 3 confirmed, fixed). Owner D1213-d44c: weights 1 / 0.85 / 0.5 |

### 1. Still open

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| CO-L5 | `bin/cars review --redo BATCH`, then a one-pass crop | | | | Parked by the owner (car-cards-optimize, answer 6); not launched |
| LE-1c | Owner answers D1213-d44c: HART's own article is `blog`, and a fact it cites a source for also lists that source (Q5); `lamptech-ge` is `published` (Q7) | data-lane | LE-1a | #2506 | Merged |
| LE-1d | Switch the Website UX card to rubric ux-6, with a `drops.csv` accept row citing D1213-d44c (card about 9.85 to 9.73) | process-engineer | LE-1b, LE-1c | #2511 | Merged. The `drops.csv` accept row was not added: the lead adds it at the next ux-measure or rescore. The rubric descriptions in `factory/pipeline/map/factory.toml` are fixed in LE-0. LampTech has one source row, already `published` (D1213-1797) |
| LE-2 | Remove `_match_by_number` and `_match_in_text` from `process_car_images.py`. Since CO-L2 only their tests reach them, so the tests go too | tool-fixer, low review | | #2497 | Merged |
| LE-3 | Sync ledger `ops/hart-ops/card_plugin_sync.csv`: classify the about 60 same-named pairs whose bodies differ (`same`, `by-design`, `pending-upstream`, `pending-port`). The plugin is read as text only | data-lane | | #2499 | Merged (96 rows: 62 by-design, 4 pending-port, 30 same) |
| LE-3b | The card sync check hashes function bodies only, not the module constants they read (the plugin's `FOREGROUND_ROW_FRAC`, HART's `crop_settings.CROP`), so a by-design note saying "same values" can go stale (LE-3 review, confirmed). File: `factory/audit/check_card_plugin_sync.py` | tool-fixer | #2513 | Merged (three fix rounds: tuple-unpacked constants, `from . import mod` reads, settings read through an alias) |
| LE-4 | `.claude/workflows/rescore.js`: three fixes. (a) Record code-card points through `report_cards_v2.py record` with v2 provenance, not by hand (#2425 was closed for this). (b) Pass `LOCAL=1` through to ux-measure. (c) Start the write step's PR body with the project's Lane line when it is given one (ux-facts retro) | process-engineer, high review | | #2498 | Merged (high review: 3 confirmed, fixed. The field is `args.onMac`, since the private-hosts check reads the other spelling as a host name. Left: no guard for a missing code measures list in the wiki) |
| LE-5 | Remove the WSL `~/hart/.venv` symlink (owner-approved 2026-12-12). It is gated: first every open branch must have merged a main with #2321 and #2339. Check `git branch -r --no-merged`, each open PR's base and the operating flag | lead |  | Done 2026-12-13: gate held (no open PRs; every live worktree had #2321 and #2339). The owner ran the removal |
| LE-6 | Triage's lock and wait budget holes (#2450 took three fix rounds). Find what is still open in `make triage`'s budget and split the budget out as its own unit with tests, rather than patching it again | process-engineer, high review | #2519 | Merged (high review: 0 findings). Left by design: the 0.5 s settle is not budgeted; killed triage leaves verifiers running |
| LE-7 | P&OV R-1: OCR the STB R-1 annual reports (1970 and 1973) once the owner has downloaded them, on `make capacity CAN=heavy` with `-P 2`, and settle #4's model (see LE-7 below) | archive-researcher (read-only) | |  | Done 2026-12-13: the R-1s list 2 diesels, 2000 hp, 1 leased out, no models (see LE-7 notes). Follow-ups LE-7b, LE-7c |

### 2. Friction

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| LE-7b | Owner D1213-a109, then D1213-5cab: two rows in "P&OV at a glance" after Apr 27, 1962: "1970, 1972-76" (two diesels, 2,000 hp, one leased out; no models; the leased engine may be a third) and "1977" (a third diesel, 2,900 hp). ICC source rows per year, fact `pov-r1-diesels`, the De Franco print lines checked. SW9 prose and roster unchanged | site-builder | #2516 | Merged and deployed |
| LE-7c | Read the later P&OV R-1s (1974 on, stb.gov/wp-content/uploads/R-1/): one showing 3 diesels settles #5's arrival. Manual download, then read-only research | archive-researcher | Owner downloads | | Done 2026-12-13 (1970, 1972-79; see LE-7 notes). Owner D1213-5cab: two rows, applied in LE-7b |
| LE-8 | Sessions forget their name after `/clear`: the start-up hook prints the session's name, and `make takeover` checks it | process-engineer | | #2509 | Merged |
| LE-9 | The subagent guard blocks `make ready ONEOFF=1` | process-engineer, high review | #2529 | Merged (high review: 0 findings). `VERBOSE=1` on make ready stays refused, on purpose |
| LE-10 | An empty lane review reads as 0 findings; it reads as unverified or a failed lane instead (F43's case still seen) | process-engineer | | #2505 | Merged (medium review: 1 confirmed, fixed. Left: a review with findings needs no head; the builder's review_findings still use reviewed()) |
| LE-11 | `make ready` sends heavy checks to Windows whenever the Mac's load is over 3, and the Windows slots stay held after the run | process-engineer, high review | LE-20, repo-trim P1 | #2554 | Merged with LE-22 (high review: 1 plausible, fixed). A slot whose holder pid is gone is free at once (`remote_busy`, `win_run.sh` take_lock). Load1 alone kept: 13 days of samples show adding load5 changes 4% of choices (evidence in `docs/pipeline-map/checks-and-remote.md`) |
| LE-12 | The report-cards UX slices are checked against the sitemap, so a parked page drops out by itself (UF-S's /guides/ case) | process-engineer | LE-4 | #2537 | Merged (low review: 0 findings). The fix is in `www/scripts/ux_measure.py` and `ux_pages.py`. Left: a misspelled slice name now reads as parked (stderr only) instead of failing, and the parked names are not in the run's JSON |
| LE-13 | Deploy checks the live site after it runs and re-runs on a miss | tool-fixer | | | Parked by the owner until the clean baseline is tagged (D1213-237b, which supersedes D1213-ce0b): the deploy has no live check after the copy today, so this adds one |
| LE-14 | The worktree sweep removes `agent-*` fan-out worktrees whose edits merged | process-engineer | #2524 | Merged (high review: 0 findings). `worktrees.py` is at 799 lines: the next change needs a split |
| LE-15 | Notes from read-only agents (researcher, advisor, verifier) persist: their lead writes the note from the report, or a note path they may write | process-engineer, high review | | #2531 | Merged (high review: 0 findings). The read-only agents put the note in their report and the caller writes it. Left: lane.js still asks every lane agent for a progress file |
| LE-16 | `make orient` gets a line for a lane branch with no local worktree | process-engineer | | #2528 | Merged (high review: 0 findings). Left: orient fetches `origin main` only |
| LE-20 | `make ready` treats a heavy-slot shortage as busy, so `HART_BUSY_LOAD` alone can't keep a run on the Mac (repo-trim) | process-engineer, high review |  | #2547 | Merged (high review: 3 confirmed, fixed). A set `HART_BUSY_LOAD` now counts only the load, so a taken Mac heavy slot waits on the Mac; unset, nothing changes |
| LE-21 | Agent-tool worktrees get an empty plugin submodule, and the command classifier refuses its init (repo-trim; LE-3 read the plugin from the main checkout) | process-engineer, high review | | #2530 | Merged (high review: 0 findings): `make wt-submodules`. Left: some docs and refusal messages still name the raw git command |
| LE-22 | After an `le_stretch` change the plugin cache is cold, and the first Windows run times out (repo-trim) | process-engineer, high review | with LE-11 | #2554 | Merged with LE-11: Windows checks get 5400 s when the branch changes the plugin layer files or submodule. Seeding the cache from the Mac cannot work (key includes `sys.version`). Not measured on a real cold run |
| LE-23 | Owner report: the subagents count on the status portal's work page was empty | process-engineer | | #2522 | Merged and deployed. Dangling transcript links blanked the count, and workflow agents were never counted |
| LE-24 | `factory/audit/factory_ceiling.csv` merges: GitHub cannot run the local `csv-rows` driver, so `make land` stops with "GitHub's answer is stale" and the lead merges main by hand (owner, via the desk) | process-engineer, high review | LE-11 | #2555 | Merged (high review: 2 confirmed, fixed). The stops came from land's resync giving up without a usable worktree; GitHub ignores merge drivers, so `merge=union` could not help. `land_resync.merge_here` now makes the clean merge commit itself (`git merge-tree`, `commit-tree`) and pushes it unforced; `check_merged` and GitHub's `check` run on the new head. Left: a branch deleted between land's read and the push is recreated (`--force-with-lease` would breach ADR-042); `ready_overlap.AFTER` still says the second lander reruns make ready; repo-trim's page still lists the known risk |
| LE-12b | LE-12 follow-up: a misspelled slice name fails again (parked judged from git history, since /guides/ is gone from `www/`), and the parked names go in the run's JSON | process-engineer, medium review | LE-12 | #2556 | Merged (medium review: 0 confirmed, 1 plausible left: a typo that exactly equals an old page stem passes as parked). Rule: `git log --name-only` over `www/` lists every page that ever existed. Left: the dark-only run does not record parked names; a shallow clone fails a parked name as a typo |
| LE-17 | The report-card gate says whether a drop is the PR's own change or main's | process-engineer, high review | #2521 | Merged (high review: 0 findings) |

### 3. Code card

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| LE-18 | List the 12 C and D files from `report_cards.py files` on main, with what holds each down. Group them into lanes of about three files each, and note which ones repo-trim's open lanes touch | lead | | | Done 06:3x: 9 C and D files on main (see LE-18 notes) |
| LE-19a | Standard bootstrap: `factory/status/layout.py`, `speedmatch/dashboard/publish_live.py`, `speedmatch/pom_guard.py`, `render_le_layout.py` | tool-fixer | LE-18 | #2533 | Merged (high review: 0 findings; one fix round: the renderer's bootstrap now works from a copy outside the repo). `layout.py` and `publish_live.py` keep one path edit each, with the reason (the status copy has no `jmri/`; the Pi has no hartlib). PNG pixels identical |
| LE-19b | Arguments and complexity: `render_le_draw.py` (output byte-identical), `tools/signal_twin/train.py` | tool-fixer | LE-18 | #2534 | Merged (high review: 0 findings; synced after #2533, PNG rebuilt with identical pixels). `mast_kinds` keeps one C901 |
| LE-19c | Jython: `jmri/scripts/jython_siblings.py`, `speedmatch/jython/stop_test.py` (Jython 2.7: a path edit or a broad except may have to stay, with the reason written down) | tool-fixer | LE-19a | #2535 | Merged (high review: 0 findings). `jython_siblings.py` 3.10 to 3.20, below B+: the path edit is its purpose, the broad except wraps any sibling error, Jython has no hints (`# why:` comments). `stop_test.py` split into helpers; its two broad excepts stay so the job still sends speed 0 |
| LE-19d | `tools/hosts/mac/dispatcher/decide.py` (arguments, complexity) | tool-fixer, medium review | D1213-7085 | #2548 | Merged (review: 0 findings). Owner kept the AI dispatcher (D1213-7085). `Track` bundle, `decide` split; grade 3.19 to 4.00. Left: `plan.py` `best_path` has 6 arguments |

### LE-18 notes

Listed 2026-12-13 06:3x from `report_cards_code.file_penalties` on origin/main (B- is 3.2, B+ is 3.48). There are 9 C and D files, not 12: the rest rose since 12-12.

| Grade | Lines | File | What holds it down |
|---|---|---|---|
| 2.76 | 549 | `jmri/layouts/hart/scripts/speedmatch/pom_guard.py` | path-edit 2, untyped |
| 2.79 | 172 | `jmri/layouts/hart/scripts/speedmatch/dashboard/publish_live.py` | import-exit, path-edit, root-climb 2, untyped |
| 2.80 | 302 | `jmri/layouts/hart/scripts/render_le_layout.py` | path-edit 2, C901 |
| 2.94 | 446 | `tools/signal_twin/train.py` | C901 x2, PLR0912 x2, PLR0913 |
| 3.00 | 141 | `factory/status/layout.py` | path-edit, root-climb |
| 3.05 | 474 | `jmri/layouts/hart/scripts/render_le_draw.py` | PLR0913 x2 |
| 3.10 | 91 | `jmri/scripts/jython_siblings.py` | path-edit, BLE001 x2, untyped |
| 3.15 | 110 | `jmri/layouts/hart/scripts/speedmatch/jython/stop_test.py` | BLE001 x2, C901, PLR0912, PLR0915, untyped |
| 3.19 | 146 | `tools/hosts/mac/dispatcher/decide.py` | PLR0913, C901 |

No open repo-trim PR touches these files. repo-trim's lane J will later move speedmatch and the CPython tools out of `jmri/layouts/hart/scripts`, so the LE-19 lanes fix the files in place and move nothing.

Re-measured 2026-12-13 12:0x on origin/main 534b759 with `report_cards_code.file_grade` (no scores.json write; rescoring is monthly, D1213-6e87, no score goals, D1213-6bde): 0 of 830 graded files are below B- (3.2). Of the nine above, eight are B+ or better (`decide.py`, `render_le_draw.py`, `train.py` 4.00; `render_le_layout.py` 3.80; `pom_guard.py` 3.76; `stop_test.py` 3.60; `layout.py`, `publish_live.py` 3.50). `jython_siblings.py` is 3.20 with its written reason (LE-19c). The definition of done's third line is met.

### LE-7 notes

The archive researcher (2026-12-13) found the two R-1 PDFs on stb.gov (37 and 50 MB, too large to fetch). Online rosters (enthusiast sites, kind `blog`) give #5 as an EMD SW1 (serial 14058, 3/1951, ex-Allegheny & South Side) and #4 as an EMD SW8 (serial 15872, 1/1952). A 1990 photo caption also says SW8. The P&OV page calls #4 an SW9, citing the blog.

The R-1s (the owner's downloads: `~/Downloads/stb-r1/PandOV_R-1_1970.pdf` and `PandOV_R-1_1973.pdf`) both have a text layer. Schedule 2801, Inventory of Equipment (printed p.32; PDF p.39 in 1970, p.40 in 1973), shows the same figures both years: Diesel 2 units, aggregate 2000 h.p., 1 leased to others; no models or road numbers. 2000 hp fits an SW9 (1200) plus an SW8 (800). That rules out two SW9s and leans toward #4 being an SW8 (low confidence; two 1000 hp units also fit). No 600 hp SW1 appears. That does not date #5: Schedule 2801's instruction 3 counts a unit leased out for a year or more in column (i) only, so the leased unit may be a third engine. No page text was changed. The ICC Valuation Docket 1041 report (1927) is a catalog record only online.

LE-7c (2026-12-13) read 1970 and 1972-79 from page images (1971 not downloaded). Schedule 2801 (Schedule 710 from 1978), Diesel row b/c/d/e/f/g/h.p./i:

- 1970 and 1972-76: 2/0/0/2/0/2/2000/1, every year.
- 1977: 2/1/0/3/0/3/2900/1: one unit added, rated 900 hp. Column (i) stays 1, so the leased unit did not come back.
- 1978-79: 3/0/0/3/0/3/2900/1. The 1979 scan is faint.

Rent from locomotives (account 504): $9,462 (1970), $9,150 (1972), $9,125 (1973; on line 503 in 1974-75), $19,000 (1976), $22,000 (1977). Schedules 1302 and 1303 are depreciation bases, not rents; 1303 shows no equipment leased out. No report names a model, a number or a lessee. Whether the leased unit is a third engine stays open (about 55% that it is). A 900 hp unit is not a stock SW1 (600 hp): if #5 is the 1977 addition, its SW1 listing conflicts with the R-1. This stays in these notes, not on the page (D1213-5cab). Renders are in `~/Downloads/stb-r1/le-7/r/`.

### Also left open (from ux-facts)

- `wiki/report-cards.md` still describes the old agent content pass for Facts sourced and Value to readers. This is a docs-keeper job, and it goes after LE-1b so the page names the tiers.
- An optional `unit_decls.py` line so `test_ux_facts` reruns when the register changes. It is a shared file, so it needs a claim (`make claim`).
- The first ux-measure or monthly rescore on ux-6 adds the `drops.csv` accept row citing D1213-d44c (desk, 2026-12-13). Whoever runs that measure adds it.

## Hand-over (le-lead, 2026-12-13 12:0x)

The lead is le-lead (since 09:06; took over from hart-13 via "fresh"). Page edits collect in the tenure page worktree `.claude/worktrees/loose-ends-page`, branch `agent/claude/le-lead-page` (D1213-fd94: one page PR per tenure). A new lead runs `make takeover PROJECT=loose-ends` inside that worktree and ships it once at close.

- Owner decisions this tenure: D1213-7085 (keep the paused AI dispatcher; LE-19d done as a refactor), D1213-fd94 (one page PR per tenure, no lane-row-only PRs, batch only same lead, tier and domain; ready and gate files alone), D1213-0fe5 (P1's live progress lines are fine). The desk added LE-24 for the owner. Close: a C and D re-measure only, no scores.json write (D1213-6bde, D1213-6e87).
- Closed 2026-12-13 12:5x: every lane merged or parked (LE-13 and CO-L5 parked by the owner). LE-1d's `drops.csv` accept row citing D1213-d44c moves to the next monthly rescore (D1213-6e87). LE-22 merged inside #2554, so its portal ETA ended at close (see `wiki/lessons.md`).
- Left, recorded only (no lanes): `worktrees.py` at 799 lines (split when next touched); lane.js still asks lane agents for a progress file; some docs name the raw submodule git command instead of `make wt-submodules`; orient fetches `origin main` only; a stray tracked `tools/hosts/win_run.sh-e` (from 3f45ac2e7); `plan.py` `best_path` has 6 arguments.
- Learned: a watcher keyed on "Lane P1 of repo-trim" missed P1 because its body says "Lane P1 of wiki/projects/repo-trim.md"; match the page path. A tenure page branch must be a fresh name (see `wiki/lessons.md`).

## Shared files

repo-trim is running #2484 (`domains.toml`, `factory/`), SA-0 and S1-Fe. `factory/pipeline/checks.toml` and `jmri/build/schematic/approval.py` are claimed by repo-trim. Before each lane, the lead runs `make inflight` and claims any `factory/` shared file the brief names. A lane whose files overlap an open repo-trim PR waits for that PR to merge.

## Definition of done

- Facts sourced is weighted by source tier, with weights the owner picked.
- Every row in groups 1 and 2 is merged, parked by the owner, or moved to a named page.
- The 12 C and D files are B+ or have a written reason.
