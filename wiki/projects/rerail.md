# Rerail: status portal cleanup (2026-12-25)

Status: active (2026-12-25)
Lead: Superintendent, since 2026-12-25 21:03
Goal: The status portal (`/admin`) should keep itself current from what git and GitHub already know. This project only removes and merges. It adds no tool, no check and no new page.

Owner: asked for a cleanup plan on 2026-12-25 at 21:03, through the Superintendent.

## Before a lane acts

Only some claims from the findings were checked against the code. A lane verifies each claim it acts on before it changes anything. The sizes, the byte-identical `shade` function, the unread `test-timings.json`, `hartLoad` and the 20 `os.replace` calls were checked; the rest were not.

## Lanes

Smallest first. Each lane ships on its own PR.

| Lane | What | Files | Owner |
|------|------|-------|-------|
| R1 | Remove the unread outputs and the stale instruction lines. Unread: the `.claude/progress` watch in `portal_skip.py`, the `Claimed:` read (0 of 39 pages use it), `jobs.tsv`, the `eta_nudge.py` clock line, `test-timings.json` and its writer. Stale: `ETA=` for `make ready` and `make land` (R56 was withdrawn 2026-12-23), then the other portal-only lines, about 54 at most. The `test-timings.json` writer waits on the open point below. | `factory/agent/portal_skip.py`, `factory/status/work_projects.py:191`, `.claude/hooks/eta_nudge.py`, `.claude/skills/dashboard/SKILL.md:16`, `.claude/workflows/lane.js:141`, `www/scripts/build_times_feed.py:33,937-942`, `factory/agent/housekeeping.py:77`, `factory/ship_merge.py:39` | process-engineer; site-builder for the `www/` writer |
| R2 | When the portal drops a row, show that on the page: a table with no What or Work column, the second row of a duplicate lane id, a project page whose status is not `active`, and a news line that does not start with `Brief:` or `Decision:` or that `clean()` removes. | `factory/status/lane_table.py:49,58`, `factory/status/work_projects.py:39`, `factory/status/news.py:26,77` | process-engineer |
| R3 | Move the copied page code into the shared files that exist and keep one set of pages. The seven admin pages copy the theme and chrome functions into each page (`shade` in all seven); index, signals and super copy the `hart*` fetch helpers, which `factory/status/site/shared/portal.js` already does; `factory/status/site/` and `www/admin/` show the same `/status/data/*.json` feeds. Shared files: `admin-theme.js`, `admin-tokens.css`, `admin-shell.css`. | `www/admin/*.html`, `www/admin/admin-theme.js`, `www/admin/admin-shell.css`, `factory/status/site/shared/portal.js` | site-builder |
| R4 | Cut agent chores to three facts: an ETA, a blocker, a question for the owner. Today's chores: `make note`, `make lane-end`, `make tab`, `make takeover`, `make launch-log`, the PR `Lane:` line, the `Brief:` and `Decision:` lines, the Retro section of `make close-project`. Free sources replace the rest. | `.claude/skills/dashboard/`, `.claude/skills/coordinate/handoff-notes.md`, `.claude/skills/session-lifecycle/`, `wiki/AGENTS_GIT.md`, `AGENTS.md`, `factory/mk/work.mk` | process-engineer for `factory/` and the skills; docs-keeper for the wiki and `AGENTS.md` text |
| R5 | Lane state from the branch, the PR and the merge. The project tables and the `Lane:` line are no longer parsed, and the repair sweep has nothing to repair. | `factory/status/work_projects.py:100-130,187,262-264`, `factory/agent/reconcile.py`, `factory/agent/work_state.py:39-43,165-166`, `factory/ship.py:57,574-575` | process-engineer |

## Open point

An open, held PR takes the build-times feed files out of git ([the held PR](https://github.com/lnevo/hart/pull/3238)). It overlaps R1: the unread `www/admin/data/test-timings.json` writer in `www/scripts/build_times_feed.py` and the feed refresh in `factory/agent/housekeeping.py` and `factory/ship_merge.py`. That part of R1 waits on the owner's decision on that PR.

## Known conflict

A PR is tied to a lane only when its body opens with `Lane: <id> of <slug>`. `AGENTS.md` says to open with `Brief:`, and `make ready` adds `Lane: U-N of unowned` when the body does not open with `Lane`. R5 removes this. Until then no lane adds a chore around it.
