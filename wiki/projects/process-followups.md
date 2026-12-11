# Process follow-ups (2026-12-11)

Status: active
Lead: process-followups lead, since 2026-12-11 14:14

Goal: Four gaps found on the night of 2026-12-10 to 11 are closed, each with a test: heavy checks go to Windows when the Mac is loaded, remote UX results reach the shared cache, `make takeover` is safe to run twice, and a lane with no PR can be ended.

## Why

- Mac load reached 91 on 8 cores while the Windows box sat at 0 of 2 slots: `make ready`'s check runs stayed on the Mac.
- A `make ux-measure` run on Windows never reached the cache the rescore reads, so the rescore scored the 9 December run.
- Running `make takeover` twice opened #2182 and #2183 for one Lead line, and the tool closed the wrong one.
- T0a of repo-trim measured only and had no PR, and no command ended it, so `make orient` kept showing its ETA as stale.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| F1 | Windows by default: `make ready` runs its checks on Windows when the Mac's load is over the limit and a remote slot is free, and on the Mac when Windows cannot be reached ([detail](#f1)) | process-engineer, high review | RP-L1 (Makefile), PMR-L7 | #2244 | Done 2026-12-11 14:08; leftovers are F17, F18 |
| F2 | Remote results reach the shared cache: a `ux-measure` run on Windows writes where the rescore reads; the `rescore` workflow runs `make ux-measure` and records with `report_cards_v2.py record`, never `make remote` and a typed value ([detail](#f2)) | process-engineer | | #2213 | Done 2026-12-11 |
| F3 | `make takeover` twice gives one PR: a second run finds the open takeover PR and updates or leaves it ([detail](#f3)) | process-engineer | | #2199 | Done 2026-12-11 (4 findings, 2 plausible fixed) |
| F4 | End a lane that has no PR: `make lane-end PROJECT= LANE=` closes its ETA in orient and on the portal ([detail](#f4)) | process-engineer | | #2206 | Done 2026-12-11 |
| F5 | Briefs carry the reproduction of a lead-only failure (`brief-reference.md`) | lead | | #2198 | Done 2026-12-11 |
| F6 | Lane lines on page and takeover PRs, and a portal that files them ([detail](#f6)) | process-engineer | | #2216 | Done 2026-12-11; 14 merged page PRs back-filled with P0 lines |
| F12 | `make ready` files every new PR under its project: first body line from the worktree's `make wt PROJECT=` event, a touched project page, or the branch's slug or initials; else Unowned ([detail](#f6)) | process-engineer, high review | F6 | #2231 | Done 2026-12-11 (high review: 6 confirmed, fixed); note wording #2237 |
| F7a | Design the daily Unowned (advisor) | advisor (Fable) | | | Done 2026-12-11 ([pick](#f7b)) |
| F7b | Build the daily Unowned ([detail](#f7b)) | process-engineer, not the designer | F6 | #2221 | Done 2026-12-11 |
| F9 | Dispatch desk: standing go, what leads send, a state file | lead | | #2208 | Done 2026-12-11 |
| F10 | Host-load chart in % of cores for Mac and Windows, raw load in the tooltip (owner, via Dispatch) | tool-fixer | | #2215 | Done 2026-12-11; cause of the two scales not found |
| F8 | `make claim` for any tracked file, with claims that cannot go stale ([detail](#f8)) | process-engineer, low priority, last | | #2225 | Done 2026-12-11 (high review: 5 confirmed, fixed); help text left (Next) |
| F10b | Load chart capped at 200% of cores, dashed 100% "full" line, off-scale points marked (owner) | tool-fixer | F10 | #2222 | Done 2026-12-11 |
| F11 | A "recent" value (24 h or last 20 samples) beside each windowed report-card measure; scores unchanged (owner) | tool-fixer, lander review | | #2230 | Done 2026-12-11 (5 findings, all wrong) |
| F16 | `make ready` runs CI's checks or names those it skips; a parity test fails on drift ([detail](#f16)) | process-engineer, high review | F1 | #2257 | Stage 1 (parity test, skip line) landing 2026-12-11; stage 2 closes the gaps |
| F13 | Multi-PR work becomes a project up front ([detail](#f13)) | process-engineer, high review | F16 (both gate make ready) | | Waiting |
| F14 | orient drops or marks a cached report-card drop warning once scores.json changed ([detail](#f14)) | tool-fixer | | #2258 | Landing 2026-12-11 (high review: 1 confirmed, fixed) |
| F15 | `make capacity CAN=heavy WAIT=1 HOST=mac` waits for the Mac slot; one brief-template line on remote test runs ([detail](#f15)) | tool-fixer | F1 | | Waiting |
| F17 | A full `check.sh` that cannot reach Windows through `make remote` falls back to the Mac with one line saying so (F1 leftover) | process-engineer | F16 | | Waiting |
| F18 | `make remote` output stops printing `win_run`'s long command line (F1 leftover) | tool-fixer | | | Waiting |
| F19a | Status portal: a lane Gantt by project replaces "Last 5 runs"; merged lanes collapse; the clean-merges box opens the activity page (owner) ([detail](#f19)) | tool-fixer, high review | F14 | | Waiting; owner approves the preview before it lands |
| F19b | Lead context: `make note CONTEXT=NN` and a fuel gauge beside each project's Lead (owner's pick, option 1) ([detail](#f19)) | tool-fixer, high review | F19a | | Waiting; owner approves the preview before it lands |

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

### F13

Owner's request: a session began passkey-login (ADR-045, several PRs) and every PR filed as `Lane: U-<n> of unowned`; even #2234, which adds `wiki/projects/passkey-login.md`, got U-2234. (1) A PR that adds `wiki/projects/<slug>.md` gets `Lane P0` of it before the page merges: F12's rule 2 (`factory/agent/ready_lane.py`) already reads the slug from the path; add the test. (2) Scope trigger: when `make ready` would file a new PR under Unowned and the PR adds an ADR (a new file under `wiki/decisions/`), or the same session (Claude-Session trailer) has another open or 24 h-merged `Lane: U-` PR, it refuses with "this looks like a project: make takeover PROJECT=<slug> (or make wt PROJECT=<slug>), then rerun"; `ONEOFF=1` overrides and is recorded in the body; a gh error never refuses. (3) The portal files a lane under a page that exists only in an open PR (`factory/status/work.py` pages, `unowned.moved`/`name_lane`). High review. May split: make ready part, then portal part.

### F14

`make orient` and the session-start hook showed "Report cards: ax fell 9.554 -> 9.358" from the cached 00:10 daily run (`~/.cache/hart/report-cards/daily.json`, `factory/agent/report_cards_cadence.py`) after #2227 rebaselined 9.554 to 9.455. When `docs/report-cards/scores.json` on origin/main changed after the cache was written, recompute the drop, drop it, or print "(cached HH:MM, scores changed since)". The gate already reads the current point. Tests: a rebaseline hides or marks it; unchanged scores keep it.

### F15

`make capacity CAN=heavy WAIT=1` returns at once when a Windows slot is free, even for a Mac-only heavy job; add `HOST=mac` so WAIT waits for the Mac heavy slot (`factory/agent/capacity.py`, the Makefile capacity target; RP-L1b also edits the Makefile). Add to the brief template (`brief-reference.md`): "Full test run while the Mac heavy slot is busy: ship a checkpoint with make ready (it commits and pushes), then run make remote; do not run make test on the Mac." No shipping of uncommitted diffs (Dispatch, process call).

### F16

On 2026-12-11, 9 of 14 merge breaks were "make ready passed, CI failed" (#2204 x4, #2195 x2, #2196 x2, #2175 x2). (1) A test compares CI's checks (`.github/workflows/check.yml` shards, guards, report-cards; CodeQL aside) with make ready's steps (`factory/agent/ready_tools.py`) and what `make remote` runs (`factory/pipeline/checks.toml`), and fails when a CI check has no ready step and no entry in an explicit commented skip list. (2) Close the gaps; heavy ones go to Windows through F1. (3) make ready prints one line naming the CI checks it skipped and why. First read the CI logs of the 9 breaks and name which check caught each. High review; claim `factory/pipeline/checks.toml` before editing it. May split: parity test and skip line, then the gaps.

### F19

Owner, through the desk, 2026-12-11. F19a: the work page's "Last 5 runs" panel (`factory/status/site/work/index.html`) becomes a Gantt of lanes grouped by project: a bar from each lane's start to its ETA (merge time once merged), coloured merged, running, landing, waiting or planned, a red now line, and a tooltip with the PRs and what the lane waits on (`factory/status/lane_waits.py`). More compact than the desk's mock: merged lanes collapse to one thin row per project. A planned lane starts after the ETA of the lane in its page's "Starts after" column. The clean-merges box links to the activity page. F19b: `make note CONTEXT=NN` (`factory/agent/lanes.py note`) records the lead's context estimate; the Projects list shows a small arc gauge beside the Lead with a 70% tick, the % and its age, faded after 45 min and hidden after 3 h. Both are new looks: the owner sees a preview of the real page and approves before the PR lands (the portal builds from origin/main).

## Next

- Taken over 2026-12-11 14:14 after F1 (#2244) merged. Order: F16 (stage 2 next), then F13 (both change make ready); F15 and F18 as slots free; F17 after F16; F19a then F19b (owner request, preview first). Also the ax report-card drop (9.554 to 9.358) and the three worktrees the sweep kept. Desk: "New dispatch desk".
- F8 left: the Makefile help for claim/unclaim and the holds.py description in `factory/pipeline/map/agents.toml` still say "three shared files".
- F2 left: the Makefile help for `ux-measure` and the dashboard report-card notes don't name `record --ux-file`.
- F3 left: a takeover run inside a worktree does not check for an open takeover PR, and the Makefile help for takeover is unchanged.
- F6: takeover PRs keep their own `Lane Takeover-<stamp>` line (read by `work.py` and `close_rules.py`), so they get no P0 line. 19 merged PRs were back-filled with P0 lines (14 page PRs, plus #2203, #2155, #2219, #2212, #2189).
- `factory/audit/check_mypy.py` looks for mypy only in the main checkout's `.venv` (now a link to `~/.cache/hart/venv-3.13`); the proper fix (HART_VENV or sys.executable) is with repo-python (hart-61).
