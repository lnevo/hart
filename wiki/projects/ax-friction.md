# AX friction (2026-12-21)

Status: not started (waiting on the Superintendent's go and the guard cut, #2956 and #2958)

Goal: Agents lose less time to process friction: late guards, stale ETAs, one-off prompts, cloud branches and noisy tools. Each lane ends with a test, and the friction is measured before and after where the code card allows.

Lead: Relief session 4b6839d1 hands this page to the next lead.

## Why

The agent experience is a mess after the process, rules and guard cleanup; the question was how to help, and the answer on 2026-12-21 was yes. The Relief session saw these on 2026-12-20 and 21:

1. Guards fire late. The rulings guard rejected a `drops.csv` row at `make land` (the word "owner" in a new row) after `make ready` had passed. CI guards also failed after a green `make ready`.
2. A stale ETA of the "unowned" lane (19:57 the day before) stopped `make land` on every one-off (R56) until `ETA=+30m` was typed.
3. Every one-off hits "Are we working on <topic> as a project?", and `make ready` stops after 6 s until `ONEOFF=1`. Continuing a PR then wants `PR=` plus `MSG=`. It took three failed calls to ship one CSV row.
4. A cloud-branch PR (`agent/cloud/*`) cannot be synced or fixed from the Mac: `sync-main` and `make ready PR=` accept only `agent/claude/*`. A lane's apply step then merges by hand, cannot push, and reports "ready:false, stop" when the truth is "reviewed, no change needed".
5. `worktrees.py remove` refuses dirty trees with no override, and says "in use" when the caller's own shell is inside the folder. A human had to decide about two stale workflow worktrees.
6. `gh` prints a long "gh event listen" hint on every `gh pr` call. It breaks piping to `jq` (callers grep `^{`). `gh pr view` cannot combine `--comments` with `--json`.
7. The report cards punish the cleanup itself. `lane_first_time_share`, `worktree_leftovers` and `stops_per_100_launches` fell from the process work. Each fall raised an "up for grabs" alarm and a `drops.csv` row.
8. The U-2948 lane spent about 160k tokens to say "0 findings, nothing to change".

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| X1 | Guards and one-offs: `make ready` runs every guard `make land` runs; an ETA that belongs to no lane does not block a land; one message names the whole one-off path ([detail](#x1)) | process-engineer, high review | #2956, #2958 | | Not started |
| X2 | Cloud-branch PRs and lane cost: a no-change review reports ready; a review-only lane skips the apply step when no finding is confirmed ([detail](#x2)) | process-engineer or tool-fixer | | | Not started |
| X3 | `worktrees.py remove`: save a patch, then remove, for unlocked, no-PR, superseded trees; say "your shell is in it" ([detail](#x3)) | tool-fixer | | | Not started |
| X4 | Silence the `gh` hint for repo scripts ([detail](#x4)) | tool-fixer | | | Not started |
| X5 | Report cards and process churn: owner decision first, then a lane if the windows change ([detail](#x5)) | owner, then tool-fixer | owner answer | | Not started |

## Lane detail

### X1

Items 1, 2 and 3. Reuse the guard registry that #2956 and #2958 leave, so `make ready` and `make land` read one list. For item 2, an ETA that belongs to no lane stops blocking; or the one-off lane refreshes its own ETA on `make ready`. For item 3, either one message names the whole path (`ONEOFF=1`, then `PR=` and `MSG=`), or a single docs-only or data-only PR defaults to one-off. Tests: a `drops.csv` row with a banned word fails in `make ready`; a stale unowned ETA does not stop a land; a one-off ships in one call. Measure: failed calls per one-off before and after.

### X2

Items 4 and 8. A lane that reviews a PR and changes nothing reports it ready, not "ready:false, stop". A push route for `agent/cloud/*` branches is built only if the owner wants it. When a review-only lane confirms no finding, the apply step is skipped. Tests: a clean PR returns ready with no apply agent; a cloud branch with no change returns ready. Measure: tokens for a clean-PR lane (U-2948 spent about 160k).

### X3

Item 5. `worktrees.py remove` saves the diff to `~/.cache/hart/worktree-patches/` and then removes a tree that is unlocked, has no PR and is superseded. When the caller's shell is inside the folder, it says so, not "in use". Tests: a dirty superseded tree is saved and removed; a locked tree or one with an open PR is refused; the shell message appears.

### X4

Item 6. Set the environment variable or add a wrapper that silences the "gh event listen" hint for repo scripts. If a rule needs it, say how in `tools/AGENTS.md`. Test: `gh pr view --json` output pipes to `jq` with no extra text. Note the `--comments` with `--json` gap and name the second call to use.

### X5

Item 7, open owner decision: should process churn count against the cards, or should a day that carries a "fix" row in `drops.csv` be skipped by the window? Not decided here. If the answer is to change the windows, X5 becomes a tool-fixer lane with a test that a skipped day does not move the card.
