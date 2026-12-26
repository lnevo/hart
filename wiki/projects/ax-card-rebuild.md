# AX card rebuild (2026-12-21)

Status: decided (2026-12-21); floor and lift for the new series open. No lane started. The build waits until after the audit fixes (owner code freeze) unless the owner says otherwise.

Goal: The Agent experience (AX) card measures what a session lives through: context, waits, blocks, hand-offs and tool choice. Overall holds no agent measure; it is the other cards plus the factory areas no card covers.

## Why

The owner asked on 2026-12-21: the AX card no longer measures the agent experience, and the Overall cards keep AX topics. On that day AX scored A+ 9.668 (`wiki/report-cards.md`) with 4 compactions, a 1 h 41 m heavy-slot deadlock and an idle desk. None of its 11 measures looks at context, self-sufficiency or feature use. The owner wants a lean AX that keeps context managed, agents self-sufficient and Claude features used well. Source: the advisor's report (Fable), 2026-12-21. Every value below is scripted (R65); the advisor's view stays in this plan, never in a score.

## Rule for placing a measure

A measure sits by what its denominator counts, and in one place only.

1. AX: agent attempts or agent time (sessions, launches, lanes, `make ready` or `make land` attempts, guard blocks, clears, waits).
2. Code, Data and Website UX hold measures of an artifact at a commit (unchanged).
3. Factory: main's history or the machinery (CI runs on main, merges, alerts, check steps, deploys, dollars).
4. Overall: no measure of its own; the mean of the other cards' unlifted values.
5. A measure with no table is only recorded.

## Current measures that move

All in `factory/agent/report_cards_v2.toml`.

| Measure | From | To |
|---|---|---|
| `general_purpose_share` | Project overall | AX |
| `stops_per_100_launches` | Project overall | AX |
| `main_red_open` | AX | Factory |
| `main_red_recurrences` | AX | Factory |
| `ci_median_green_minutes` (second copy) | AX | Dropped; the Factory copy stays |

`worktree_leftovers` and `progress_leftovers` stay but count live sessions; they should skip worktrees locked by a live session. `allowed_on_retry_share` stays but is blind (0.0 on 37 blocks). Both cards carry a lift (project 0.466, AX 0.2), so each shows higher than it measures.

## New AX measures

"Exists" means logged today but without a reader or a table. "Missing" means nothing logs it yet.

Lane W5a of [`rerail.md`](rerail.md) removed `ctx_measure.py`, and the usage record and week spend of `session_watch.py`. The rows below that name them have no reader now; the transcripts still hold the data.

| Area | Measure | Data source | Status |
|---|---|---|---|
| Context | Compactions in the window (target 0) | `compact_boundary` rows, `ctx_measure.py` | Exists. 2, 7, 3, 4 on 12-18 to 12-21 |
| Context | Share of clears at 70% or more | `session-events.log`, `session_line.py` | Exists. 14 of 75 clears |
| Context | Share of turns above 200k context | `ctx_measure.py` | Exists. Main sessions only |
| Context | Context percent at hand-off | note and coordinator events | Partly. No hook checks a brief carries it |
| Context | Clears refused, with the reason | `clear_session.py` prints to stderr only | Missing: log one row per refusal |
| Context | Start-up load in words | `measures.py` | Exists, retired as a word count (decision 4) |
| Self-sufficient | `lane_first_time_share` | lane events | Exists |
| Self-sufficient | `make ready` first-time share and attempts per PR | ready events | Exists, no reader. 111 passed, 26 failed today |
| Self-sufficient | `stops_per_100_launches` (moved) | stop events | Exists. 9 in the window |
| Self-sufficient | Stuck waits: slot wait seconds and holder | `capacity.py` prints only | Missing: one event per slot take |
| Self-sufficient | Idle with work waiting | `pr_unlanded.py`, `project_idle.py`, session-watch | Partly. Computed live, no event |
| Self-sufficient | Owner reminders | none | Missing. Scripted stand-in: minutes idle with work waiting (decision 4) |
| Self-sufficient | Peer asked after a permission denial | transcripts | Missing. The denial marker is not identified |
| Self-sufficient | Leftovers, stale rows, passed ETAs, unprompted questions | existing | Exist |
| Claude features | `general_purpose_share` (moved) | launch events | Exists. 2.2% chosen; 23.7% with skill forks |
| Claude features | Named agents without `maxTurns` | `measures.py` | Exists, unscored |
| Claude features | Skills never invoked in 30 days, over 1,000 words | sizes in `measures.py` | Sizes exist; invocation count missing |
| Claude features | Hooks: blocks per 100 launches, hook errors | `blocks.jsonl` | Blocks exist; hook errors missing (`context_gauge.py` prints to stderr) |
| Claude features | Clears done by the session itself | `~/.cache/hart/clear/<pid>.json` | Data exists; no self-clear tool yet (decision 3) |
| Claude features | Heavy jobs off the Mac, API job success | `launch-log.tsv`, `api-jobs/` | Exists, unscored. Cloud sessions have no local log |
| Work done once | CI runs per PR branch | `gh run list` | Data exists; no script (1.97 at baseline, by hand) |
| Work done once | Minutes from `make ready` start to merge, per lane | ready, land, merge events | Exists, no reader. Replaces the duplicate CI median |
| Guards and rules | Guard blocks per 100 launches, by rule | `friction.py` | Exists, unscored |
| Guards and rules | Rule sentences ("never", "always", "must") with no R or D id | skills and `AGENTS.md` | Missing: new check, unscored while noisy |
| Guards and rules | `rulings_judgment_share` | `measures.py` | Exists, unscored. 0.27 to 0.34 |
| Guards and rules | Session-start time | `orient_cpu_seconds` | Exists, unscored. 2.8 s to 7.2 s |

