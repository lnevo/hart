# Headquarters

Status: done (2026-12-20)
Goal: Put the approved Headquarters pages in the repo so a normal site deploy ships them, and fill the figures that already have a reader. Done on 2026-12-20: the pages, the Decisions page, T12 and the late fixes are live, and the owner called them good.

Done when: the six addressed pages are in `www/` at the URL-plan paths, the cosmetic queue is in that same batch, live figures that already have JSON stay wired, sample figures stay marked, and `/status/data/` is untouched. New readers and the figures that need a host or an owner decision are listed, not guessed.

## Addresses

From `jobs/desk-url-plan/URL-PLAN.md`. No redirects.

| Page | Path |
|---|---|
| Headquarters | `/admin/` |
| Superintendent | `/admin/super/` |
| Engineering | `/admin/eng/` (`#builds`) |
| Signals | `/admin/signals/` |
| Rules | `/admin/rules/` |
| Transportation | `/admin/ops/` |

The org chart is at `/admin/orgchart.html`; the landing links its sections. Departments with no page stay as lines on `/admin/`. Sign-out stays `/oauth2/sign_out?rd=/admin/`. `/sessions/admin/` stays. Pocket ID stays on its own host, linked from Signals.

## Milestones

1. Pages in the repo, links pointed at the paths above, the look unchanged except the queue below.
2. Figures already published in `/status/data/` wired on Superintendent and Signals first, then the landing.
3. Readers for the figures that can be built from local files, each with tests.
4. Land, then deploy. The deploy needs the owner's go.

## Queue (2026-12-16)

One batch with the calendar. Nothing else about the look changes.

- Engineering: remove the Parallel CI Gantt button (`#open-ci`) from the instrument strip. The gantt stays in the Parallel CI stage.
- Rules: dormant rules are hidden when the page opens. The toggle reads “Dormant: Hidden”.
- Transportation: the VPN invites card is on the right. The invitation register is on the left.
- Transportation: a calendar panel above the crew-call ribbon. Events on one side, a calendar on the other. Sample events, marked sample. Crew Call’s session list is a separate app and is not this calendar.
- Superintendent: the four boxes under the executive summary ribbon are the same height.

## Lanes

| Lane | Owns | Does not touch |
|---|---|---|
| P1 pages | `www/admin/` | `factory/status/`, deploy, `/status/` |
| R1 readers | new files in `factory/status/` and their tests | `www/` |

`/status/data/` stays where it is. `netdata.json` is not copied into a page.

## Decisions page (2026-12-19)

Done. The owner looked signed in at `/admin/decisions/` after site deploy 11 (18:33): "Decisions is fine".

- T1 #2820, T2 #2823, T3 #2825, T4 #2824, T5 #2826, T6 #2835: the first six lanes.
- T7 summary #2829, T8 #2830, T10 #2831.
- T11a data and make targets #2833; T11b page and tray link #2844.
- T13 #2849: tray picks only. `make answer` no longer posts chat picks; the history is tray picks, a 3-day window, no backfill.

Closed 2026-12-20:
- T12: expand popups and the Gantt heading link, #2868, live in the 23:51 deploy.
- H3: the build-times card top row, live; the clean start and average of 5 came in #2884.

## Hand-off (2026-12-20 02:00, Dispatcher)

