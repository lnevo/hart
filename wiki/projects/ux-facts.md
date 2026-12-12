# UX facts register (2026-12-12)

Status: active
Lead: ux-facts, since 2026-12-12 15:40

Goal: The Website UX card's two content areas, Facts sourced and Value to readers, are scored by a script from a facts register, with no agent answers. Option A of the ux-aa hand-off ([ux-aa.md](ux-aa.md), Next), approved by the owner through the desk: any cited source counts. Expected card about 9.82.

## Why

- Facts sourced (`content_answered_share`) is the script's share over `factory/agent/ux_content_answers.csv`, whose answers agents write; Value to readers (`audience_answered_share`) is a reviewer's yes, partly or no on the 16 questions in `factory/agent/ux_content.toml`. The close rescore's reviewer counted 8.49 for Facts against the script's 9.12.
- A register makes both areas a fetch and a string match: a fact either reads the same on every page that names it, with a source the page lists, or it does not.

## Design

- `docs/data/site_facts.csv` and its sidecar `site_facts.columns.csv` (ADR-039; checked by `factory/repo/check_data.py`). Columns: `id`, `text` (the exact words or value a page must show), `pages` (id-list of site paths), `question` (one of the 16 question ids in `ux_content.toml`, or empty), `source` (id-list into `site_sources.csv`), `note`.
- `docs/data/site_sources.csv` and its sidecar: `id`, `title`, `kind` (primary: ICC, STB, SEC, Federal Register, court, RRB; or published, press, web), `url` (empty for a printed source). The hand-off named `www/data/publications.json` for source ids, but that file is the operating publications list (17 shop and crew documents), not history sources; the history pages keep their sources in each page's Sources list, so the register gets its own sources master.
- A fact is sourced when each of its source ids is in `site_sources.csv` and every page in `pages` lists that source's URL in its Sources list (a source with no URL, such as a printed book, by its exact title). Facts sourced is the share of facts that are sourced and whose `text` is found, after whitespace and entity normalisation, on every named page; a fact missing from one page fails. Value is the share of the 16 questions whose facts are all present.
- Rubric ux-5 swaps the two judged areas for these shares. It touches `factory/agent/report_cards_v2.toml`, `ux_changed.py`, `.claude/workflows/rescore.js` (file pattern; the content reviewer step goes), `ux_remote.py`, `test_report_cards_v2.py`, and the new scoring script.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| UF-0 | This page and the Active projects line | lead | | | In review |
| UF-1 | Rubric ux-5: the facts register scorer (both shares from live pages), its test, and the five files above | process-engineer, high review | #2439 merged; `make inflight` for F47 on `report_cards_v2.py` (make sync-main before land if it overlaps) | | Waiting for #2439 |
| UF-2 | Seed `site_facts.csv`, `site_sources.csv` and their sidecars from #2466's wording (about 75 dated facts) and the 17 checklist facts in `ux_content.toml`, mapped to the 16 questions | data-lane | | | Starting |
| UF-3 | Sources for three gaps: the Shenango closing (January 2016), the P&OV 1923 Pittsburgh Plan note (source it or drop it), CSX/P&LE (ICC Finance Docket 32055) | archive-researcher (read-only); its wording goes to UF-2 or the history rewrite | | | Running |
| UF-R | Rescore (R62) under ux-5, `LOCAL=1` | lead (rescore workflow) | UF-1, UF-2 | | |

One lane at a time on `make capacity` and a `make inflight` check, in the desk's slot order. Findings go through finding-verifier; the lead lands each PR with `make land`.

The history pages are being rewritten for readability in another session's PR, keeping #2466's hedges and cites word for word. UF-2 pins strings from #2466's wording; the lead tells that session which strings are pinned, so the rewrite keeps them.

## Definition of done

- Facts sourced and Value to readers are scored by script under ux-5, recorded in a full R62 run.
- `ux_content_answers.csv` and the content reviewer step no longer feed the card.
- Card about 9.82.

## Next

1. UF-2 and UF-3 now; UF-1 once #2439 merges.
2. Send the pinned strings to the readability rewrite session.
3. UF-R, then `make close-project PROJECT=ux-facts`; tell the desk.

## Lessons so far
