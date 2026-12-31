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

- **Everything is live by morning, including pages the owner has not seen** (owner, 03:04). This replaces the rule above that nothing goes live unseen. It gets a UX review first (03:02).
- Plants and Railroads: version B, one row per line (02:47). Home: Home 2 (02:49). The article layout is right for all articles (02:42).
- No picture from Facebook or eBay in any article, banner or text; they stay in the gallery (02:49).
- The full 3D layout opens with the lower level and the scenery (02:58).
- Out of scope, "perfect" (03:05): the two Extra East games, the exam deck and answer keys, `/grades/`, `/option/`, `/agents/`, `/remote/`, `/admin/`, the crew sheets, station maps and spot sheets, the printed cut documents, `/benchwork/` and the Cut Book's bar, the timeline.
- Codex has plenty of usage over the holidays (03:03); it need not be paced.

## In hand

Branch `agent/claude/site-new-look` (worktree `site-new-look`), local commits, no PR yet. It holds plan 5.6M (#3782 arrives with it: land as a merge), the main pages, Home 2, Plants and Railroads B, the nine articles and the 3D fixes. Preview: `http://10.0.0.53:8790/new/`, refreshed by `up.sh`.

| Work | Where, under `~/Documents/Railroad org/jobs/` |
|------|-------|
| Tools: page checker, 3D checker, preview refresh, UX review brief, scripted UX result | `site-push-tools/` |
| Astra: pages under Backshop, The Build, Operations, Rerouted, and the finding and awards pages | `backshop-`, `build-`, `operations-`, `rerouted-`, `hubs-pages-astra/` (`note.md`, `site/`, `today/`) |
| Codex briefs that turn a mockup into real pages (pattern to copy) | `articles-build/brief.txt`, `lineage-build/brief.txt` |

## Next

1. Push 1: run the UX review with `ux-review-brief.md` (it was stopped at a context clear, no result), read `ux-measure.json`, fix the real findings, `make ready`, land, check the live site.
2. Push 2: for each Astra job, check the note and pictures, have Codex Sol build it into `www` (strip what the build writes), check in Chrome, UX review, land.
3. With push 2: the eight Backshop reference pages (`behind/` agents, bridge, jmri-additions, tables-file, wiring; `library/` repository-guide, lcos-sheets, lcos-differences), the Operations Pro walkthrough and Publication Standards, in the layout of Astra's three samples.
4. A page that fails its checks keeps its current version and is named in the morning report, with links to every changed page.

## Known

- Offered to the owner, not answered: a calmer Backshop banner than the wiring diagram, a livelier photo for the build timeline tile.
- Astra's main pages: card by card count against today's pages, dark mode and every tab still to check.
- The Build's live 3D frame is about 640 x 480 on a desk screen, small beside the viewer's controls: make it larger or open it full width.
- The lower level ride's YouTube title still says "Staging level FPV"; only the owner can change it.

- The live site still has 5.6L's sheets for N1 and L2, without the 10 in northwest corner. Cut them only from 5.6M's Sheets A and E.
- 5.6M fixes the engine house double-back in the AnyRail file and draws the helix edge at 32.136 in; the installed plywood is not measured.
