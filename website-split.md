# Should the website move to its own repo? (JOB 127)

Crew report, not owner approval. Analysis only, on `origin/main` at `417e5a365`, 29 December 2026. No code or data changed.

## Summary

**Recommendation: keep one repo for now, and give the website one way in.** One command in HART would gather everything the website takes from the railroad (drawings, crew data, wiring, logos, documents) into one build folder that is not committed. The website build would read `www/` and that folder, and nothing else. This is option C below, about 10 to 13 PRs.

Why not split now:

- **The two halves change together.** Since 1 December, 441 merges changed `www/`, and 254 of them (58%) also changed files outside it. After a split, much of that work would need two PRs, landed in the right order.
- **The website build reads 235 files outside `www/`**: 88 Python files (22,870 lines) and 147 data, drawing and logo files.
- **The photo originals stay on the Mac either way.** They are not in git, so the deploy still runs there.

A split gets much cheaper once option C is done: about 9 to 12 more PRs. Done directly, it is about 20 to 25, because the same untangling has to happen in the same step as the move.

**Live data after a split.** Railroad facts would still be made in HART and sent to the website as a package stamped with the HART commit. The website's own content (photos, articles, menu, history charts) would move with it. What the web server or the Mac writes by itself (answers, invites, status data) would work as it does now.

**One gap exists today, whatever is decided.** A merge deploys the website only when it changed a file under `www/` (`factory/ship_merge.py:445`). Since 1 December, 17 merges changed railroad data the website build reads and changed nothing under `www/`, so they started no deploy. The site stayed behind until the next website merge or a deploy by hand. Fixing that is step 1, one PR; it widens your decision D1222-2def on when the site deploys itself, so it needs your go.

## 1. Size

`git ls-files www`: **818 files, 57.9 MB** (4,432 files in the whole repo). Text files hold 128,260 lines.

| Kind | Files | Lines |
|---|---|---|
| HTML | 136 | 35,380 |
| Python | 165 | 32,390 |
| JavaScript | 101 | 27,454 |
| CSS | 20 | 10,748 |
| SVG | 57 | 9,870 |
| JSON | 57 | 9,084 |
| Markdown | 10 | 1,813 |
| PHP | 4 | 692 |
| Shell, CSV, text, other text | 15 | 829 |
| Pictures, video, PDF, icon, licence | 253 | not counted |

| Folder | Files | Lines | What it is |
|---|---|---|---|
| `www/scripts` | 225 | 39,189 | the build, the deploy and their tests (124 test files, 18,161 lines) |
| `www/assets` | 262 | 9,834 | pictures and drawings, 28.5 MB |
| `www/admin` | 22 | 15,009 | the signed-in pages |
| `www/data` | 52 | 8,355 | tracked data; 36 of the 52 are recorded speed runs |

The figures I was asked to test:

| Figure | Found |
|---|---|
| 52 files in `www/data` | Correct |
| 23 pages load data | **39 of 120 public pages** load a content data file; 22 of those load `crew.json`. Eight admin pages load data too. The menu file `site.json` is left out, as the header loads it on every page that has one |
| about 42,100 lines | Not reproduced. 8,355 lines are tracked. With the five generated files `make site-data` adds there, 20,996. In the built site, where the JSON is spread over more lines, 47,883 |

Pages by data file (page HTML and the scripts it includes):

| Data file | Pages |
|---|---|
| `crew.json` | 22: the crew sheets and maps, and the Primer |
| `gallery.json` | Photos, Build, Primer |
| `archive.json`, `fleet-gallery.json` | Photos (`fleet-gallery.json` also on Speed runs) |
| `briefing.json`, `industries.json` | Primer |
| `articles.json` | Articles, History |
| `plants-lineage.json`, `chartiers-lineage.json` | Plants; Railroads |
| `publications.json`, `about.json`, `videos.json` | Publications; About; Build |
| `speedmatch/` | Speed runs |
| `layout-index-cats.json`, `layout-index.json` | Layout Explorer; Device viewer |
| `wiring-inventory.json`, `tables-browser.json` | Wiring viewer; Tables file |
| `lcos-sheets.json` | LCOS sheets, LCOS differences |

## 2. What outside `www/` writes to it or reads from it

`git grep -lE '\bwww/' -- ':!www' ':!archive'` finds **223 files with 1,130 mentions**: 80 Markdown, 70 test files, 44 code files, 29 tables and settings. Many are comments. The working ties are below.

