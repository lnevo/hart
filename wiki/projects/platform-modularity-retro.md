# Platform modularity retro (2026-12-11)

Status: active
Coordinator: Platform-modularity-retro, since 2026-12-11 01:50

Goal: The two open items left by [platform-modularity](platform-modularity.md)'s retro are done. The outcomes report tells a planned series of PRs from a redo, and parallel lanes stop colliding in the hand-written shared files.

## Why

- `factory/agent/agent_outcomes.py` counts every PR after the first on a lane id as a re-land. Platform-modularity ran planned series under one id (9 PRs as W3, 8 as W4, 6 as W5), so its report read "29 of 31 re-landed, first-time share 0.06". That says nothing about merges.
- 10 of the 12 land conflicts on Dec 5–8 (#1978, #1979, #1981, #1982) were two lanes editing neighbouring lines of `wiki/rulings.toml` (60 entries) or `factory/pipeline/map/*.toml` (about 850 nodes in 9 files). Lane agents no longer edit project pages, and briefs give each agent its own scratch folder; those parts are done.
- Guard hint nits were left from the #1979 reviews.

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| PMR-L1 | Re-land count in `factory/agent/agent_outcomes.py`: a lane PR counts as re-landed only when an earlier PR on the lane closed unmerged or was reverted ([detail](#pmr-l1)) | process-engineer | | |
| PMR-L2 | Clean merges for `wiki/rulings.toml` and `factory/pipeline/map/*.toml`: measure the conflicts, then the smallest change that stops neighbouring-entry conflicts, every reader still working ([detail](#pmr-l2)) | process-engineer, high review | | |
| PMR-L3 | Guard hint nits from the #1979 reviews in `.claude/hooks/subagent_guard.py`: the hints for `switch` and `checkout <branch>`, `rm --cached`, an attached `-bfoo`, `gh api` comment and review reads (point to `gh pr view --json`), and runner arguments and long options before `python3 -m`. Hint text only; no rule allows or refuses anything new. Tests in `factory/audit/tests/test_guards*.py` | process-engineer | | |
| PMR-L4 | Quieter command output for agents: measure which repo commands fill agent context most, then make their defaults print the result line and a log path, details on request ([detail](#pmr-l4)) | process-engineer | | |

## Lane detail

### PMR-L1

In `land_outcomes`, count a lane PR as re-landed only when an earlier PR on the same lane closed unmerged or was reverted (a revert PR naming it), not every later PR on the lane. Keep the report line's wording and fields; add `series` (lanes with more than one merged PR) if it helps the reader. Recompute platform-modularity's line and put before and after in the PR body. Tests in `factory/audit/tests/` for a planned series, a closed-unmerged redo and a revert.

### PMR-L2

Measure first: which lines conflicted in the land logs (`~/.cache/hart/land/*.log`, `factory/agent/land_conflict.py`) and PRs #1978–#1982. Then pick the smallest change that stops neighbouring-entry conflicts: one file per entry, a `.gitattributes` merge driver that is safe for appended TOML tables, or a sorted layout with blank-line separators. Argue the choice in the PR body.

Every reader keeps working: `check_rulings.py`, `check_agent_docs.py`, `eta.py`, `report_cards_v2_measures.py`, `lane.js`, `check_boundaries.py`, `changed_kind.py`, the map loaders and their tests. If a path changes, update `AGENTS.md`, the rulings' own references and the retired-paths list (`factory/audit/retired_paths.csv`). Add a test that two branches adding neighbouring entries merge cleanly.

### PMR-L4

On 2026-12-11 one coordinator session's Bash results were 67.9k tokens (17% of its context), and about half of that was noise. Measure first, from the session transcripts in `~/.claude/projects/-Users-lnevo-hart/*.jsonl`: tool-result sizes grouped by command, the top ten, and how often each repeats.

Known sources:
- gh 2.106 prints a multi-line "gh event listen" hint after `gh pr view` and `gh pr list`. Find a supported way to turn it off (config, environment), or have the repo's own scripts read PRs in a way that doesn't print it.
- `make land-wait` and the land job print the whole worktree sweep (every "waiting" and "kept" line) after a merge.
- The long tails of `make ready`, `make land` and `make orient`.

Make each default print its result line and the path of a full log, with the detail behind a flag (`VERBOSE=1` or `--verbose`). No change to what any command does or decides. In the PR body, put the before and after sizes for each command you change. Tests where output is already tested (`factory/audit/tests/`).

## Rules for the lanes

- Lane agents don't edit this page; they put what was built in the PR body, and the coordinator updates the rows.
- A guard or hook change takes a high review (PMR-L2 touches files every lane reads; PMR-L3 a hook).
