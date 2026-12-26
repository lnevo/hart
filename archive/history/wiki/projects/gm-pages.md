# Admin pages polish

Status: done (2026-12-19)
Goal: Polishes the admin pages under `www/admin/` after the admin pages bundle (#2763). Each owner item becomes a lane here. Lanes L1 to L7 are merged, L8 was cancelled, and L9, the GM page ticket cell, is running.

Owner: the owner. There is no separate lead: the Dispatcher desk runs the lanes and the Superintendent brings the owner's items. Further owner requests about the admin pages become lanes here.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| L1 | GM page: Gantt height, duty board colours, duty board pop-out ([detail](#l1)). Owner order 2026-12-18 22:37 | claude | | #2771 | Merged |
| L2 | Signals page: Wi-Fi channels under the Mesh tab, one Open Tickets panel ([detail](#l2)). Owner order 22:42 | claude | L1 | #2772 | Merged |
| L3 | Tools page: a Quick links table on top ([detail](#l3)). Owner order 22:48; shared one job and PR with L2 | claude | | #2772 | Merged |
| L4 | Stringline | claude | | #2781 | Merged |
| L5 | Timing feed: one measured build-times feed | claude | | #2789 | Merged |
| L6 | Themes | claude | | #2781 | Merged |
| L7 | Report cards on the Superintendent page | claude | | #2781, #2788 | Merged |
| L8 | Cancelled, never launched | | | | Cancelled |
| L9 | GM page: ticket cell on one line, send beside the input (owner ticket T1218-fa0689) | site-builder | | #2798 | Merged |
| L10 to L15 | Admin page polish: L10 #2800, L11 #2802, L12 #2804, L13 #2805, L14 #2815 (ticket box pinned to the bottom of the tray), L15 #2816 (shared lane filters, #upnext list) | site-builder | | see lane | Merged |

L4, L6 and L7 also carried the send box (#2781, #2788).

## L1

- Gantt "Lanes by project" the same height as the network timetable beside it.
- Duty board department colours: colour-blind safe, light and dark, from the department theme colours.
- Duty board pop-out button that opens the whole board as a big departures board; reuse `www/admin/board-window.js` if it already does this.
- Screenshots in `~/Documents/hart-screenshots/gm-board-followup/`. High lane review, land, site deploy.

## L2

`www/admin/signals/`:

- Move the Wi-Fi channels view into a frame under the Mesh tab, below the mesh, in the same tab.
- Show channels as one long row ordered 2.4 GHz, low 5 GHz, high 5 GHz (5 GHz takes two rows today). On a narrow screen the row scrolls sideways and never wraps. Layout only; data and look unchanged.
- Combine the Tests panel (`#tests`) and the Open decisions panel (`#open`) into one panel "Open Tickets" with a new main heading and a small heading each for "Tests" then "Open decisions". Data and markup inside each stay as they are; only the outer wrapper and the main heading change. Fix links to `#tests` and `#open`.
- Screenshots in `~/Documents/hart-screenshots/gm-pages-l2/`. High review, land, site deploy.

## L3

- First check whether the owner means `www/admin/signals/` `#tools` ("Tools and monitors") or `/status/net`'s `#tools`, and do it there.
- New top table "Quick links": the JMRI web server page, the links used on the JMRI web page (panels, operations and so on, taken from the JMRI web server's own menu), the Orbi admin login, the MT3000 admin login and the Pocket ID admin (`auth.hartrailroad.com`).
- Links only: no usernames, passwords or keys (R26). LAN addresses come from what is already tracked, never from `private/`.
- The existing scripts list stays as reference in its own frame below the table.
- Screenshots in `~/Documents/hart-screenshots/gm-pages-l2/`. High review, land, site deploy.

## Handoff (2026-12-18)

Set up by the Dispatcher desk. L1 is running; L2 and L3 are queued. Close the page when the owner has no more admin page items.
