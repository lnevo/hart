# Housekeeping put to rest (2026-12-09)

Status: done (2027-01-01)

This page is a record of December 2026. Later work replaced some files it names: `lane_truth.py`, `reconcile.py`, `worktrees.py` and `progress_prune.py` are gone.

Goal: Housekeeping stops needing the owner or a cleanup round. Worktrees, dashboard rows, ETAs, owner questions and the unowned project all close from what is true (PR state, worktree, live session), not from an agent remembering to close them. The card scores what is left over, not work in flight.

The owner's words (2026-12-09): "Dashboards don't get cleaned, ETAs go stale, worktrees are left behind. Open questions fail to prompt." and "the last running unowned job should close the project if it's open and the next should reopen it." 

## Why

The hand-scored cards from 11-28 to 12-08 moved 7.5, 9, 6.5, 8, 9 and 8.3. Each drop came from the number of worktrees open when the card was measured, and most of them belonged to agents still working. Each rise came after a manual cleanup round (P-L53, S-L7, AX uplift). v2 scores 9.5 today, but it still counts every worktree (`report_cards_v2_measures.py`, `machine()`).

The advisor (Fable, 2026-12-09) found that the sweep already handles old locks, stale preview servers and closed PRs. Three gaps remain, checked against the code:

- `worktrees.py` keeps a merged worktree with uncommitted changes forever (the `rules.dirty` branch of the sweep).
- `progress_prune.py` skips folders, and the measure counts only `*.md`, so `.claude/progress/lcos-advisor/` (12-03) is not seen.
- Nothing sees stray files in `.claude/worktrees/` (`le-l6-static.log`, 11-27).
- The sweep's "kept" lines go only to the hourly log.

### Common cause (advisor, second pass)

