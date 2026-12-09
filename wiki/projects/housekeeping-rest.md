# Housekeeping put to rest (2026-12-09)

Status: active

Goal: Housekeeping stops swinging on the agent experience card and stops needing manual cleanup rounds. The card scores leftovers, not work in flight, and the tools clear every leftover kind on their own.

## Why

The hand-scored cards from 11-28 to 12-08 moved 7.5, 9, 6.5, 8, 9 and 8.3. Each drop came from the number of worktrees open when the card was measured, and most of them belonged to agents still working. Each rise came after a manual cleanup round (P-L53, S-L7, AX uplift). v2 scores 9.5 today, but it still counts every worktree (`report_cards_v2_measures.py`, `machine()`).

The advisor (Fable, 2026-12-09) found that the sweep already handles old locks, stale preview servers and closed PRs. Three gaps remain, checked against the code:

- `worktrees.py` keeps a merged worktree with uncommitted changes forever (the `rules.dirty` branch of the sweep).
- `progress_prune.py` skips folders, and the measure counts only `*.md`, so `.claude/progress/lcos-advisor/` (12-03) is not seen.
- Nothing sees stray files in `.claude/worktrees/` (`le-l6-static.log`, 11-27).
- The sweep's "kept" lines go only to the hourly log.

## Owner decisions (2026-12-09)

1. A merged worktree with uncommitted changes, 24 hours after merge: save the changes to `refs/rescue/<topic>` and a patch in `.claude/progress/archive/`, print a line naming both, then remove the worktree.
2. The live worktree count leaves the card. It is recorded unscored and shown in `make capacity` and `orient`.

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| HK-L1 | Sweep reports and clears every kind: `sweep --json` gives each kept entry a reason code and a `since` time; list stray entries in `.claude/worktrees/`; apply decision 1 (rescue ref and patch, then remove; never lose work, never touch a locked live session); send "kept over 24 h" through `owner_notify.py check`. Files: `tools/agent/worktrees.py`, `worktree_rules.py`, `housekeeping.py`, keeping `worktrees.py` under its size limit. Tests: `test_worktrees*`, `test_housekeeping.py` | process-engineer | | |
| HK-L2 | Progress prune takes folders: archive a folder over a day old that no name in use protects, by the same move-never-delete rule as files. File: `tools/agent/progress_prune.py`; its test module | process-engineer | | |
| HK-L3 | Measure and rubric, after L1 and L2 land: `worktree_leftovers` (entries the sweep marks kept, or waiting over 24 h past `since`, plus stray entries) bands `[[0,10],[1,9],[3,7],[6,5]]`; `progress_leftovers` (any file or folder over a day old, not `archive` or dotfiles, the prune's own rule) bands `[[0,10],[3,9],[10,7]]`; `worktrees_live` recorded unscored and shown in `make capacity` or `orient`. New rubric hash; old points keep theirs; confirm `score()` handles the dropped `worktrees` key; `report_cards_page.py check` passes; note the change in `wiki/report-cards.md` | process-engineer | | |

## Done

Fourteen daily status runs in a row with both leftover measures at 0 and no manual cleanup. After that, Housekeeping takes no project lanes; a leftover over 24 hours raises an owner notice instead.

Safety: nothing here touches the layout hosts or MQTT (R2, R3). A locked live session is never released early, and a preview server is ended only by the existing rule (parent gone, every holder stale, a day past merge).
