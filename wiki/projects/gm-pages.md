# GM admin pages polish

Status: active (2026-12-18)
Goal: Polishes the GM admin pages under `www/admin/` after the admin pages bundle (#2763). Each owner item becomes a lane here, and lane L1, the Gantt and duty board follow-up, is running.

Owner: the owner. There is no separate lead: the Dispatcher desk runs the lanes and the Superintendent brings the owner's items. Further owner requests about the GM pages become lanes here.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| L1 | Gantt "Lanes by project" the same height as the network timetable beside it. Duty board department colours: colour-blind safe, light and dark, from the department theme colours. A duty board pop-out button that opens the whole board as a big departures board (reuse `www/admin/board-window.js` if it already does this). Screenshots in `~/Documents/hart-screenshots/gm-board-followup/`. High lane review, land, site deploy. Owner order 2026-12-18 22:37 | claude | | | Running |
| L2 | One more owner item, expected shortly and not yet known | | | | Not started |

## Handoff (2026-12-18)

Set up by the Dispatcher desk. L1 is running; L2 is added when the owner's item arrives. Close the page when the owner has no more GM page items.
