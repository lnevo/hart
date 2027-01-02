# Process follow-ups (2026-12-11)

Status: done (2026-12-12)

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
| F3 | `make takeover` twice gives one PR: a second run finds the open takeover PR and updates or leaves it ([detail](#f3)) | process-engineer | | #2199 | Done 2026-12-11 (4 findings, 2 plausible fixed); closed: retired, files removed by D4b (#3200) |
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
| F16 | `make ready` runs CI's checks or names those it skips; a parity test fails on drift ([detail](#f16)) | process-engineer, high review | F1 | #2257, #2275, #2276 | Done 2026-12-11; full make remote check.sh ALL PASSED on 2e4641a30 |
| F13 | Multi-PR work becomes a project up front ([detail](#f13)) | process-engineer, high review | #2291, #2292 | Done 2026-12-11 (high review: 1 + 0 findings; #2292 refit under py-sizes) |
| F14 | orient drops or marks a cached report-card drop warning once scores.json changed ([detail](#f14)) | tool-fixer | | #2258, #2266 | Done 2026-12-11; #2266 fixed its ValueError (git pathspec read from factory/agent) |
| F15 | `make capacity CAN=heavy WAIT=1 HOST=mac` waits for the Mac slot; one brief-template line on remote test runs ([detail](#f15)) | tool-fixer | #2295 | Done 2026-12-11 |
| F17 | A full `check.sh` that cannot reach Windows through `make remote` falls back to the Mac with one line saying so (F1 leftover) | process-engineer | #2302 | Done 2026-12-11 |
| F18 | `make remote` output stops printing `win_run`'s long command line (F1 leftover) | tool-fixer | #2309 | Done 2026-12-11 |
| F19a | Status portal: a lane Gantt by project replaces "Last 5 runs"; merged lanes collapse; the clean-merges box opens the activity page (owner) ([detail](#f19)) | tool-fixer, high review | F14 | #2264 | Done 2026-12-11 |
| F19b | Lead context: `make note CONTEXT=NN` and a fuel gauge beside each project's Lead (owner's pick, option 1) ([detail](#f19)) | tool-fixer, high review | F19a | #2270 | Done 2026-12-11 |
| F20 | AX card: orient's CPU time (`orient_cpu_seconds`, user+sys with children, median of 3) replaces wall-clock `orient_seconds`; wall time kept unscored; AX rebaselined (owner) | tool-fixer | #2267 | Done 2026-12-11 |
| F25 | Best score of the day (ruling R62, owner): `report_cards_v2.py record` refreshes the daily cache for the cards it measured, so orient's drop line and the portal headline follow a same-day re-measure; drop lines name the way out; R62 row with its tests ([detail](#f25)) | process-engineer, high review | #2315 | Done 2026-12-11 |
| F32 | Context gauge fed automatically: the statusline script (or a hook) writes each session's context % to the events log, mapped to the project the session leads, so no lead posts `CONTEXT=` by hand (owner request, through the desk) | process-engineer, high review | | #2355 | Done 2026-12-12 (high review: 1 confirmed, fixed); statusline wiring is the owner's step |
| F24 | Rescore reads current steps: drop the out-of-date measuring notes in `wiki/report-cards.md` (lines 63-64: the archived code-quality-wave card, the 11-22 count caveat) so the `rescore` workflow's reader takes the `report_cards_v2.py` path ([detail](#f24)) | docs-keeper | | #2385 | Done 2026-12-12; rescore.js taking measures from report_cards_v2.py is a later process-engineer lane (not filed) |
| F30 | Status portal Gantt shows the last 12 hours by default, with a control to move the window through earlier time; Dependabot PRs no longer set the scale; owner previews first (owner, via the desk) | tool-fixer | #2319 | Done 2026-12-11 |
| F26 | Merged-tree check: `make ready` merges origin/main whenever main moved; `make land` runs `guards.sh` on the in-memory merge before arming; friction events recorded, not shown (owner, retro) ([detail](#f26-to-f29)) | process-engineer, high review | F25 | | Moved to clean-merges (CM-1), 2026-12-11 |
| F29 | Flaky Chrome step in CI: root cause fixed or a steadier check; a retry only as a logged fallback (owner, retro) ([detail](#f26-to-f29)) | tool-fixer | F26 | | Moved to clean-merges (CM-4), 2026-12-11 |
| F27 | Repeat-red gate: after a first failed `check`, `make ready` reruns the failed tests (Linux via make remote if they pass on the Mac) before pushing (owner, retro) ([detail](#f26-to-f29)) | process-engineer, high review | F29 | | Moved to clean-merges (CM-2), 2026-12-11 |
| F28 | Land resyncs: `make land` runs `make sync-main` in the PR's worktree on a clean merge (ADR-042 amended); merge drivers for `boundaries_baseline.csv` and the home.md lists (owner, retro) ([detail](#f26-to-f29)) | process-engineer, high review | F27 | | Moved to clean-merges (CM-3), 2026-12-11 |
| F31 | Unowned and Dependabot as waves: a wave opens on first use, closes with its last PR, and leaves the Work page once closed (owner request) ([detail](#f31)) | process-engineer, high review | F30 | #2346 | Done 2026-12-12 |
| F34 | `.claude/workflows/lane.js` honours a lane's `review` level and rates guard and boundary paths (`domains.toml`, `check_boundaries`) at least high; it ran a low review on P-10's map change and rated P-5A low (pipeline-clarity retro) | process-engineer, high review | | #2359 | Done 2026-12-12 (high review: 0 findings) |
| F35 | `lane.js` fix round passes the lane's real title to `make ready` and pushes; P-5C's fix commits were titled "undefined" and left unpushed (pipeline-clarity retro) | process-engineer, high review | | #2383 | Done 2026-12-12 (high review: 0 findings) |
| F36 | A report-card drop clears once a later full run on main beats its baseline (R62: the day's score is its best full run): `make orient` showed ax 9.554 -> 9.358 from the 2026-12-11 00:10 daily run long after the 23:32 run (d47e8aa) scored 9.605, because the daily job was "not due" and nothing else cleared it (desk triage, 2026-12-12) | process-engineer, high review | F25 | #2374 | Done 2026-12-12 (high review: 2 confirmed, fixed); measures files from before it carry no on_main mark |
| F21 | Desk hello: how a new session makes itself known to the desk with flat startup cost ([detail](#f21)) | process-engineer | | #2388 | Done 2026-12-12 (high review: 0 findings); recommendation (b): the desk checks ListAgents, no hello, no hook change; /clear changes the sessionId |
| F22 | `tested_share` learns `.js` names, as it learned `.sh` names ([detail](#f22)) | tool-fixer | | #2392 | Done 2026-12-12 (high review: 0 findings); .js tested 3 -> 37 of 64; code card unchanged |
| F23 | Project card's Privacy and security area scores CodeQL alerts and Pocket ID security; new rubric, 12-11 rebaselined, rescore (owner, via the desk) ([detail](#f23)) | tool-fixer | #2296, #2303, #2306 | Done 2026-12-11 (owner approved the bands); project card A+ 9.723 |
| F37 | Rename `www/scripts/prepare_github_pages.py` to `prepare_site.py` with its callers; brief line "When a hook or harness check refuses a command, stop and report it; never wrap it in a script" (owner's pick (a), through the desk, 2026-12-12) | process-engineer, high review | | #2381 | Done 2026-12-12; the last comment naming the old file, in `factory/pipeline/checks.toml`, fixed in the same day's follow-up |
| F38 | The worktree sweep matches a PR by head SHA or the newest PR, not by a reused branch name (it matched merged #1931 on `agent/claude/h1` for live #2380), or `make wt` refuses a branch name with a merged PR (desk, 2026-12-12) | process-engineer | F35 | #2394 | Done 2026-12-12 (high review: 0 findings) |
| F39 | `make wt-rm` treats known regenerable gitignored outputs (`docs/pipeline-map/index.html`, `www/library/pipeline-map.html`) as safe to drop, so a finished worktree is not left behind or cleaned by hand (desk, 2026-12-12) | process-engineer | | #2399 | Done 2026-12-12 (high review: 0 findings); list in `factory/agent/regenerable_outputs.csv` |
| F40 | A lead keeps its match after `/clear`: `session_registry.lineage()` follows the transcripts' derived-from (via clear) records; `make orient`'s lead match and F32's statusline gauge use it (desk, after F21) | process-engineer, high review | F21 | #2402 | Done 2026-12-12 (high review: 0 findings); checked on a real cleared session: a 5-id chain in 6 ms |
| F41 | The habits ratchet's coverage compare is keyed to the base commit, so `make ready`'s merge of main (CM-1) voids a compare that just passed (CO-L2 needed a second heavy compare): key it by content (the merged tree, or the diff against main), or have `make ready` merge before the ratchet asks for a compare. Coordinate with clean-merges, which owns CM-1 (desk, 2026-12-12) | process-engineer, high review | | #2413 | Done 2026-12-12 (high review: 0 findings); records keyed by the .py and test-config content; R62 accepts a clean ancestor of origin/main within 30 minutes |
| F42 | `make ready` runs habits on Windows when the Mac is busy; a PR that deletes tests then needs a trim_coverage record ready never builds, and ready ignores its own `--fewer` fell=true. Do what CI does: on fell=true drop habits from CHECKS and leave the verdict to CI, or build the record on that host. Files: `factory/agent/ready.py`, `ready_tools.py` (desk, 2026-12-12) | process-engineer, high review | | #2423 | Done 2026-12-12 (high review: 1 finding, confirmed and fixed) |
| F43 | The lane workflow reports "high review, 0 findings" when the review found things but `make triage`'s verifiers never ran (cap of 8 Claude processes, 1800 s timeout per finding) or the review returned nothing; F1c, F3 and F1b hit it. Report the review's count as unverified then, fail the lane on an empty review, and keep the verifiers off the process cap. File: `.claude/workflows/lane.js` (after CM-5c #2415) (repo-trim, 2026-12-12) | process-engineer, high review | | #2450 | Done 2026-12-12 (high review, three fix rounds: each second review found one more hole in triage's wait budget, all confirmed and fixed: the cross-run queue uncounted, an exhausted run still queuing, a zero budget polling forever) |
| F44 | `make land`'s merged-tree guards failed habits on a PR whose test count fell (CO-L2 #2436, S1-Fb #2439): F42 covered only ready. Land runs `trim_coverage.py --fewer` on the merge and, on fell=true, every guard but habits, as CI does; CI's habits job still gates the merge (hart-b1 and repo-trim, 2026-12-12) | process-engineer, high review | F42 | #2445 | Done 2026-12-12 (high review: 0 findings) |
| F45 | CI's trim-measure checked out with depth 2, so the measured base had no parent; `test_deploy_gates` failed there, no base record was written, the job stayed green (continue-on-error) and habits failed every test-deleting PR (#2436, #2439). Depth 3, a failed measure is a red job naming the suite, and `check` names trim-measure (found by the lead from the base artifact's failed.log, 2026-12-12) | process-engineer, high review | F44 | #2457 | Done 2026-12-12 (high review: 0 findings) |
| F46 | A push to main ran habits on the plain count rule, so every merged test-deleting PR turned main red for one run (#2436). The push and scheduled runs now run the fewer gate and leave habits out when the count fell; the PR's CI already judged it (hart-b1, 2026-12-12) | process-engineer, high review | F45 | #2463 | Done 2026-12-12 (high review: 0 findings) |
| F47 | Owner ruling: R62 becomes "Only the scheduled daily run records or shows a card's drop. A run during work that scores lower is shown to the lead but is neither recorded nor shown as a drop while it can still be fixed; a run that scores higher is recorded." Change the ruling, its enforcer and tests ([detail](#f47)) (owner through the desk, 2026-12-12) | process-engineer, high review | F46 | #2475 | merged #2475 (high review, 1 finding fixed) |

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

Owner's request: a session began passkey-login (ADR-045, several PRs) and every PR filed as `Lane: U-<n> of unowned`; even #2234, which adds `archive/history/wiki/projects/passkey-login.md`, got U-2234. (1) A PR that adds `wiki/projects/<slug>.md` gets `Lane P0` of it before the page merges: F12's rule 2 (`factory/agent/ready_lane.py`) already reads the slug from the path; add the test. (2) Scope trigger: when `make ready` would file a new PR under Unowned and the PR adds an ADR (a new file under `wiki/decisions/`), or the same session (Claude-Session trailer) has another open or 24 h-merged `Lane: U-` PR, it refuses with "this looks like a project: make takeover PROJECT=<slug> (or make wt PROJECT=<slug>), then rerun"; `ONEOFF=1` overrides and is recorded in the body; a gh error never refuses. (3) The portal files a lane under a page that exists only in an open PR (`factory/status/work.py` pages, `unowned.moved`/`name_lane`). High review. May split: make ready part, then portal part.

### F14

`make orient` and the session-start hook showed "Report cards: ax fell 9.554 -> 9.358" from the cached 00:10 daily run (`~/.cache/hart/report-cards/daily.json`, `factory/agent/report_cards_cadence.py`) after #2227 rebaselined 9.554 to 9.455. When `docs/report-cards/scores.json` on origin/main changed after the cache was written, recompute the drop, drop it, or print "(cached HH:MM, scores changed since)". The gate already reads the current point. Tests: a rebaseline hides or marks it; unchanged scores keep it.

### F15

`make capacity CAN=heavy WAIT=1` returns at once when a Windows slot is free, even for a Mac-only heavy job; add `HOST=mac` so WAIT waits for the Mac heavy slot (`factory/agent/capacity.py`, the Makefile capacity target; RP-L1b also edits the Makefile). Add to the brief template (`brief-reference.md`): "Full test run while the Mac heavy slot is busy: ship a checkpoint with make ready (it commits and pushes), then run make remote; do not run make test on the Mac." No shipping of uncommitted diffs (Dispatch, process call).

### F16

On 2026-12-11, 9 of 14 merge breaks were "make ready passed, CI failed" (#2204 x4, #2195 x2, #2196 x2, #2175 x2). (1) A test compares CI's checks (`.github/workflows/check.yml` shards, guards, report-cards; CodeQL aside) with make ready's steps (`factory/agent/ready_tools.py`) and what `make remote` runs (`factory/pipeline/checks.toml`), and fails when a CI check has no ready step and no entry in an explicit commented skip list. (2) Close the gaps; heavy ones go to Windows through F1. (3) make ready prints one line naming the CI checks it skipped and why. First read the CI logs of the 9 breaks and name which check caught each. High review; claim `factory/pipeline/checks.toml` before editing it. May split: parity test and skip line, then the gaps.

### F19

Owner, through the desk, 2026-12-11. F19a: the work page's "Last 5 runs" panel (`factory/status/site/work/index.html`) becomes a Gantt of lanes grouped by project: a bar from each lane's start to its ETA (merge time once merged), coloured merged, running, landing, waiting or planned, a red now line, and a tooltip with the PRs and what the lane waits on (`factory/status/lane_waits.py`). More compact than the desk's mock: merged lanes collapse to one thin row per project. A planned lane starts after the ETA of the lane in its page's "Starts after" column. The clean-merges box links to the activity page. F19b: `make note CONTEXT=NN` (`factory/agent/lanes.py note`) records the lead's context estimate; the Projects list shows a small arc gauge beside the Lead with a 70% tick, the % and its age, faded after 45 min and hidden after 3 h. Both are new looks: the owner sees a preview of the real page and approves before the PR lands (the portal builds from origin/main).

### F21

From the desk (2026-12-11; hart-f1 missed its window). A process-engineer weighs (a) a one-message hello from each new session to the desk holder against (b) zero startup cost: a line in the dispatch-desk skill to check `ListAgents` for idle sessions before asking the owner for a new one, perhaps plus the SessionStart `Desk:` line telling an idle session to message the holder only when it has no task. Keep startup cost flat; a hook change takes a test; the recommendation goes in the PR body.

### F22

From the advisor's verdict on F19a's `drops.csv` row (2026-12-11). `tested_share` (`factory/agent/report_cards_v2_measures.py`; `report_cards.py` `stems_seen`/`is_tested`; `report_cards_measure.py`) counts a `.js` as tested only when a Python stem happens to match (3 of 63 today). Add a `JS_NAME` rule beside `SH_NAME`: a `.js` counts when a test names it as a quoted path. `portal.js` and `projects.js` then count at once; add an assertion naming `gantt.js` to `factory/audit/tests/test_status_lane_gantt.py`. Record a rebaseline if the code card moves.

### F23

Owner, through the desk, 2026-12-11. The project card's Privacy and security area scores only `dependabot_open_alerts` and the secret and private-name findings today. (a) A CodeQL measure: open code-scanning alerts by severity from the GitHub API, read the way Dependabot alerts are (CodeQL is on; 2 open, high, at 18:40). (b) Pocket ID security for the passkey sign-in (PK-1 to PK-6), from repo-side config or read-only HTTP against the public site, never a host or ssh action without the owner; which checks are meaningful comes from the passkey-login lead. (c) A new rubric hash, 12-11 rebaselined the way F20 did, and a rescore. The PR body proposes the measure list and thresholds for the owner.

### F24

From the desk (2026-12-11). The project-card rescore after F23 wrote nothing: the `rescore` workflow's reader took two steps from `wiki/report-cards.md` (lines 63-64, "Take the report card from code-quality-wave", "counts not taken exactly as on 11-22"), and the measurer declined both, as neither is a measure of today's card. Remove or archive those notes and check that the reader's step list for each card comes from `report_cards_v2.py`; a dry run of `.claude/workflows/rescore.js`'s read phase names only current measures. Until it lands, rescore a card with `python3 factory/agent/report_cards_v2.py record --card <id> --label "..."` in a worktree, then `make ready` (how #2303 was made).

### F25

Owner ruling R62, through the desk, 2026-12-11 (drafted with the Fable advisor): a card's point for a day is the best score measured on origin/main that day by a full run of that card; a drop is triaged into current or future work, and once its fix lands the card is measured again the same day. Owner decisions: the portal headline shows the latest measurement while the stored point stays the day's best; a full re-measure on main at or above the last point clears a drop with no fix row; no automatic re-measure. Build: `scores.json` is already best-of-day (`ratchet.decide` adds only a higher point); what goes stale is `~/.cache/hart/report-cards/daily.json`, written only by the 00:10 run. `report_cards_v2.py record` merges its result into it for the cards it measured (a `refresh()` in `report_cards_cadence.py`; not for a partial or off-main run; `at` per card); `ratchet.drop_line` ends with the way out; a `SameDay` test class; the R62 row after R61 in `wiki/rulings.toml` with those tests as enforcers (R59's accepted drop overrides best-of-day); one clause each in `wiki/report-cards.md` and `.claude/skills/dashboard/report-cards.md`.

### F26 to F29

Moved to the clean-merges project (CM-1 to CM-4) on 2026-12-11; kept here for the record. Owner-approved lanes from the clean-merge retro (desk, 2026-12-11): 139 of 154 merges clean that day (90%, 7-day 93%); the definition (`factory/status/merge_flow.py`) stays as is. F26 covers class C, a new test or size limit landing mid-flight (#2244, #2256; #2292 py-sizes, #2300 ruff): `make ready` always merges origin/main when main has moved, not only when main touched the branch's files, and `make land` runs `factory/ci/guards.sh` on the in-memory merge before arming; friction (conflicts caught by `make ready` or `sync-main`, a first CI failure, main red seen locally) becomes its own uncounted event series, not shown yet. F27 covers class D, the same test failing twice (#2175, #2195, #2196, #2204): after a first failed `check`, `make ready` reads the failed test names from the CI log (the reader from #2195) and refuses to push until they pass, on Linux through `make remote` when they pass on the Mac. F28 covers classes A and B, conflicts at land (#2155, #2290, #2279, #2248, part of #2270 and #2272): the owner approved amending ADR-042 so `make land` may run `make sync-main` and push in the PR's own worktree when the merge is clean, never on main, and a real conflict still stops; union-and-sort merge drivers for `factory/audit/boundaries_baseline.csv` and the home.md list sections. F29: the owner wants the flaky CI Chrome step (F20 #2267, attempt 2) fixed at its cause or replaced by a steadier check, with a retry only as a logged fallback. Later, no lane yet: generate the home.md project list from the pages, split the Makefile per domain, split `work.py`.

### F31

Owner request on 11 December, made directly while approving F30. Unowned and Dependabot are one long-lived project each, whose lane collects every PR it ever had (`factory/status/work.py` `batch_lane`, `close_rules.dependabot`, `close_rules.unowned`, `unowned.py`), so their bars span the whole timeline. Make them waves: a wave opens when a PR files under Unowned (or Dependabot opens PRs) and no wave is open, and is named by day and number ("Unowned · 11 Dec #2"); it closes when its last PR merges or closes; the next use opens a new wave, even the same day. A closed wave leaves the Work page (Projects list and Gantt) but stays on the activity and history pages and in the clean-merge counts (owner's pick). A new look: the owner sees a preview of the real page first (owner-preview skill).

### F47

The brief, as the desk approved it (launch it with the lane workflow as written):

Lane F47 of archive/history/wiki/projects/process-followups.md (PR body must start with that line). This is an owner ruling relayed by the Dispatch desk on 2026-12-12; the project was reopened for F46 and F47.

The owner's new R62, word for word:
"Only the scheduled daily run records or shows a card's drop. A run during work that scores lower is shown to the lead but is neither recorded nor shown as a drop while it can still be fixed; a run that scores higher is recorded."

Make the change:
1. wiki/rulings.toml: set R62's `text` to the owner's words exactly, and add `date` or a note line if the file's format keeps an amended date. Update its `enforcer` list to the tests that enforce the new rule, renaming or replacing `SameDay::test_a_later_lower_measure_shows_a_drop_and_the_point_stays`. Run the rulings guard (factory/ci/guards.sh names it) so each enforcer resolves.
2. factory/agent/report_cards_cadence.py: `refresh` (~line 153-195) and whatever writes ~/.cache/hart/report-cards/daily.json. A non-daily run (a same-day `report_cards_v2.py record`, which calls cadence.refresh) that scores LOWER than the card's current day value must not change the day value and must not add a drop. Print one line to the lead instead, for example "<card> measured <x> < <day value>: shown here only (R62), not recorded". A same-day run that scores HIGHER or equal still updates the day value and clears a drop, as today. The scheduled daily run (the 00:10 job: find what runs it, likely factory/agent/report_cards_v2.py or a launchd/cron entry naming it) keeps recording drops as today. Check that report_cards_v2.py's `record` (keep, record_points, scores.json) does not record a lower same-day value either; if it does, gate it the same way, with a line or two in report_cards_v2.py.
3. Tests in factory/audit/tests/test_report_cards_cadence.py (and test_report_cards_v2*.py if record changes):
   - a later lower same-day measure leaves daily.json's value and drops unchanged and prints the lead line;
   - a higher one still updates and clears;
   - the daily run still records a lower value as a drop.
4. Today's case: ux-aa's 13:58 run on 9c13fc96 (ux 9.295) shows as a ux drop in daily.json and in make orient's "Up for grabs". After the change, say in the PR body how it clears: the next refresh or the daily run, or a one-off `report_cards_v2.py` command the lead runs after landing. Don't edit the cache by hand from the lane.

Other work in flight: F46 (.github/workflows/check.yml) is this project's own lane; don't touch check.yml. Run make inflight and make sync-main first. Factory ceiling (F3, retired 2026-12-22): if Factory lines grow, add a reason row to factory/audit/factory_ceiling.csv. The heavy slot is reserved for ux-aa 15:15-16:15: no heavy run.

Agent: process-engineer, in a worktree. High review. Ship with make ready. Do not land; return the PR.

## Lessons so far

Notes for the closing retro (second lead, 2026-12-11 14:14 to 17:00).

- Worked: the lane workflow (build, high review, finding-verifier, fix) returned every PR ready; 0 to 2 findings each, all confirmed and fixed. Owner previews on the real page (LAN link, scratch build) let the owner iterate F19a eight times in an hour before anything landed.
- Broke: 11 CI breaks on 2026-12-11 came from check.sh unit jobs `make ready` never ran (F16 stage 1 found it; stage 2 closes it). Why: make ready grew its own step list and nothing compared it with CI. Change: the parity test now fails on drift.
- Broke: orient showed a stale "ax fell" warning from the 00:10 cache after scores.json was rebaselined (F14), then a ValueError because `git log -- <path>` ran from `factory/agent/`, where the pathspec matched nothing (#2266). Change: pathspecs that start at the repo root (`:(top)`), and a test run from a subfolder.
- Broke: the AX card counted wall-clock orient time, so a busy Mac lowered a repo score (F20 switched to CPU time).
- Broke: the lead's clock times in messages ran about 50 minutes ahead of the real clock; the portal ETAs from `make note` were right. Change: take times from `date` or the tools, never from memory.
- Broke: a lead's guess of its own context % is only an estimate; F19b makes it visible (`make note CONTEXT=`) so the desk can plan hand-offs.
- Friction: new `.js` files lower `tested_share` though their Python side is tested (F22); a CI runner failing to start Chrome stopped a land once (rerun fixed it).

Third lead (hart-f1, 2026-12-11 17:32 to 21:30):

- Worked: the lane workflow and `apply: true` fix rounds; the second review on F25 found a real hole (a dirty worktree at the main tip counted as "on main"). Owner previews patched in the scratch build (12 h, 6 h, 3 h) got approval in minutes; the PR takes the approved diff after.
- Broke: #2292's "cancelled" CI was a failed guard (py-sizes, `work.py` 802 of 800 after main moved), which cancels the run; a rerun repeats it. Change: read the guards log before a rerun; clean-merges CM-1 adds a merged-tree check.
- Broke: F17's fix round restored the `remote` event and `test_eta_ship`'s stand-in kept only the last event. Change: a new event write is checked against every test that stubs the writer.
- Broke: the `rescore` workflow wrote nothing after F23; its reader took stale steps from `wiki/report-cards.md` (F24). Until F24: `report_cards_v2.py record --card <id>` in a clean worktree at origin/main, then `make ready`.
- Broke: `make takeover`'s background job lost a race for `.git/config.lock`; a rerun worked.
- Friction: `make land` stops on a passed ETA (give `ETA=+Nm`); a lane's PR body carried the preview's LAN address and was edited out by hand (briefs: no LAN address in a PR body).

- Worked (third lead, 2026-12-12 01:37 to 08:10): 13 lanes merged (F21, F22, F24, F32, F34 to F40, plus the page PRs). The lane workflow returned every PR ready: 3 findings in all, every one confirmed and fixed. With slots free, the desk's go let two lanes run at once (F32 and F36, F37 and F35), with no file overlap.
- Worked: before landing a PR whose lane ran in under a minute, or whose tests used made-up data, the lead ran the tests or the helper itself (F34's 28 tests; F40's lineage on a real cleared session).
- Broke: a page edit by script split rows on ` | `, which merged empty cells and dropped "Starts after" values; the lead caught it by counting each row's `|` against origin/main. Change: edit a row's last cell only, and compare the cell counts before shipping.
- Broke: a full ax record took 5 minutes, main moved meanwhile, and the daily cache stayed stale twice ("not on origin/main"). See Next.

- Worked (fourth lead, 2026-12-12 08:01 to about 14:30): F37's follow-up and F41 to F45 merged, each on a desk go. Three of them (F42, F44, F45) were one bug met in three places: a PR that deletes tests failed habits in `make ready`, then in `make land`, then in CI. Each fix exposed the next stop. The CI cause came from reading the base artifact's `failed.log`, not the habits message.
- Worked: the lead read the reviewer's transcript whenever a lane said "0 findings" with an empty agent result (F41, F44, F45). Each was a real review, which is what F43 now makes the workflow say for itself.
- Broke: a job with `continue-on-error` showed green while it wrote no record, so the failure surfaced two jobs later as "no coverage record" (F45 makes it red).
- Broke: F43's second review found a new hole in the triage wait budget after each fix round (three rounds). The desk capped it at the third: another hole would have split the budget out as a follow-up.

## Next

- Hand-off (2026-12-12, about 15:20): the lead "process-followups" is near 70% context and hands F47 to a fresh session the desk names. F47's brief is in [Lane detail](#f47), and the desk's go is given. The new lead runs `make takeover PROJECT=process-followups`, launches F47 on `make capacity`, lands it, tells the desk, then runs `make close-project PROJECT=process-followups` again (the Retro is already there; add F47's line to it).

The project closed on 2026-12-12 at the desk's request, so repo-trim can have the Mac. What is left is follow-ups for whichever lead picks them up; none is a lane of this page.

- `rescore.js` writes code-card points by hand: the write agent in `.claude/workflows/rescore.js` adds them to `scores.json` with no v2 provenance (Q8's #2425 was closed for this). It should call `report_cards_v2.py record`, as it already does for ux. It also reads each card's steps as prose from `wiki/report-cards.md` instead of taking the measures from `report_cards_v2.py` (F24's PR body). Wait for ux-aa's UA-9, which edits `rescore.js`. A process-engineer lane.
- Gated, owner-approved 2026-12-12: remove the WSL `~/hart/.venv` symlink (to `~/.cache/hart/venv-3.15`) only once every open branch has merged a main with #2321 and #2339. First check `git branch -r --no-merged`, each open PR's base and the operating flag. WSL `~/.bashrc` line 120 still puts `~/hart/.venv` on PATH (harmless; left as is).
- Owner's step: connect the statusline (F32) with the snippet in #2355's body. Recording context needs it.
- F44's skip of habits in `make land` and F42's skip in `make ready` both worked on CO-L2 #2436 (2026-12-12). S1-Fb #2439 is the next case.
- F47 (#2475) merged: a lower run during work is shown to the lead and not recorded (R62); today's ux drop had already cleared, and the 00:10 daily run rewrites `daily.json`.
- F26 to F29 are in the clean-merges project (CM-1 to CM-4).

## Retro

Agent outcomes: 214 lane PRs closed: 212 merged (1 re-landed, 16 lanes in a series), 2 closed unmerged; first-time share 0.99; 289 guard blocks (subagent_guard: git-write 66, subagent_guard: interpreter-code 65, subagent_guard: expansion-program 42): 275 real, 14 false (7.0 a day), 0 not sorted, 0 from tests; 24 review findings, 18 confirmed by finding-verifier (share 0.75), 10 lines with no count; 0 turn-limit stops.

What worked:

- The lane workflow with a high review and finding-verifier on every guard or CI change: 45 lanes over two days, and every review finding was verified before it was fixed.
- One lane at a time on a desk go, with `make capacity` and `make inflight` first. No two lanes edited the same file without saying so, even with repo-trim, clean-merges and car-cards working on the same files.
- Reading the artifact or transcript behind a surprising result (a green job, "0 findings") before acting on it.

What to fix, each a lane, a PR or none:

- The `rescore.js` follow-up in Next goes to whichever project owns report cards next, after ux-aa's UA-9: none
- The trim path: CO-L2 (#2436) landed through it after F41, F42, F44 and F45, and its merge showed the push run on main still applied the plain count rule (F46 #2463). S1-Fb is the next real case; whoever sees it stop files the lane: none
- #2475: F47's review found `record` and `refresh` deciding what to hold in two different ways. One function, `held`, now decides for both; the code card sits about 0.000003 above its grade line, so the next lines added to `report_cards_cadence.py` need trimming or an accept row.
- #2450: triage's wait budget took three fix rounds. If a fourth hole shows up in use, split the budget out as its own lane rather than patching it again.

