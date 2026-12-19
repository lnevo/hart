# Admin pages polish

Status: active (2026-12-18)
Goal: Polishes the admin pages under `www/admin/` after the admin pages bundle (#2763). Each owner item becomes a lane here, and lane L1, the Gantt and duty board follow-up, is running.

Owner: the owner. There is no separate lead: the Dispatcher desk runs the lanes and the Superintendent brings the owner's items. Further owner requests about the admin pages become lanes here.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| L1 | Gantt "Lanes by project" the same height as the network timetable beside it. Duty board department colours: colour-blind safe, light and dark, from the department theme colours. A duty board pop-out button that opens the whole board as a big departures board (reuse `www/admin/board-window.js` if it already does this). Screenshots in `~/Documents/hart-screenshots/gm-board-followup/`. High lane review, land, site deploy. Owner order 2026-12-18 22:37 | claude | | | Running |
| L2 | Signals page `www/admin/signals/`: move the Wi-Fi channels view into a frame under the Mesh tab, below the mesh. Show channels as one long row ordered 2.4 GHz, low 5 GHz, high 5 GHz (5 GHz takes two rows today); on a narrow screen the row scrolls sideways and never wraps. Layout only; data and look unchanged. Also combine the Tests panel (`#tests`) and the Open decisions panel (`#open`) into one panel "Open Tickets" with one heading and two entries: the test keeps its progress track, review date and rollback details, the decision keeps its status; fix links to `#tests` and `#open`. Screenshots in `~/Documents/hart-screenshots/gm-pages-l2/`. High review, land, site deploy. Owner order 2026-12-18 22:42 | claude | L1 | | Queued |

## Handoff (2026-12-18)

Set up by the Dispatcher desk. L1 is running; L2 is queued. Close the page when the owner has no more admin page items.