Anything opens a state (a worktree, note, ETA, chat question); only a second step by the same actor closes it. When the agent dies, forgets, or the key does not match (lane ids with hyphens were cut short until #2018; #2009 has no merge event), the state stays open. Three readers (`work.py`, `lanes.py`, `owner_notify.py`) each replay events with their own rules. The worktree sweep is the one part that reads ground truth, and it mostly works.

Today's questions: `make ask` refuses a project without a page, so unowned work cannot ask; the only channel is an hourly GitHub issue comment; orient lists answers, not waiting questions. Four asks were ever recorded.

## Owner decisions (2026-12-09)

1. A merged worktree with uncommitted changes, 24 hours after merge: save the changes to `refs/rescue/<topic>` and a patch in `.claude/progress/archive/`, print a line naming both, then remove the worktree.
2. The live worktree count leaves the card. It is recorded unscored and shown in `make capacity` and `orient`.
3. When the unowned project closes, the portal shows it as done (not blue, which means running) until the end of the day, then hides it. The next one-off reopens it as running.
4. A question waiting for the owner reaches them in the Claude session they are talking to, as a multiple-choice prompt, not through GitHub. The portal's Needs attention shows only questions waiting for an answer, as asked on 2026-12-06.
5. The GitHub owner-notice issue (#1766) is retired: in 3 days it carried 27 comments (20 guard repeats, 6 late lanes, 1 stale portal) and none needed an answer. Guard repeats stay on the card, late lanes go to the coordinator, and the real alarms (main red, portal stale, a worktree kept over a day) are shown in the owner's session. Built in HK-L5.

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| HK-L1 | Sweep reports and clears every kind: `sweep --json` gives each kept entry a reason code and a `since` time; list stray entries in `.claude/worktrees/`; apply decision 1 (rescue ref and patch, then remove; never lose work, never touch a locked live session); send "kept over 24 h" through `owner_notify.py check`. Files: `tools/agent/worktrees.py`, `worktree_rules.py`, `housekeeping.py`, keeping `worktrees.py` under its size limit. Tests: `test_worktrees*`, `test_housekeeping.py` | process-engineer | #2036 | merged: sweep reports every kind with a reason, lists stray files, saves then removes a dirty merged worktree; a non-UTF-8 file no longer crashes it |
| HK-L2 | Progress prune takes folders: archive a folder over a day old that no name in use protects, by the same move-never-delete rule as files. File: `tools/agent/progress_prune.py`; its test module | process-engineer | #2031 | merged: old folders in `.claude/progress` are archived |
| HK-L4 | Reconciler: closes stale rows and passed ETAs, opens and closes the unowned project, from ground truth ([detail](#hk-l4)) | process-engineer | #2034 | merged: `make reconcile` runs hourly, after a land and at session start |
| HK-L6 | Questions: `make ask` accepts unowned; a name-check failure is kept and flagged, not dropped; a page's "Waiting on the owner" items become asks; orient and a UserPromptSubmit hook list waiting questions to the session the owner is talking to, which asks them with AskUserQuestion (multiple choice, recommended first); the GitHub issue notice is no longer used for questions; Needs attention on the portal shows only waiting questions. Files: `tools/agent/decisions.py`, its orient caller, the hook, dashboard `SKILL.md` | process-engineer | #2035 | merged: questions are asked in the session; `make ask` takes unowned |
| HK-L5 | Readers, after HK-L4 and HK-L1: `work.py`, `unowned.py`, `lanes.py` and `owner_notify.py` use `lane_truth` and drop their own copies; closed unowned shows done until end of day (decision 3); orient advice no longer names a missing `wiki/projects/unowned.md`; `make wt PROJECT=unowned` allowed; a lane workflow's worktree records its project lane at launch | process-engineer | #2042 | merged: the portal, orient and notices share one rule for when a row is done; unowned shows done until midnight; GitHub issue #1766 retired and closed; alarms come to the owner's session |
| HK-L3 | Measure and rubric, last: score leftovers only ([detail](#hk-l3)) | process-engineer | #2045 | merged: Housekeeping scores worktree and progress leftovers, stale rows, passed ETAs and questions never shown; the live worktree count is recorded unscored. First count on 2026-12-09: all 0, 11 live worktrees |
| HK-L7 | A "merged #N" note ends a lane only when #N is that lane's own PR, GitHub shows it merged and none of its PRs is open | process-engineer | #2048 | merged |
| HK-L8 | Owner alarms are checked again when shown: a deleted path or a fresh portal stamp drops the alarm; a main-red alarm says when it was seen | process-engineer | #2050 | merged |
| HK-L9 | The sweep removes a clean worktree with no PR whose head is on main, over 1 hour old (submodules included); every worktree under `.claude/worktrees/` appears in the sweep output, removed or kept with a reason. Found when `hk-merged-note` was invisible to the sweep and the measure | process-engineer | #2059 | merged: `hk-merged-note` removed by the sweep itself, 1 hour after it was made |
| HK-L10 | After HK-L9: the leftover measure lists worktrees from git and the folder itself and counts any the sweep did not account for, so a silent skip cannot score 0; `make wt` refuses inside an agent worktree and points to `make note` (the cause of `hk-merged-note`) | process-engineer | #2062 | merged: unaccounted worktrees count at once, live work never; first count 0 of 14 live worktrees |

## Lane detail

### HK-L4

Reconciler: one pure rule (row plus truth gives state and reason) in new `tools/status/lane_truth.py`, and new `tools/agent/reconcile.py` that writes lane-end, ETA-clear and unowned open/close events. Run by the Makefile `housekeeping` target (hourly), after a land, and at session start. Closes nothing if GitHub cannot be read; a fresh worktree under 1 h stays open. Unowned rule: a lane is open while it has a carrier (an open PR on an agent branch with no page Lane line; an unclaimed worktree with commits ahead, changes, a live lock or process, or under 1 h old; a note row whose ETA has not passed and whose session lives). First carrier writes `project unowned status=running`; when the last lane loses its carrier, each lane gets a lane-end event with a reason, ETAs clear, and `project unowned status=done` is written. Three or more unowned lanes from one session make orient suggest a project page, never require one

### HK-L3

Measure and rubric, last, after the others land. Also `stale_rows` (open rows with no carrier over 1 h), `passed_etas` (open ETAs over 30 min past), each `[[0,10],[1,9],[3,7],[6,5]]`; `questions_unprompted` (waiting over 1 h and never printed by `make decisions-waiting` or a long `make orient`) `[[0,10],[1,8],[3,5]]`. Each is the reconciler's dry-run count. Then: `worktree_leftovers` (entries the sweep marks kept, or waiting over 24 h past `since`, plus stray entries) bands `[[0,10],[1,9],[3,7],[6,5]]`; `progress_leftovers` (any file or folder over a day old, not `archive` or dotfiles, the prune's own rule) bands `[[0,10],[3,9],[10,7]]`; `worktrees_live` recorded unscored and shown in `make capacity` or `orient`. New rubric hash; old points keep theirs; confirm `score()` handles the dropped `worktrees` key; `report_cards_page.py check` passes; note the change in `wiki/report-cards.md`

## Done

Fourteen daily status runs in a row with both leftover measures at 0 and no manual cleanup. After that, Housekeeping takes no project lanes; a leftover over 24 hours raises an owner notice instead.

Safety: nothing here touches the layout hosts or MQTT (R2, R3). A locked live session is never released early, and a preview server is ended only by the existing rule (parent gone, every holder stale, a day past merge).