### Writers

| Who | What it writes | After a split |
|---|---|---|
| `ops/hart-ops/publications/crew_master.py:199`, through `www/scripts/site_views.py:98` | `data/crew.json` | goes in the package |
| `ops/lib/hartops/map_revision.py:38`, `jmri/build/schematic/publish_draft.py:700` | `crew/maps/*/index.html`, revisions in `data/publications.json` | send revision and date as data; the site fills the page |
| `jmri/build/anyrail/levels_page.py`, through `site_views.py:118` | `build/track-plan.html` | goes in the package |
| `docs/wiring/scripts/node_grid_svg.py`, through `site_views.py:127` | `assets/behind/lcos-node-grid.svg` | goes in the package; its workbook is only on the Mac |
| `ops/hart-ops/card_pipeline/site_gallery.py:35` | adds cars to `data/fleet-gallery.json` | sends new entries; the site adds them |
| `jmri/layouts/hart/scripts/speedmatch/dashboard/export_site_runs.py:35` | `data/speedmatch/` | goes in the package |
| `jmri/build/schematic/evolution.py:70` | film, poster and dates on `behind/panel-evolution.html` | film goes in the package; the site fills the dates |
| `factory/agent/housekeeping.py:332`, `factory/ship_merge.py:49` | run the build-times feed (`admin/data/build-times.json`, not tracked) | stays in HART: it measures HART |

### Readers

| Who | What it reads | After a split |
|---|---|---|
| `factory/ship_merge.py:50,445`, `factory/ship.py:346` | changed `www/` paths, then runs the deploy | the website repo starts its own deploy, and a HART merge that changes the package starts one too |
| `factory/repo/orient_deploy.py:74`, `tools/hosts/deploy/ci_wait.py:101`, `tools/hosts/deploy/site_wait.csv` | commits and paths under `www/` | move to the website repo, or read its deploy record |
| `factory/pipeline/checks.toml` | 15 of 37 steps name `www/` | site checks move; the rest check the package |
| `factory/pipeline/golden.toml:14` | the site build is one of 4 steps; 19 of 32 comparison kinds name `www/` | the site step moves; HART compares the package |
| `factory/pipeline/snapshot_outputs.py:51`, `golden_counts.py:15,165`, `manifest_base.py:24-27` | site scripts, page and view names | follow `golden.toml` |
| `factory/ci/path_kinds.csv` (13 rows), `unit_extra.csv` (12), `unit_decls.py`, `select_checks.py`, `risky_paths.csv:18` | which checks a changed path runs | site rows move |
| `factory/check.sh:399,415` | the site unit tests | move; unit-portal is 108 of 531 weighted CI seconds (`shard_weights.tsv`) |
| `factory/audit/check_ai_speak.py:34`, `check_token_contrast.py:15`, `check_public_text.py`, `portal_inputs.py:44` | pages, CSS, the published-files list | move, or are needed in both repos |
| `factory/repo/check_json.py:705-709`, `check_data.py` | five site JSON files, three site CSV files | move; the checker is needed in both repos |
| `factory/audit/ux_changed.py:24`, `factory/agent/ux_facts.py:28`, `ux_remote.py:22` | import the page-measuring code in `www/scripts`, which imports `ux_facts` back (`ux_measure.py:25,28`) | the loop has to be cut first |
| `jmri/build/schematic/publish_draft.py:78` | imports `www/scripts/screenshot.py` | move that helper to `tools/hartlib` |
| `docs/ops/session4/facts.py:20` | the job order in `data/briefing.json` | needs that list on the HART side |
| `factory/data/entities.csv` | 16 rows name a `www/` file as master or copy | rows for the site's own masters move |
| 54 test files in `factory/audit`, 5 in `factory/ci`, 11 elsewhere | mention `www/`; some read real pages, others use made-up paths | sort one by one |
| `factory/mk/build.mk:35,36,40`, `hosts.mk:19` | `make site-data`, publications, `make deploy-site` | become package and site commands |
| 8 agent files and 8 skill files in `.claude/`, 7 pipeline pages | paths and commands | rewrite; the site agents move |

No hook in `.claude/hooks` or `.githooks` names `www/`. The CI workflow names no `www/` path; it chooses checks through the tables above.

ADR-044 says nothing imports from the site. The three `ux_` files, `golden_counts.py` and `publish_draft.py` do today.

## 3. What `www/` takes from the rest of the repo

