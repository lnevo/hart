# AX friction (2026-12-21)

Status: done (2026-12-21). X1 to X4 landed; item 7 was decided, no lane.

Goal: Agents lose less time to process friction: late guards, stale ETAs, one-off prompts, cloud branches and noisy tools. Each lane ends with a test, and the friction is measured before and after where the code card allows.

## Why

Relief session 4b6839d1 hands this page to the next lead.

The agent experience is a mess after the process, rules and guard cleanup; the question was how to help, and the answer on 2026-12-21 was yes. The Relief session saw these on 2026-12-20 and 21:

1. Guards fire late. The rulings guard rejected a `drops.csv` row at `make land` (the word "owner" in a new row) after `make ready` had passed. CI guards also failed after a green `make ready`.
2. A stale ETA of the "unowned" lane (19:57 the day before) stopped `make land` on every one-off (R56) until `ETA=+30m` was typed.
3. Every one-off hits "Are we working on <topic> as a project?", and `make ready` stops after 6 s until `ONEOFF=1`. Continuing a PR then wants `PR=` plus `MSG=`. It took three failed calls to ship one CSV row.
4. A cloud-branch PR (`agent/cloud/*`) cannot be synced or fixed from the Mac: `sync-main` and `make ready PR=` accept only `agent/claude/*`. A lane's apply step then merges by hand, cannot push, and reports "ready:false, stop" when the truth is "reviewed, no change needed".
5. `worktrees.py remove` refuses dirty trees with no override, and says "in use" when the caller's own shell is inside the folder. A human had to decide about two stale workflow worktrees.
6. `gh` prints a long "gh event listen" hint on every `gh pr` call. It breaks piping to `jq` (callers grep `^{`). `gh pr view` cannot combine `--comments` with `--json`.
7. The report cards count the cleanup itself. `lane_first_time_share`, `worktree_leftovers` and `stops_per_100_launches` fell from the process work, and each fall raised an "up for grabs" alarm and a `drops.csv` row. Decided D1221-aae8 = A (2026-12-21): process cleanup churn counts against the cards, rolls out of the 24-hour window by itself, and gets no skip rule. No lane needed.
8. The U-2948 lane spent about 160k tokens to say "0 findings, nothing to change".

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| X1 | Guards and one-offs: `make ready` runs every guard `make land` runs; an ETA that belongs to no lane does not block a land; one message names the whole one-off path ([detail](#x1)) | process-engineer, high review | #2956, #2958 | #2970 | Done (2026-12-21) |
| X2 | Cloud-branch PRs and lane cost: a no-change review reports ready; a review-only lane skips the apply step when no finding is confirmed ([detail](#x2)) | process-engineer or tool-fixer | | #2965 | Done (2026-12-21) |
| X3 | `worktrees.py remove`: save a patch, then remove, for unlocked, no-PR, superseded trees; say "your shell is in it" ([detail](#x3)) | tool-fixer | | #2966 | Done (2026-12-21) |
| X4 | Silence the `gh` hint for repo scripts ([detail](#x4)) | tool-fixer | | #2961 | Done (2026-12-21) |

## Lane detail

### X1

Items 1, 2 and 3. Reuse the guard registry that #2956 and #2958 leave, so `make ready` and `make land` read one list. For item 2, an ETA that belongs to no lane stops blocking; or the one-off lane refreshes its own ETA on `make ready`. For item 3, either one message names the whole path (`ONEOFF=1`, then `PR=` and `MSG=`), or a single docs-only or data-only PR defaults to one-off. Tests: a `drops.csv` row with a banned word fails in `make ready`; a stale unowned ETA does not stop a land; a one-off ships in one call. Measure: failed calls per one-off before and after.

Done (2026-12-21), #2970 (merge 6b001ff43). The guard report's "went on" share counts a block as repeated when the same rule blocks the same session again within 600 s; the `went_on.jsonl` writer is removed. A one-off land moves only its own unowned lane's ETA, so a stale "unowned" ETA no longer stops lands (R56 wording unchanged). A plain `make ready` on a PR's own sync-main branch ships to that PR, and the MSG stop names the command. The ONEOFF stop needed nothing: 37 stops on 12-19, 14 on 12-20, 0 on 12-21. Late guards measured over 12-19 to 12-21: 28 CI guard stops, median 77 s each plus a ready rerun (about 249 s). `make ready` runs 216 to 410 times a day, so moving ruff, rulings and habits into it would cost about 75 min a day to save about 50. The guards stay where they are; no check moved. Not built: the ruff stop printing `CHECK_ONLY='^ruff$' bash factory/ci/guards.sh`.

### X2

Items 4 and 8. A lane that reviews a PR and changes nothing reports it ready, not "ready:false, stop". A push route for `agent/cloud/*` branches is built only if the owner wants it. When a review-only lane confirms no finding, the apply step is skipped. Tests: a clean PR returns ready with no apply agent; a cloud branch with no change returns ready. Measure: tokens for a clean-PR lane (U-2948 spent about 160k).

Done (2026-12-21), #2965 (merge d0ffc7d63). `lane.js` has a `checkOnly` lane field: with no verified finding there is no apply or read agent, and the result is "reviewed, no change needed", ready. A branch check makes a PR outside `agent/claude/*` review-only. A push route for cloud branches from the Mac was not built.

### X3

Item 5. `worktrees.py remove` saves the diff to `~/.cache/hart/worktree-patches/` and then removes a tree that is unlocked, has no PR and is superseded. When the caller's shell is inside the folder, it says so, not "in use". Tests: a dirty superseded tree is saved and removed; a locked tree or one with an open PR is refused; the shell message appears.

Done (2026-12-21), #2966 (merge b59a808ec). `make wt-rm SAVE_PATCH=1` (`worktrees.py remove --save-patch`) saves the diff and untracked contents to `~/.cache/hart/worktree-patches/`, then removes the tree. It refuses locked trees, trees with a live process, an open PR, ignored files or more than 5 MB. When the caller's shell is inside the folder it says "your shell is in it: cd out". Two CI fix rounds were needed after `make ready` (ratchets, a hook-target py39 entry, a fake process table in tests).

### X4

Item 6. Set the environment variable or add a wrapper that silences the "gh event listen" hint for repo scripts. If a rule needs it, say how in `tools/AGENTS.md`. Test: `gh pr view --json` output pipes to `jq` with no extra text. Note the `--comments` with `--json` gap and name the second call to use.

Done (2026-12-21), #2961 (merge 936810148). No `gh` setting turns off the event-listen hint (the env vars and config keys were tried on gh 2.106.0). `tools/AGENTS.md` has one bullet: `2>/dev/null` only to read a call by eye; scripts keep stderr. #2963 (merge 390b24758) fixed a flaky test fixture (git's `maintenance.lock` vanishing during `copytree`) found while landing X4.