Also considered: cold-cache rewrites after idle, and the review signal (`findings_confirmed_share`, 0.58, unscored).

## Overall as a composite

Overall holds no measure. It is the mean of the other cards' unlifted values plus the Factory areas no card covers. Workflow takes `main_red_open` and `main_red_recurrences`; Privacy and security, Reusable seams and Lean factory stay. The Subagents area goes to AX.

Factory topics no card covers:

- Cost and budget: week spend against budget (`session_watch.py`), `launch-log.tsv`. Exists, unscored.
- Deploys and hosts: deploy events with host and exit code. Exists, unscored.
- Build and test time: `build-times.json`, ready-event seconds. Partly.
- Rules and docs health: rulings, `rulings_judgment_share`, `broken_md_links`, `stale_project_pages`. Exist, unscored.
- Capacity: load samples exist; slot waits are missing.
- Factory size: `factory_f0_scope_over_bar`, 1.06 to 1.28. Unscored by the owner (D1214-e747), kept so.
- Saved-before-deploy and pull freshness (R1): no data found.

Code impact: `score()` computes each card from flat measures in one pass. A composite needs the four card values fed in as measures after that pass. An incomplete card makes Overall incomplete; Data is incomplete while the layout is being operated.

## Constraints

- R65: every point is scripted. This plan's opinions never enter a value.
- R64 (reworded 2026-12-22, D1221-e3ce): the cards show the state as measured, with no lift, floor or rescale; a change of metric is labelled on the card's history and earlier points stay as recorded. So the new AX value shows as measured, well under A+, and the label says why it moved.
- R59: a floor is the letter held at the clean baseline tag. A rebuilt card has no value at that tag, so its floor needs an owner ruling.
- Owner code freeze: the build waits until after the audit fixes unless the owner says otherwise. This plan is docs only and changes no code and no score.

## Order of work

1. Owner decisions (done 2026-12-21).
2. Move the misplaced measures and drop the duplicate (no new data).
3. Add readers for data that exists: compactions, late clears, big turns, ready first-time share, blocks per launch, self-clears, orient time.
4. Add the missing logs: slot waits, clear refusals, idle with work waiting, hook errors, skill invocations.
5. Shadow the new AX card for 7 days, unscored, beside the old one.
6. Build the Overall composite and the new Factory areas (cost, deploys).
7. Set floors and publish. Noisy measures (rule sentences with no id, the permission-denial scan) stay unscored until stable.

## Owner decisions

Decided by the owner on 2026-12-21 (18:42). Each took the recommended option.

1. Baseline for the new AX card (R64): shadow the new card for 7 days first. Owner: "we can shadow it so we have time to lift it up first". The weak measures are fixed during the shadow week, before the new card replaces the old one. The new series starts after that. Its floor and lift are open and are set then.
2. Shape of Overall: a Factory card of its own. Overall is the plain mean of five cards and has no measures.
3. Self-clear: allowed at a milestone (lane U-self-clear). Score the share of clears done without a peer. The "never clears itself" prose is removed later in the build.
4. Scripted stand-ins: minutes idle with work waiting stand in for owner reminders, and one start-up words figure is scored under Context.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| A1 | Move four measures, drop the duplicate, fix leftover counts for live locks | tool-fixer | Audit fixes | | Not started |
| A2 | Readers for data that exists | tool-fixer | A1 | | Not started |
| A3 | Missing logs: slot waits, clear refusals, idle with work waiting, hook errors, skill invocations | tool-fixer | A1 | | Not started |
| A4 | Shadow the new AX card for 7 days | process-engineer | A2, A3 | | Not started |
| A5 | Overall composite and Factory areas | tool-fixer | A4 | | Not started |
| A6 | Floors and publish | process-engineer | A4, A5, owner ruling on floor and lift (R59, R64) | | Not started |

## Not checked

The advisor did not check the guard block rows by rule beyond today's tally, the cloud session logs, or whether `check:rulings` already catches rule sentences with no id.
