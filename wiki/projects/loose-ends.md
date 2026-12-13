# Loose ends (2026-12-12)

Status: active
Lead: fresh, since 2026-12-12 23:05

Goal: Close what the last projects left open, in the owner's order (make answer D1212-d545): source-kind weighting for Facts sourced first, then the still-open items, then the friction fixes, then the 12 C and D code-card files.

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
| LE-1b | Facts sourced weighted by tier. Tiers: primary (ICC, STB, SEC, Federal Register, court, RRB, EPA, government), secondary (published, press, historical society) and weak (wikipedia, blog, company, ad). A fact takes its best source's tier. The weights are proposed in the PR for the owner, plus the card's score under them. Nothing is fetched. Files: the ux-5 facts scorer, its test, `factory/agent/report_cards_v2.toml` | process-engineer, high review | LE-1a | #2504 | Landing (high review: 3 confirmed, fixed; left: an unrated kind stops the run, though check_data already refuses one). Owner D1213-d44c: weights A, 1 / 0.85 / 0.5 |

### 1. Still open

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| CO-L5 | `bin/cars review --redo BATCH`, then a one-pass crop | | | | Parked by the owner (car-cards-optimize, answer 6); not launched |
| LE-1c | Owner answers D1213-d44c: HART's own article is `blog`, and a fact it cites a source for also lists that source (Q5); `lamptech-ge` is `published` (Q7) | data-lane | LE-1a | #2506 | Landing |
| LE-1d | Switch the Website UX card to rubric ux-6, with a `drops.csv` accept row citing D1213-d44c (card about 9.85 to 9.73) | process-engineer | LE-1b, LE-1c | | |
| LE-2 | Remove `_match_by_number` and `_match_in_text` from `process_car_images.py`. Since CO-L2 only their tests reach them, so the tests go too | tool-fixer, low review | | #2497 | Merged |
| LE-3 | Sync ledger `ops/hart-ops/card_plugin_sync.csv`: classify the about 60 same-named pairs whose bodies differ (`same`, `by-design`, `pending-upstream`, `pending-port`). The plugin is read as text only | data-lane | | #2499 | Merged (96 rows: 62 by-design, 4 pending-port, 30 same) |
| LE-3b | The card sync check hashes function bodies only, not the module constants they read (the plugin's `FOREGROUND_ROW_FRAC`, HART's `crop_settings.CROP`), so a by-design note saying "same values" can go stale (LE-3 review, confirmed). File: `factory/audit/check_card_plugin_sync.py` | tool-fixer | | | |
| LE-4 | `.claude/workflows/rescore.js`: three fixes. (a) Record code-card points through `report_cards_v2.py record` with v2 provenance, not by hand (#2425 was closed for this). (b) Pass `LOCAL=1` through to ux-measure. (c) Start the write step's PR body with the project's Lane line when it is given one (ux-facts retro) | process-engineer, high review | | #2498 | Merged (high review: 3 confirmed, fixed. The field is `args.onMac`, since the private-hosts check reads the other spelling as a host name. Left: no guard for a missing code measures list in the wiki) |
| LE-5 | Remove the WSL `~/hart/.venv` symlink (owner-approved 2026-12-12). It is gated: first every open branch must have merged a main with #2321 and #2339. Check `git branch -r --no-merged`, each open PR's base and the operating flag | lead | Gate holds | | |
| LE-6 | Triage's lock and wait budget holes (#2450 took three fix rounds). Find what is still open in `make triage`'s budget and split the budget out as its own unit with tests, rather than patching it again | process-engineer, high review | LE-10 | | |
| LE-7 | P&OV R-1: OCR the STB R-1 annual reports (1970 and 1973) once the owner has downloaded them, on `make capacity CAN=heavy` with `-P 2`, and settle #4's model (see LE-7 below) | archive-researcher (read-only) | | | |

### 2. Friction

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| LE-8 | Sessions forget their name after `/clear`: the start-up hook prints the session's name, and `make takeover` checks it | process-engineer | | | |
| LE-9 | The subagent guard blocks `make ready ONEOFF=1` | process-engineer, high review | | | |
| LE-10 | An empty lane review reads as 0 findings; it reads as unverified or a failed lane instead (F43's case still seen) | process-engineer | | #2505 | Review fix in make ready (medium review: 1 confirmed, fixed: the head must match the PR's) |
| LE-11 | `make ready` sends heavy checks to Windows whenever the Mac's load is over 3, and the Windows slots stay held after the run | process-engineer, high review | | | |
| LE-12 | The report-cards UX slices are checked against the sitemap, so a parked page drops out by itself (UF-S's /guides/ case) | process-engineer | LE-4 | | |
| LE-13 | Deploy checks the live site after it runs and re-runs on a miss | tool-fixer | | | |
| LE-14 | The worktree sweep removes `agent-*` fan-out worktrees whose edits merged | process-engineer | | | |
| LE-15 | Notes from read-only agents (researcher, advisor, verifier) persist: their lead writes the note from the report, or a note path they may write | process-engineer | | | |
| LE-16 | `make orient` gets a line for a lane branch with no local worktree | process-engineer | LE-14 | | |
| LE-20 | `make ready` treats a heavy-slot shortage as busy, so `HART_BUSY_LOAD` alone can't keep a run on the Mac (repo-trim) | process-engineer | LE-11 | | |
| LE-21 | Agent-tool worktrees get an empty plugin submodule, and the command classifier refuses its init (repo-trim; LE-3 read the plugin from the main checkout) | process-engineer, high review | | | |
| LE-22 | After an `le_stretch` change the plugin cache is cold, and the first Windows run times out (repo-trim) | tool-fixer | | | |
| LE-17 | The report-card gate says whether a drop is the PR's own change or main's | process-engineer, high review | | | |

### 3. Code card

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| LE-18 | List the 12 C and D files from `report_cards.py files` on main, with what holds each down. Group them into lanes of about three files each, and note which ones repo-trim's open lanes touch | lead | Group 2 | | |
| LE-19+ | Raise each file to B+ (the standard bootstrap, splits at seams) or document why it stays | tool-fixer or the owning agent | LE-18 | | |

### LE-7 notes

The archive researcher (2026-12-13) found the two R-1 PDFs on stb.gov (37 and 50 MB, too large to fetch). Online rosters (enthusiast sites, kind `blog`) give #5 as an EMD SW1 (serial 14058, 3/1951, ex-Allegheny & South Side) and #4 as an EMD SW8 (serial 15872, 1/1952). A 1990 photo caption also says SW8. The P&OV page calls #4 an SW9, citing the blog, so its text waits on the R-1. The ICC Valuation Docket 1041 report (1927) is a catalog record only online.

### Also left open (from ux-facts)

- `wiki/report-cards.md` still describes the old agent content pass for Facts sourced and Value to readers. This is a docs-keeper job, and it goes after LE-1b so the page names the tiers.
- An optional `unit_decls.py` line so `test_ux_facts` reruns when the register changes. It is a shared file, so it needs a claim (`make claim`).

## Shared files

repo-trim is running #2484 (`domains.toml`, `factory/`), SA-0 and S1-Fe. `factory/pipeline/checks.toml` and `jmri/build/schematic/approval.py` are claimed by repo-trim. Before each lane, the lead runs `make inflight` and claims any `factory/` shared file the brief names. A lane whose files overlap an open repo-trim PR waits for that PR to merge.

## Definition of done

- Facts sourced is weighted by source tier, with weights the owner picked.
- Every row in groups 1 and 2 is merged, parked by the owner, or moved to a named page.
- The 12 C and D files are B+ or have a written reason.
