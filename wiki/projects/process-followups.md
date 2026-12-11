# Process follow-ups (2026-12-11)

Status: active
Lead: Report card content and value scores, since 2026-12-11 08:45

Goal: Four gaps found on the night of 2026-12-10 to 11 are closed, each with a test: heavy checks go to Windows when the Mac is loaded, remote UX results reach the shared cache, `make takeover` is safe to run twice, and a lane with no PR can be ended.

## Why

- Mac load reached 91 on 8 cores while the Windows box sat at 0 of 2 slots: `make ready`'s check runs stayed on the Mac.
- A `make ux-measure` run on Windows never reached the cache the rescore reads, so the rescore scored the 9 December run.
- Running `make takeover` twice opened #2182 and #2183 for one Lead line, and the tool closed the wrong one.
- T0a of repo-trim measured only and had no PR, and no command ended it, so `make orient` kept showing its ETA as stale.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| F1 | Windows by default: `make ready` runs its checks on Windows when the Mac's load is over the limit and a remote slot is free, and on the Mac when Windows cannot be reached ([detail](#f1)) | process-engineer, high review | RP-L1 (Makefile), PMR-L7 | | Waiting |
| F2 | Remote results reach the shared cache: a `ux-measure` run on Windows writes where the rescore reads; the `rescore` workflow runs `make ux-measure` and records with `report_cards_v2.py record`, never `make remote` and a typed value ([detail](#f2)) | process-engineer | | #2213 | Done 2026-12-11 |
| F3 | `make takeover` twice gives one PR: a second run finds the open takeover PR and updates or leaves it ([detail](#f3)) | process-engineer | | #2199 | Done 2026-12-11 (4 findings, 2 plausible fixed) |
| F4 | End a lane that has no PR: `make lane-end PROJECT= LANE=` closes its ETA in orient and on the portal ([detail](#f4)) | process-engineer | | #2206 | Done 2026-12-11 |
| F5 | Briefs carry the reproduction of a lead-only failure (`brief-reference.md`) | lead | | #2198 | Done 2026-12-11 |
| F6 | Lane lines on page and takeover PRs, and a portal that files them ([detail](#f6)) | process-engineer | | #2216 | Done 2026-12-11; 14 merged page PRs back-filled with P0 lines |
| F12 | `make ready` files every new PR under its project: first body line from the worktree's `make wt PROJECT=` event, a touched project page, or the branch's slug or initials; else Unowned ([detail](#f6)) | process-engineer, high review | F6 | #2231 | Running 2026-12-11 |
| F7a | Design the daily Unowned (advisor) | advisor (Fable) | | | Done 2026-12-11 ([pick](#f7b)) |
| F7b | Build the daily Unowned ([detail](#f7b)) | process-engineer, not the designer | F6 | | Running 2026-12-11 |
| F9 | Dispatch desk: standing go, what leads send, a state file | lead | | #2208 | Done 2026-12-11 |
| F10 | Host-load chart in % of cores for Mac and Windows, raw load in the tooltip (owner, via Dispatch) | tool-fixer | | #2215 | Done 2026-12-11; cause of the two scales not found |
| F8 | `make claim` for any tracked file, with claims that cannot go stale ([detail](#f8)) | process-engineer, low priority, last | | | |

## Lane detail

### F1

`factory/agent/ready.py` and `make capacity` (`factory/agent/capacity.py`): when the Mac's load is over the busy limit and `capacity` reports a free Windows slot, the gate's check run goes through `make remote`. If Windows does not answer ssh, the run falls back to the Mac with one line saying so. Never send uncommitted files: `make remote` already refuses them. Tests: Mac busy with a free slot goes remote; Mac busy with Windows down falls back; Mac idle stays local.

### F2

`factory/agent/ux_remote.py` writes the remote result JSON into the Mac's cache "under the same name". Find why the 2026-12-11 run did not reach the file the rescore (`report_cards_measure.py` or the `rescore` workflow) read, and fix the path or the name. Tests with a fake remote run: the rescore reads the newest result, local or remote.

### F3

`make takeover` (`factory/agent/takeover_ship.py`, `takeover_resync.py`): a second run while a takeover PR for the same page is open must not open another. It updates that PR, or says it is already open. A closed or merged one does not count. Tests: two runs give one PR; a run after a merge opens a new one only when the line differs.

### F4

A lane with no PR (measure only, a decision, a host job) can be ended: `make lane-end PROJECT=<slug> LANE=<id> [NOTE=...]` writes the end event `make land` writes after a merge, so `make orient` and the status portal stop showing its ETA. Tests: an ended lane's ETA is gone; ending an unknown lane fails and names the lanes it knows.

### F6

`make ready` writes `Lane P0 of wiki/projects/<page>.md` as the first body line when a PR changes only `wiki/projects/<page>.md`, or is a takeover PR; lane F12 widens this to any new PR with a worktree event, a touched page or a branch prefix (a lane id must parse by `ID` in `factory/agent/lanes.py`: a capital and a digit or hyphen, so not `page`). Key `agent_outcomes.timeline()` by (project, lane), so P0 PRs of several projects are not counted as re-lands. Then the lead back-fills about 20 merged project PRs with `gh pr edit` (subagents cannot): repo-trim #2154 #2162 #2172 #2185 #2188; ux-content #2158 #2165 #2176; multi-lead #2157 #2179; platform-modularity #2131 #2136 #2141 #2143. That moves them only with F7b's rule 5. Merged one-offs stay in Unowned.

### F7b

Built by a process-engineer, not the advisor that designed it. Keep project id `unowned` and the `U-<N>` lanes; the portal entry becomes a day view titled `Unowned YYYY-MM-DD`. No rollover ever existed: `unowned.settle()` filters lanes only in its done branch, so while any lane is open all 14 days show (91 lanes on 12-11; 28 with the fix).

1. `shown(lane, now)`: open, or its end (or start) falls on today's local date (Mac zone, as `closed_today`). Apply it in both branches of `settle()`.
2. Timeline: events dated today or of a shown lane. Title `Unowned <date>`, a `day` field, `started` = the earliest shown lane.
3. A lane open from an earlier day shows with `carried: true` and its start date (from the worktree event when blank). An ended lane stays with its day.
4. Close unchanged (housekeeping-rest decision 3): done when nothing is open, shown done until local midnight, then hidden. Design choice for this build: past days hidden, ended lanes hidden at local midnight.
5. A PR body Lane line naming a known page beats a stored `project: unowned` event (`work.py`: `lane_branches`, `ProjectBuilder.owner()`).

Files: `factory/status/unowned.py`, `factory/status/work.py`, the portal page under `factory/status/site/work/`, `factory/agent/agent_outcomes.py` if F6 did not key it. Tests: opened 23:50 and merged 00:10; ends 23:59 and hides at 00:00; reopened shows carried; body edited to a page lane leaves Unowned; a day with no PRs has no entry; a harness worktree with no PR carries; a non-UTC offset; two projects' P0 PRs are not a re-land; orient's Up for grabs still lists a PR opened yesterday.

### F8

`make claim FILE=` accepts any tracked file, not only the three shared ones (`factory/agent/holds.py`). A claim ends with its claimer's worktree or pid, or after an expiry, so it cannot go stale. Example: PMR could not hold `.claude/hooks/subagent_guard.py` between #2178 and PMR-L8.

## Next

- Lead since 08:45: Report card content and value scores. F7b runs; then F1 (after RP-L1 #2204 and PMR-L7 land) and F8, each under the standing go.
- F2 left two doc items: the Makefile help for `ux-measure` and the dashboard report-card notes don't name `record --ux-file`.
- F3 left two items: a takeover run inside a worktree does not check for an open takeover PR, and the Makefile help for takeover is unchanged.
- F6: takeover PRs keep their own `Lane Takeover-<stamp>` line (read by `work.py` and `close_rules.py`), so they get no P0 line.
- F10: if the owner still sees two scales, check the Windows core count (`win_cpus`) in the samples; the chart already used one shared scale.