**At build time.** I ran the full site build and recorded each file its Python opened: 235 outside `www/`.

| Kind | Files |
|---|---|
| Python: `tools/hartlib` 46, wiring scripts 14, JMRI and CATS scripts 18, factory 8, other 2 | 88 |
| Files named in `www/scripts/published-files.json` (87 entries: benchwork 58, `docs/ops` 12, publications 11, station maps 4, speed matching 2) | 84 opened |
| Industry logos from `ops/hart-ops/operator_logos` | 32 |
| Masters and settings: `tables.xml`, device, mast, switch and wiring tables, the CTC desk, rulings, the remote profile | 31 |

Of the 73 Python files in `www/scripts` (tests left out), 36 use `hartlib` or `hartops`, and 9 use the layout or operations parts. Of the 124 site test files, 76 name a folder outside `www/`.

Four pages have numbers filled in from the checkout: `behind/tables-file.html`, `behind/jmri-additions.html`, `library/repository-guide.html` and `behind/agents.html`.

Two parts are mounted at build time: `/sessions/` from `external/crew-call` with `ops/crew-call` (`portal_sessions.py`), and the remote profile zip (`prepare_site.py:337`).

**At deploy time.** `deploy_hartrailroad.sh` uses the deploy lock, timing, CI wait and event scripts in `tools/hosts/deploy`, and needs `media/`, `ops/car-cards/` and the logos. The same script also publishes the status portal, which comes from `factory/status` and not from `www/`.

**At run time.** Public pages read only files the build made. The admin pages read `/status/data/*.json` and load three status portal scripts (`www/admin/index.html:1192-1193`, `www/admin/signals/index.html:477-478`). `www/admin/api/decisions_lib.php:61` reads the status summary. Links to HART on GitHub appear 41 times on 13 pages; they would still work.

## 4. Live data

"Package" means the folder of railroad data HART would make for the site. "Changes" counts commits since 1 December.

### Made from railroad masters

| File | Source | Who refreshes it, when | Tracked | Changes | After a split |
|---|---|---|---|---|---|
| `crew.json` | `ops/hart-ops/data/crew.json`, `industries.csv`, schematic title block | `make publications` or a schematic publish | yes | 7 | package |
| `tables-browser.json`, `layout-index.json` | `tables.xml`, device tables | every site build | no | built | package |
| `layout-index-cats.json` | the CTC desk, layout index | every site build | no | built | package |
| `wiring-inventory.json` | wiring tables | every site build | no | built | package |
| `lcos-sheets.json` | signal snapshot, masts, wiring | every site build | no | built | package |
| `industries.json` | hand copy of names, slugs and blurbs in `industries.csv`; a test compares them | by hand | yes | 1 | package, built from the master |
| `fleet-gallery.json` | car and loco masters | `cars.py site --apply`, after new photos | yes | 1 | site keeps the list; HART sends new entries |
| `speedmatch/` (37 files) | speed matching logs | exported by hand after a session | yes | 0 | package |
| `publications.json` | text by hand; schematic and map revisions by script | by hand and at a schematic publish | yes | 6 | site keeps the text; revisions in the package |

### The website's own

All are tracked, edited by hand in a PR, and would move with the site.

| File | Notes | Changes |
|---|---|---|
| `gallery.json` | also edited in the local preview and by `add_build_photos.py`; originals only on the Mac | 5 |
| `archive.json` | also edited in the local preview; text and credits checked against `www/scripts/archive_catalogue.csv`; originals only on the Mac | 5 |
| `briefing.json` | HART's session paperwork reads its job list | 4 |
| `plants-lineage.json`, `chartiers-lineage.json` | history charts; logos come from `ops/` | 2, 5 |
| `site.json`, `about.json`, `articles.json`, `videos.json`, `voices.json` | menu, text, links | 10, 4, 0, 2, 0 |
| `invites.json` | never published | 1 |
| `www/remote/jobs.json` | job choices on the invite page | not counted |

### Timed, merge and server data

| Data | Source and time | Tracked | After a split |
|---|---|---|---|
| `/status/data/*.json` | `factory/status/build.py` on the Mac, by cron each minute; skipped while nothing changed, for up to 3 minutes | no | stays in HART |
| `/admin/data/build-times.json` | rebuilt on the Mac after each landing, live at the next site deploy | no | stays in HART |
| `/admin/data/rulings.json` | `wiki/rulings.toml`, every site build | no | stays in HART |
| Decision answers | written on the web server by `admin/api/decisions.php`; the Mac reads them through a signed feed | no | no change |
| Remote dispatcher invites | database on the web server, written by `remote/api.php` | no | no change |
| Crew Call answers | the app's private folder | no | no change |
| `search-index.json`, sitemap, `llms.txt`, thumbnails | every site build | no | made by the site repo |

