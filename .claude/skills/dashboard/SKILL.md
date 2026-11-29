---
name: dashboard
description: Use when coordinating more than one lane, agent or session, when the owner asks for status or an ETA, when a lane, PR, deploy or report card changes state, before a /clear, when a report card is scored or rescored (project, code, data, website UX, agent experience or a new category), when the owner asks for a report card update, a slippage check or how a score moved, or when a wave dashboard starts or ends and the master dashboard must take it in.
---

# Wave dashboards, report cards and the master page

The owner follows a wave on one page, not in the chat. The coordinator keeps it true: every lane, every session's PRs, deploys, the report card, host load and session and agent counts (owner, 2026-11-26). The owner monitors the project through report cards and asks for updates when things change or at intervals, to catch slippage (owner, 2026-11-28). The master dashboard (`page` in `docs/report-cards/scores.json`) shows every card and every wave dashboard.

Beside this skill: [`ledger.md`](ledger.md) (row fields, ids, version pins), [`samples.md`](samples.md) (the sampler), [`report-cards.md`](report-cards.md) (rescores, the master page), templates [`index.html`](index.html) (wave) and [`report-cards.html`](report-cards.html) (master).

## Who keeps it, and the owner's reasons

- A hand-off of more than one lane gets a dashboard at the start, unasked: "I want this to be a coordinator task so all subagents follow it, and future coordinators give me a dashboard so I don't have to keep nagging" (owner, 2026-11-26). It goes on the master page, marked running, the same turn (Set up step 3).
- The coordinator updates every row itself, the same turn a lane or PR changes, peer sessions' PRs and the report card included: "you're the coordinator it's your job to keep track and keep me posted through the dashboard" (owner, 2026-11-26). A lane or another session may lack access, stop or forget, so the coordinator checks every row, a steward's or background coordinator's too, against GitHub.
- A writer without `ArtifactData` appends `dash_rows.py` op lines (`row 3-L7 status=ci stage=remote`, `event "Merged #1371"`; no `updated` or `at`, which the helper stamps) to `.claude/progress/<topic>.dash.jsonl`, one op per line, and the coordinator runs each line through `dash_rows.py` at the next `SYNC`. Results that change the page (a deploy, a merge, a failed check) go to the coordinator directly, copied to a steward under a background coordinator.
- A dashboard steward applies the writes, so they pass through no coordinator's or main session's context (owner, 2026-11-29: "shouldn't all that data have to go through any context?"). The coordinator saves each `dash_rows.py` run's writes to `<scratchpad>/dash/pending/<HHMM>.json`. A background steward (Sonnet, `general-purpose`, which has `ArtifactData`) waits for new files with a background wait loop, applies each in one batch, moves it to `applied/`, and refreshes the master page every 30 minutes and after a merge. It hands over at about 60 tool calls and messages the main session only on a failure. A subagent cannot merge, but it can write the store.
- A queued or blocked row names what it waits on right now. Recheck every waiting row when a slot frees, a PR merges or a session starts or stops, and launch what the freed slot allows: "items that have been unblocked are still listing as blocked" (owner, 2026-11-27).

## Set up (once per wave)

1. `Artifact` action `quickstart`, intent `other`; when the result says to start from the Dashboard type, publish with its `type_url` and a title.
2. One `ArtifactData` batch (`<wave>` is the wave's number on its `wiki/projects/` page, as in `3-L7`):
   - `dash/meta` with `{title}` (`Wave 3 Dashboard`).
   - Datasets `lanes`, `events` and `samples`, each with `source: {kind: "store", path: "data/<wave>/<name>"}`.
   - `files/index.html`, `{text}` from [`index.html`](index.html) with this wave's header set: subtitle, start time, wave page link, `Coordinator:` line, timeline chip.
   The template's layout is the owner's default (2026-11-27): two-row header, tiles, timeline, one row of two charts and the updates feed at one height, then the full-width lanes table; keep it unless the owner asks otherwise. It shows the last data refresh time and a Refresh button, and opens in dark mode (owner, 2026-11-27); a reader's own Auto or Light choice is kept in their browser.
3. Put the link on the wave's `wiki/projects/` page under `Coordinator:` and give it to the owner once. Add the dashboard to the master page, marked running, from its start: "the running dashboard is not on" the master page (owner, 2026-11-28; `report-cards.md`, Refresh step 1).
4. Start the sampler (`samples.md`).

## Rows and events

One lanes doc per item the owner would ask about:

- **Every lane**, ids `<wave>-L<n>` (`3-L7`). A lane split in two keeps one row and lists both PRs.
- **Every PR another session sends to the queue**, ids `<wave>-P<pr>` (`3-P1271`), named for the session. Add it when the session first tells you its plan, not when it is ready.
- **The report card** (`<wave>-RC`) and anything else with an ETA the owner waits on.

One events doc, with `event "<text>"`, for each merge (with its merge commit), deploy (host, exit code, Build counts or stamp), owner ruling, blocker and the end of the wave. Keep one OUT_DIR per wave.

Rows, events and samples are written only through `tools/agent/dash_rows.py`, which stamps every time from this Mac's clock; never type one or use a time an agent reports. `new-row` needs lane, status, stage, eta and order.

```
python3 tools/agent/dash_rows.py <scratchpad>/dash/out --wave 3 \
  row 3-L7 status=ci pr='[1271,1280]' eta=23:40 'stage=head abc123, remote green' \
  event 'Merged #1271 (merge 0ddc7b8)'
```

It prints the `ArtifactData` `batch` `writes`; `-h` lists the ops.

## When to update

Update on every message that changes a lane or PR (starts, passes or fails its gates, starts or ends a remote run, opens a PR, is ready, merges, deploys, changes its ETA, is blocked). At every `SYNC HH:MM` line from the sampler, write the new samples and sync PR rows, so a merge by another session or `make land` shows without a message: `list` the lanes with `out_dir` right before the sync, then run `sync-prs <out_dir>/data/<wave>/lanes`. Before telling the owner anything, sync again and check other rows against GitHub (`gh pr view N --json state,mergeCommit,headRefOid`). Asked for status or an ETA, reply with the link and one line on the lanes running or blocked.

## Report cards

Rescore a category, refresh the master page, or answer a slippage check by [`report-cards.md`](report-cards.md). Refresh the master page after every rescore and when a wave dashboard starts or ends. Every score shows as a letter with + or - (owner, 2026-11-28).

## Before a /clear and at the end

- Before a /clear, give the steward that takes over the dashboard link, the sampler output path, the Monitor task id and a pointer to this skill; it takes the deploys, the sampler, the report card and the final report from a hand-off file in the scratchpad (models per job: [`handoff-notes.md`](../coordinate/handoff-notes.md)). The project page keeps the link.
- A full-page screenshot of the dashboard: dark mode, scale 1, every column visible, stitched by scroll offset, sent as PNG; offer a .zip when it is over 8000 px tall.
- In a wave chain the owner started, rerun the report card at wave end, then start a fresh background coordinator (opus, medium); it parks owner-only items on a "Waits on owner" row instead of stopping.
- A coordinator delegates ("I think you're doing too much yourself. Please background your tasks", owner, 2026-11-26): background agents do the per-PR work; the coordinator keeps owner decisions, review triage, merges and deploys.
- At the end, write the final events, set each row to merged or done (or move it to a later wave with the reason), stop the sampler (`TaskStop` on its Monitor), set the wave page to `Status: done`, and refresh the master page (`report-cards.md`, Refresh step 1).
