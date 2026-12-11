# UX content (2026-12-11)

Status: active (2026-12-11)
Coordinator: Report card content and value scores, since 2026-12-11 01:19

Goal: The website UX card's content row measures what its name says. Every claim on the content checklist has a source or is reworded to what the sources support, the small mismatches the rescores found are fixed, and the card gives credit for what the site offers each reader, not only for its facts.

The row "Content and value" is 8.13 (2026-12-11). It is a fact-check score, not a value score: `content_answered_share` over the 13 ids of `factory/agent/ux_content.toml` (10 of 13; 2 partly, 2 not found), answered on 2026-12-07 without the primary sources (STB, ICC, govinfo, newspapers) being opened.

## Owner decisions (2026-12-11)

1. One project for three things: source the four open claims, rename the row to what it measures, and add a measure for the value the site gives each reader. The small mismatches from the rescore notes join it.
2. Do the best possible with each mismatch. When it is unclear how to settle one, ask the `advisor`. When the question is what wording to use, ask the reviewer for that section (`voice-reviewer` for prose, `archive-researcher` for history).
3. The era stays December 2000 to 2016, dated from Ohio Central's purchase of PIR. The POHC name dates from 9 February 2001 (Railroad Retirement Board B.C.D. 01-47), and the library pages say so.
4. "(PIR, 1996–2000)" on the Neville page stays. It gives the RailTex and RailAmerica years.
5. The P&OV's 2.04 miles is its main-line trackage, and a source for it should be found, not just attributed to the blog.

## Scoring rule (advisor, 2026-12-11)

Judge each claim on the page as it reads today. The answer is that of the claim's weakest part (each date, number or superlative). A part is confirmed only once a source of the named kind has been read in full; a search snippet or an unopened citation makes it partly. "Fixed" is for conflicts only. A claim that was reworded is judged again under the same id, with its `claim` text updated to match. UC-L4 writes this rule into the header of `ux_content.toml`.

## How this works

- Research first (UC-L1). Its sources and verdicts are written into `factory/agent/ux_content_answers.csv` only once the page says what the source says.
- A claim the sources do not support is reworded to what they do support, using the fewest words that make it true. It is never deleted just to clear the checklist.
- New mismatches go into `ux_content.toml` as ids before they are fixed, so the rescore checks them again.
- Visible changes are checked on the live page after deploy (R22).

## Lanes

| Lane | What | Agent |
|---|---|---|
| UC-L1 (done) | Sources for `pohc-2000`, `csx-ple-date`, `shenango-dates` and `pov-island`, plus the PC&Y half-purchase years: a verdict, a citation and a suggested minimal wording for each. Shenango 1962 and January 2016 confirmed (EPA, AP); CSX 1991 and September 1992 match ICC FD 32055 as the RRB summarises it; POHC's sale is December 2000 and the name dates from 9 February 2001; the 2.04 miles rests on the blog | archive-researcher |
| UC-L1b (done) | A source read in full for the P&OV's 2.04 miles of main track (ICC Valuation Docket 1041, 1927, or a 1920s manual). Read in full on Google Books: ICC Reports vol. 130, p. 657, as of 30 June 1919, "2.039 miles of main track and 4.033 miles of yard tracks and sidings"; the site's source line now says pp. 657–661 with the scan. The island claim rests only on a JSTOR article the blog links, not opened | archive-researcher |
| UC-L2 (done in #2168, with UC-L4) | Checklist: add ids `sml-pairs` (behind/signals says 177 routes; tables.xml has 69 sources and 168 destinations, ai/control says 168), `pcy-purchase` ('1892-93' beside the 26 May 1892 row on chartiers-valley-railroads), `ple-card` (the /railroads/ P&LE card's 1879-1992 against the library's 1991-92) | process-engineer |
| UC-L3 (done, #2159, deployed at b7f789479 and checked live) | Site fixes: behind/signals to 168, the PC&Y label, the POHC rename date, the CSX and Shenango sources (the ap/log hosted total already reads as attendees on all three ap pages, so it needs no fix) | site-builder |
| UC-L4 (done, #2168) | Rubric: the row is renamed "Facts sourced" (still `content_answered_share`), and a new area "Value to readers" is added, scored by `audience_answered_share`: a fixed list of `[[question]]` entries in `ux_content.toml`, a few for each of the four audiences (first-time visitor, crew member, model railroader, local historian), each naming the page that should answer it, answered yes, partly or no. Thresholds are frozen before the first score; a test pins both measures | process-engineer |
| UC-L5 (queued with Dispatch) | Rescore Website UX after deploy (`rescore` workflow, categories `ux`) | coordinator |

## Answers (2026-12-11, after #2159)

`ux_content_answers.csv`: shenango-dates confirmed (EPA RCRA page, AP 6 January 2016, Post-Gazette 17 December 2015); pov-island partly (2.04 miles confirmed from ICC vol. 130 p. 657; "one of only two island railroads" rests on the blog); pohc-2000 partly (the February 2001 rename read in RRB B.C.D. 01-47; the December 2000 sale still needs the RailAmerica 2000 annual report); csx-ple-date partly (ICC FD 32055 known only as the RRB recites it). Share 11.5 of 13 (88.5%), up from 10 of 13.

## Handoff

#2168 (2026-12-11) split the UX card's content area into Facts sourced (`content_answered_share`) and Value to readers (`audience_answered_share`), ten areas in all. Both shares are taken over the ids in `ux_content.toml`; an id with no row in `ux_content_answers.csv` leaves its share not measured. The rescore must answer exactly the 16 `[[question]]` ids. The four new ids (sml-pairs, pcy-purchase, ple-card, ap-hosted) were answered on the live site: two confirmed, two fixed. Its review had five findings: two important ones were verified (one confirmed, one plausible), and those plus two of the nits were fixed on the same PR; the fifth, reworded claims keeping their 2026-12-07 answers, was left for the rescore to answer again.

## Next

1. UC-L5: when Dispatch gives the go, run the `rescore` workflow with categories `ux`. It answers the 16 reader questions for the first time and checks again the claims reworded in #2168 (pohc-2000, era, pohc-1996). Then one PR with `scores.json` and `wiki/report-cards.md`.
2. Close the project with `make close-project PROJECT=ux-content`, with a Retro.
3. Optional, no lane: read the RailAmerica 2000 annual report (December 2000 sale), the ICC FD 32055 decision text (CSX 1991 and 1992), and JSTOR stable/43520170 (the island-railroad claim). Each would move a partly to confirmed.
