# UX facts register (2026-12-12)

Status: done (2026-12-12)

Goal: The Website UX card's Facts sourced and Value to readers areas are scored by a script from a facts register, with no agent answers (owner's Option A: any cited source counts). Rubric ux-5 and the register are on main; the UF-R rescore records the card.

## Why

- Facts sourced (`content_answered_share`) is the script's share over `factory/agent/ux_content_answers.csv`, whose answers agents write; Value to readers (`audience_answered_share`) is a reviewer's yes, partly or no on the 16 questions in `factory/agent/ux_content.toml`. The close rescore's reviewer counted 8.49 for Facts against the script's 9.12.
- A register makes both areas a fetch and a string match: a fact either reads the same on every page that names it, with a source the page lists, or it does not.

## Design

- `docs/data/site_facts.csv` and its sidecar `site_facts.columns.csv` (ADR-039; checked by `factory/repo/check_data.py`). Columns: `id`, `text` (the exact words or value a page must show), `pages` (id-list of site paths), `question` (one of the 16 question ids in `ux_content.toml`, or empty), `source` (id-list into `site_sources.csv`), `note`.
- `docs/data/site_sources.csv` and its sidecar: `id`, `title`, `kind` (one of the values in `site_sources.columns.csv`, which describes each), `url` (empty for a printed source). The hand-off named `www/data/publications.json` for source ids, but that file is the operating publications list (17 shop and crew documents), not history sources; the history pages keep their sources in each page's Sources list, so the register gets its own sources master.
- A fact is sourced when each of its source ids resolves in `site_sources.csv` with a URL or a title (UF-1b, #2480); whether each page lists the source is reported, not scored. Facts sourced is the share of facts that are sourced and whose `text` is found, after whitespace and entity normalisation, on every named page; a fact missing from one page fails. Value is the share of the 16 questions whose facts are all present. Under ux-5, ux-measure fetches no outside site (UF-5); same-origin links are checked as before.
- Rubric ux-5 swaps the two judged areas for these shares. It touches `factory/agent/report_cards_v2.toml`, `ux_changed.py`, `.claude/workflows/rescore.js` (file pattern; the content reviewer step goes), `ux_remote.py`, `test_report_cards_v2.py`, and the new scoring script.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| UF-0 | This page and the Active projects line | lead | | #2470 | Merged |
| UF-1 | Rubric ux-5: the facts register scorer (both shares from live pages), its test, and the five files above | process-engineer, high review | #2439 merged | #2476 | Merged |
| UF-1b | A fact is sourced when its source id resolves in the register; page cites reported only | process-engineer | UF-1 | #2480 | Merged |
| UF-2 | Seed `site_facts.csv` (125 facts), `site_sources.csv` (68 sources) and their sidecars, mapped to the 16 questions | data-lane | | #2482 | Merged |
| UF-3 | Sources for three gaps: the Shenango closing (January 2016), the P&OV 1923 Pittsburgh Plan note, CSX/P&LE (ICC Finance Docket 32055) | archive-researcher (read-only) | | (in UF-2's register) | Done |
| UF-S | Drop the parked /guides/ pages from the UX slices (they broke every ux-measure) | lead | | #2487 | Merged |
| UF-4 | /about/ says the era's years and why are still open (owner's pick); register fact era-about answers visitor-era | site-builder | | #2489, #2490 | Merged, deployed |
| UF-5 | Under ux-5, ux-measure fetches no outside site (owner ruling) | process-engineer | | #2491 | Merged |
| UF-R | Rescore (R62) under ux-5, `LOCAL=1`; three earlier runs measured nothing (the /guides/ slices, a screenshot timeout, an outside link) | lead (rescore workflow) | UF-1, UF-2, UF-S, UF-5 | #2494 | Merged |

One lane at a time on `make capacity` and a `make inflight` check, in the desk's slot order. Findings go through finding-verifier; the lead lands each PR with `make land`.

The history pages are being rewritten for readability in another session's PR, keeping #2466's hedges and cites word for word. UF-2 pins strings from #2466's wording; the lead tells that session which strings are pinned, so the rewrite keeps them.

## Definition of done

- Facts sourced and Value to readers are scored by script under ux-5, recorded in a full R62 run.
- `ux_content_answers.csv` and the content reviewer step no longer feed the card.
- Card about 9.82.

## Next

Nothing planned. The next project (owner ruling through the desk) rates sources by kind: primary (ICC, STB, SEC, Federal Register, court, RRB, EPA, government), secondary (books, newspapers, historical societies), weak (Wikipedia only, blog or forum, the company's own claim, an ad). Facts sourced is weighted by tier, with the weights proposed in its PR for the owner; `site_sources.csv`'s `web` kind splits into wikipedia, blog, company and ad. No outside fetch, ever.

Left open:

- `wiki/report-cards.md` still describes the old agent content pass for Facts sourced and Value to readers; a docs-keeper job.
- An optional `unit_decls.py` line so `test_ux_facts` reruns when the register, `ux_content.toml` or `www/briefing/index.html` change.
- Facts worded differently across pages: #3064 gave the mast pairs and the dates one wording each, so nothing is open here. The register lists only the pages that agree.
- `visitor-ho-scale` quoted the home lede before its approved rewording; its text now matches the lede word for word, so the register scores facts 127 of 127 and value 16 of 16 (ux-faults-1222).
- 21 facts' pages do not list their source (reported only under UF-1b).

## Retro

What worked:

- The register made both content areas a script: UF-R scored Facts sourced and Value to readers from `site_facts.csv` with no agent answers, card 9.85 (#2494).
- Owner rulings through the desk became lanes the same evening: the /about/ era line (UF-4), source existence counts (UF-1b), no outside fetch (UF-5).

What to fix:

- UF-R took four runs: the /guides/ slices broke ux-measure (fixed by #2487), a screenshot timed out, and an outside link hung (fixed by UF-5 #2491). The rescore workflow sends ux-measure to Windows when the Mac is busy and has no way to pass `LOCAL=1`; the lead forced it in a script copy. A process-engineer lane should let `LOCAL=1` be passed through `.claude/workflows/rescore.js`.
- The rescore's write step stopped at make ready ("this looks like a project") because its body had no Lane line; the lead shipped #2494 by hand. The workflow should start the body with the project's Lane line when it is given one (UF-R).
