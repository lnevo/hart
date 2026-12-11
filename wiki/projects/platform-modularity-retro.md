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
| PMR-L5 | `make land`'s mixing rule (`factory/agent/pr_mix.py`) reads GitHub's commit list, which for a PR with a stale base still holds commits already on main, so two PRs that both merged main look mixed ([detail](#pmr-l5)) | process-engineer, high review | | queued: needs Dispatch's go |
| PMR-L6 | Subagent guard gap: `python3 --check-hash-based-pycs always -m $mod` passes, because a long option with its value as a separate word stops `module_word`'s scan before `-m` ([detail](#pmr-l6)) | process-engineer, high review | | queued: needs Dispatch's go |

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

### PMR-L5

Seen 2026-12-11 on #2151 and #2153: both stopped with "carries 2 commit(s) of another open PR" naming #2150's commits, which were already on main. `gh pr update-branch N` refreshed GitHub's list and cleared it. Fix: drop from each PR's list the commits that are ancestors of `origin/main` (fetched first), with a test for two PRs that both merged the same main.

### PMR-L6

Found by PMR-L3's review (#2151). In `.claude/hooks/subagent_guard.py`, a long option that takes its value as a separate word before `-m` ends the scan, so the module after `-m` is never checked. The guard must check the module whatever options come first. Tests in `factory/audit/tests/test_guards*.py`, with the refusal shown in the PR body.

## Hand-off (hart-61, 2026-12-11 02:00)

hart-61 hands this project to a fresh session (Dispatch's overnight plan). Take over with `make takeover PROJECT=platform-modularity-retro`.

- PMR-L1 #2149, PMR-L3 #2151 and PMR-L2 #2153 were reviewed, verified and returned ready by lane run wf_a31ba166-198, and are in `make land`'s queue. If one stops on the mixing rule naming commits already on main, run `gh pr update-branch N`, then `make land PR=N` again (PMR-L5).
- When #2151 merges, message hart-b1: it is holding #2156 (AX-1, pipeline-clarity) until then, since both edit `subagent_guard.py`.
- PMR-L4 #2164 is in lane run wf_999dad31-5f1 (review and verify). Land it when the run returns it ready.
- PMR-L5 and PMR-L6 are queued. Launch each only after Dispatch, which holds the lane queue, gives a go.
- After the merges, update the rows above. When every lane is merged, write the Retro and run `make close-project PROJECT=platform-modularity-retro`.
- Expected: PMR-L1 raises the ax card's lane first-time share on the next daily run. That is the corrected count, not a real jump.
- Untried live: since #2140, `win_run.sh` sends an unpushed commit to the Windows box as a bundle. That has only been tested against scratch repos, so watch the first real run.

## Rules for the lanes

- Lane agents don't edit this page; they put what was built in the PR body, and the coordinator updates the rows.
- A guard or hook change takes a high review (PMR-L2 touches files every lane reads; PMR-L3 a hook).
