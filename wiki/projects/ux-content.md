# UX content (2026-12-11)

Status: active (2026-12-11)

Goal: The website UX card's content row measures what its name says. Every claim on the content checklist has a source or is reworded to what the sources support, the small mismatches the rescores found are fixed, and the card gives credit for what the site offers each reader, not only for its facts.

The row "Content and value" is 8.13 (2026-12-11). It is a fact-check score, not a value score: `content_answered_share` over the 13 ids of `factory/agent/ux_content.toml` (10 of 13; 2 partly, 2 not found), answered on 2026-12-07 without the primary sources (STB, ICC, govinfo, newspapers) being opened.

## Owner decisions (2026-12-11)

1. One project for three things: source the four open claims, rename the row to what it measures, and add a measure for the value the site gives each reader. The small mismatches from the rescore notes join it.
2. Do the best possible with each mismatch. When it is unclear how to settle one, ask the `advisor`. When the question is what wording to use, ask the reviewer for that section (`voice-reviewer` for prose, `archive-researcher` for history).

## How this works

- Research first (UC-L1). Its sources and verdicts are written into `factory/agent/ux_content_answers.csv` only once the page says what the source says.
- A claim the sources do not support is reworded to what they do support, using the fewest words that make it true. It is never deleted just to clear the checklist.
- New mismatches go into `ux_content.toml` as ids before they are fixed, so the rescore checks them again.
- Visible changes are checked on the live page after deploy (R22).

## Lanes

| Lane | What | Agent |
|---|---|---|
| UC-L1 (running) | Sources for `pohc-2000`, `csx-ple-date`, `shenango-dates` and `pov-island`, plus the PC&Y half-purchase years: a verdict, a citation and a suggested minimal wording for each | archive-researcher |
| UC-L2 | Checklist: add ids `sml-pairs` (behind/signals says 177 routes; tables.xml has 69 sources and 168 destinations, ai/control says 168), `pcy-purchase` ('1892-93' beside the 26 May 1892 row on chartiers-valley-railroads), `ap-hosted` (the hosted total on ap/log counts attendees, not hours) and `ple-card` (the /railroads/ P&LE card's 1879-1992 against the library's 1991-92) | site-builder |
| UC-L3 | Site fixes: behind/signals to 168, the ap/log hosted label, the PC&Y and P&LE years, and the UC-L1 rewordings; the answers CSV updated with each citation | site-builder |
| UC-L4 | Rubric: the row is renamed "Facts sourced" (still `content_answered_share`), and a new area "Value to readers" is added, scored by `audience_answered_share`: a fixed list of `[[question]]` entries in `ux_content.toml`, a few for each of the four audiences (first-time visitor, crew member, model railroader, local historian), each naming the page that should answer it, answered yes, partly or no. Thresholds are frozen before the first score; a test pins both measures | process-engineer |
| UC-L5 | Rescore Website UX after deploy (`rescore` workflow, categories `ux`) | coordinator |