Done and live (site deploy from main `4a4ca441c`, 01:30; the owner on 01:32: "hq site updates are all good"): T12 expand popups (#2868); Signals light veil (#2879); one light/dark pref for the whole site, the two LCOS sheets following it, `/status/` pages dark only (#2883, owner ruling 22:57 and 23:11); build stats with a clean start at 2026-12-19 21:52 UTC and the average of the latest 5 (#2884); Expand fallback message and the Duty board pop-out sizing itself (#2889); the Super context date column, the shorter API credit row and the hidden empty ribbon chip (#2890); the session-spend recorder (#2882). The Expand frames were empty because the server sent `frame-ancestors 'none'` on `/admin/`; the network manager changed that location to `'self'`.

Held with the owner, not scheduled: the pre-score of the admin pages against the UX scoring. `/option/` and `/agents/` are private mockups with no site links, so they stay out of UX scoring (they are not on the sitemap).

Not done on purpose: PR #2899 (queued timeline rows of done projects) was closed unmerged; the remaining rows are true history. The stale queued lanes were ended with `make lane-end`; end a lane the moment its PR merges.

## Retro

What worked:

- Verifying each review finding before fixing it caught real bugs on the first pass (#2882 baseline cost and lock, #2889 pop-out size).
- Reading the live pages signed in found the cause of the empty frames in minutes (`frame-ancestors 'none'`) after a builder could not see it from outside.

What to fix, each a lane, a PR or none:

- `make ready` stopped on a merge conflict in this page's Lead line and was not noticed for 25 minutes; two takeovers wrote the line differently. Check the log of a background `make ready` when its ETA passes: none.
- Builders in a subagent worktree cannot run `make wt`, `make takeover` or a `PROJECT=` ready, so every lane needed the lead's hands; a one-off `ONEOFF=1` PR is then not linked to its lane: none.
- The ETA notes left stale queued lanes after their PRs merged, which the owner read as "a lot of queued lanes": none.

## Older hand-off (2026-12-18 02:45, HQ lead)

Landed: the seven pages (#2725, golden skipped by owner decision 02:14); the `www/admin/` exemption from `check_colour_literals` and the ux-6 page rules (#2721, Superintendent's ruling, the owner can reverse it). `/remote/admin/` stays where it is: moving it changes login rules on the web server, so it goes to the owner as a host change. The site deploy waits for the owner's go; never run `deploy_hartrailroad.sh` unasked.

Owner rulings (02:19): the admin pages are private and apart from the public site; their look is final. Only two changes are allowed: make their elements reusable (shared tokens and components) and make them lighter.

Nothing of the colour PR or the widget is built yet: no worktree, no screenshots, no job run. Next, in order:
1. Colour and template PR. One shared `www/admin/` stylesheet of named tokens (light and dark); the seven pages use it. Look unchanged: before and after screenshots of all seven pages, both themes, at 1440 and 390, pixel-identical or each difference explained. Near-equal colours for one role stay as two values and are listed in the PR as candidates to merge. Narrow the colour exemption so `check_colour_literals` applies to `www/admin/` again, except the one token file; the ux-6 exemption stays. Easy template wins only where the markup is already identical on every page: the header, the menu and the theme switch. Report the total bytes of the seven pages and the net lines before and after. API on Sonnet, up to $4. Do not run its `make ready` until the golden fix (kind "source" for `www/admin/**`, from the desk's Opus job) has landed; the gate fails on any changed admin output.
2. Signals page, wide network timetable: keep it, and add the devices with branch lines off the network for the satellites and the Pi, parents from the status network feed (no guessing; a link missing from the data stays on the main line and is listed in the PR). Owner preview first (owner-preview skill, phone link); it does not land before the owner has seen it. API on Sonnet, up to $2.
3. Spend-figure check: #2719 is merged and `api_departments.csv` and `api_budgets.csv` are on main. Whether they ship wherever `factory/status` ships (`tools/hosts/live_paths.txt` does not name that folder) stays with the Superintendent's site-deploy checks. Still open: compare the Comptroller and Spend figures on the landing with `~/.cache/hart/api-jobs/ledger.tsv`. The week starts Thursday 19:00 ET (`week_open` in `factory/status/headquarters.py` already does this); the PR review did not check the numbers.

Notes: `make ready` waits for the single heavy slot and times out after about 10 minutes; run it again. A worktree's `external/model-railroad-skills` can be cloned from the main checkout with `git -c protocol.file.allow=always -c submodule.external/model-railroad-skills.url=<main checkout path> submodule update --init external/model-railroad-skills`. The API runner finds this project page only once it is on main.