### How it would run after a split

1. A HART merge that passes its checks makes the package and stamps it with the HART commit.
2. The website deploy takes the newest passing package, builds the site, and records both commits.
3. A changed package starts a website deploy even when no page changed.
4. If a new package breaks a page, the site can go back to the previous package without undoing the HART merge.
5. A change of data shape takes two PRs: HART sends the new field first, then the page uses it.

## 5. Options

PR counts are my estimates from the ties above.

| | A. Full split now | B. One committed data folder | C. One package, built and not committed |
|---|---|---|---|
| Work | 20 to 25 PRs | 6 to 8 PRs | 10 to 13 PRs |
| What breaks | every writer and reader in part 2 at once; golden and CI tables; agents and skills; `make land` deploys | paths of the moved files; generated files are back in git, against ADR-036 | little at once: each step keeps the site the same; the local preview must build the package first |
| What gets better | site PRs run only site checks; HART loses 818 files; outside helpers could work on the site alone | one place to look | one place to look, no generated files in git, the import loop is gone, a later split is mostly a move |
| Day to day | two PRs in order for shared changes; two sets of checks, hooks and agent files; `hartlib` checkers shared or copied | about 12,600 generated lines (0.7 MB) in PRs again, with conflicts when two layout PRs overlap | about the same as today; one extra build step |

**B** is quicker, but ADR-036 took generated files out of git because parallel PRs kept conflicting on them.

**A smaller variant**, which works with any option: a section with no railroad data can be its own repo mounted at build time, as `/sessions/` is. The exam and `/play` pages (30 files) are the likeliest. It helps little, since they cause few of the ties.

### Recommendation: C, then look again at the split

| Step | What | PRs | Useful with no split? |
|---|---|---|---|
| 1 | Deploy the site when a merge changes railroad data it reads. `factory/audit/portal_inputs.py` already lists its inputs | 1 | **Yes, fixes the gap above** |
| 2 | Stop other code importing from `www/scripts`: move `screenshot.py` to `tools/hartlib`, run the page measuring as a command | 2 | **Yes** |
| 3 | Build `industries.json` from `industries.csv` | 1 | **Yes, ends a hand copy** |
| 4 | One command that makes the package: the generated files, crew data, track plan, node grid, listed documents, logos, remote profile | 2 to 3 | **Yes** |
| 5 | Send page numbers as data (four filled pages, map revisions, film dates) and let the site fill its own pages | 2 | **Yes** |
| 6 | Make the site build and local preview read only `www/` and the package | 1 to 2 | **Yes**, and it shows whether a split would work |
| 7 | Put the status portal's upload in a script of its own | 1 to 2 | Mostly tidying; needed for a split |

If you then split: create the repo with its history and checks (2 to 3), publish and fetch the package (2), take the site out of HART's checks, golden and CI tables (3 to 4), move agents, skills and documents (1 to 2), switch the deploy over (1). That is 9 to 12.

The main risk in C is step 5, where a page could lose a filled number; comparing the built site before and after each step shows it.

## Questions for the owner

1. **Go for option C, starting with steps 1 to 3?** I recommend yes. They are 4 PRs, and each is worth having alone.
2. **If you split later, do the admin pages stay with HART?** I recommend yes. They show HART's own work and read the status portal's data and scripts. `admin/` and `admin-feed/` would then need the same protection from the site deploy that `status/` has.
3. **`/option`, `/cuts` and `/agents` (58 files): would they move?** `golden.toml:114` calls them temporary pages you will remove. I propose no removal.

## Not checked

- The recorded build ran without the Mac's photo originals and without `external/crew-call`, so the 235 files are a minimum. Files opened by programs other than Python are not in it.
- The page count comes from reading page and script source. No browser was used.
- The 58% counts merges that changed both sides. I did not read them to see how many would really need two PRs.
- The 17 merges changed files the build opens. I did not check whether each changed a visible page, or how long the site stayed behind.
- Nothing on the web server or the Mac was looked at. Cron and server behaviour come from the scripts and documents.
- How much of the repo's git history belongs to `www/`.
- No check suite, golden run or trial split was run.
