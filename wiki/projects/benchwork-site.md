# Benchwork and the new site look

Status: active (2026-12-31)
Goal: The benchwork pages repeat each other and hide the 3D view; give each thing one home, and carry the look the owner likes to the main pages.

## Done

- `/benchwork/` (3D layout) and `/benchwork/cut-book.html` replace `/cuts`, with no redirect; the cut documents and helix drawings are at 5.6L (#3777).
- The repo builds from plan 5.6L, the 329-part file; its track is the same as 5.6K (#3776). `HART-56L-Track-noLegacy-Helix.any` holds the helix construction and other helix grades, and is not the source.

## Decisions (owner, 2026-12-31)

- The Build is Astra's second design: wide banner, picture tabs with a status, one 3D picture, three photo tiles. The first mockup was "a mess": 3D repeated, tabs stretched into sections, a chapter timeline, the banner mid-page.
- The timeline is a page of its own, month by month as before, every month shown. The lower level cab ride video gets a tile in January 2026, not called the first run.
- Backshop's Build section has seven cards: The Build, The build timeline, Track plan, The helix, Benchwork 3D, How the dispatcher panels grew, Bringing the railroad together. The Cut Book is not on Backshop.
- The track scale video moves from Backshop to Operations.
- The Cut Book replaces the plywood, foam and marking sheet cards. The 3D page and Cut Book stay out of search engines (the owner said whatever is more efficient).
- Both `/benchwork/` pages keep the green bar and gain a home link, Back to The Build and the site's light or dark setting. The full 3D layout opens with the lower level on.
- The banner and tabs also go on Backshop, Operations, Prototype, Rerouted and About. The home page doors may change; the owner sees all of them first.
- The flat scenery drawing goes on the track plan page, not The Build.
- Everything goes live in one push: 5.6M, the 3D scenery, the finished pages, and the main pages if the owner likes the mockups (owner, 01:48).
- Nothing of the new look goes live before the owner has seen it.
- Approved as shown (02:06): The Build, the timeline (no banner needed), and Astra's Prototype, Operations, Backshop and About.
- Home: the hero stays exactly as it is; the doors may get a subtle polish only (owner, 02:37), mocked up in the `home-polish-astra` job. Rerouted becomes Astra's version B (owner, 02:29): `rerouted-b.html` in the Rerouted job; the article keeps its order, the track chart sits in the introduction, the `/agents/` train is in the banner.
- Prototype opens with Photos, then Plants, then Railroads.
- The 118 wording fixes in the nine Prototype articles are approved (02:25). Apply `accepted.json` from the wording job to `www/library/` and the matching `www/docs/*.md`, and update the changed phrases in `factory/data/site_facts.csv`.
- If the first three articles go well, all articles get the same layout and a polish: simpler phrasing is fine, no content lost, not a rewrite (owner, 02:36).
- Work goes to Astra, Codex, Grok and the API credit first, to pace the Claude plan (owner, 02:36).
- Plan 5.6M waits for the push: #3782 stays a draft and arrives with the branch, so land it as a merge. The Cut Book keeps sheets A to D marked as cut; N1 is already cut (owner, 02:40).
- The article review is mainly about layout: Astra makes the articles fresher and easier to navigate, starting with the P&OV, Voices and Neville Island articles.
- Plants and Railroads: the Find button is not useful; the owner wants a better view of the whole tree that changes with the slider and the line filter. Three options given at 02:24, a compact tree that opens as you slide recommended; Astra builds it and its own alternative (02:27).
- Every next-level page gets a review, one group at a time. First group: the Prototype articles (wording only, shown before and after), then Plants and Railroads (Astra's look; every fact, link, picture and chart control stays).

## In hand

| Work | Where |
|------|-------|
| Build, timeline, Backshop, Operations, helix, 3D page and Cut Book | worktree `agent-a102a2e5b92e72bc7`, finished at commit 0184dfe75, local only, no PR; last good build in the scratchpad `w3/site`. Shown to the owner 02:05 |
| Mockups of the five main pages and the home page: finished 01:56, shown to the owner at `/look/home.html` on the preview server (port 8790, scratchpad `preview1`) | `~/Documents/Railroad org/jobs/main-pages-astra/` (brief, `note.md`, pages) |
| Plants and Railroads mockups by Astra | `~/Documents/Railroad org/jobs/plants-railroads-astra/` (`brief.txt`, `site/`, `note.md`) |
| Compact tree and Astra's alternative | `~/Documents/Railroad org/jobs/plants-railroads-2-astra/` (`site-a`, `site-b`) |
| 5.6M: schematic PR, then the benchwork pages on a local branch from 0184dfe75 | session "Lighter factory: rules, controls and tests lead" |
| The one branch for the push: `agent/claude/site-new-look`, holding 0184dfe75, the approved main pages (Codex builds them) and the article wording; `agent/claude/benchwork-56m` merges into it | worktree `site-new-look` |
| Article layout by Astra | `~/Documents/Railroad org/jobs/articles-layout-astra/` |
| Two Rerouted mockups by Astra, the lead's idea and its own | `~/Documents/Railroad org/jobs/rerouted-2-astra/` |
| Wording review of the nine Prototype articles by Sol | `~/Documents/Railroad org/jobs/prototype-articles-sol/part1` to `part3` (`edits.json`, `note.md`) |
| Astra's approved Build page | `~/Documents/Railroad org/jobs/build-page-2-astra/index.html` |
| What Astra still owes, as 5.6M | `~/Documents/Codex/2026-12-30/woul/STILL-NEEDED.md`; the owner gives it to Astra |

## Next

0. Keep the preview up for the owner: serve `/private/tmp/claude-501/s/285343677092/scratchpad/preview1` on the Mac's LAN address, port 8790 (`/build/`, `/build/timeline.html`, `/look/home.html`). It holds no private pages.

1. Show the owner the article wording and the Plants and Railroads mockups.
2. Build the approved main pages (Prototype, Operations, Backshop, About) as real pages, counting each page's cards against today's; then the next group of next-level pages.
3. 5.6M is out (`woul/outputs/HART-56M-*.zip`, 01:38): items 1 to 7 of the list, its website package already uses our green bar; same 329 track ends as 5.6L. Scenery (items 8 and 9) is not in it; the owner asks Astra for it. Bring in the plan, the cut documents, the 3D page (keep the site's own changes to it) and the relabelled scenery drawing.

## Known

- Offered to the owner, not answered: a calmer Backshop banner than the wiring diagram, a livelier photo for the build timeline tile.
- Astra's main pages: card by card count against today's pages, dark mode and every tab still to check.
- The Build's live 3D frame is about 640 x 480 on a desk screen, small beside the viewer's controls: make it larger or open it full width.
- The lower level ride's YouTube title still says "Staging level FPV"; only the owner can change it.

- The live site still has 5.6L's sheets for N1 and L2, without the 10 in northwest corner. Cut them only from 5.6M's Sheets A and E.
- 5.6M fixes the engine house double-back in the AnyRail file and draws the helix edge at 32.136 in; the installed plywood is not measured.
