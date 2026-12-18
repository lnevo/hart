# Headquarters

Status: active
Lead: hq-next desk, since 2026-12-16 13:25
Goal: Put the approved Headquarters pages in the repo so a normal site deploy ships them, and fill the figures that already have a reader. The pages landed on 2026-12-17 (lead: HQ lead). The site deploy waits for the owner's go.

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

## Queue (owner, 2026-12-16)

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
