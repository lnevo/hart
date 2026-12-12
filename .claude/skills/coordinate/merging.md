# Merging PRs: the mechanics

The one home for the merge rules, linked from the `coordinate` skill; not a skill itself. It is the only place the `make land` steps are written; other docs mention `make land` in one line and link here (owner, 2026-11-28).

## Lead's landing

Each lead lands its own PRs; GitHub's auto-merge does the merges, and main's up-to-date rule puts them in order. No one holds a queue and no session sends `ready` or waits for a `go`.

1. Finish the PR's reviews: findings go through `make triage` before any fix ([`handoff-notes.md`](handoff-notes.md), "Review and merge order").
2. Merge `origin/main` in only by the rule below (a conflict), regenerate what the PR owns, push.
3. `make land PR=N` (below). It refuses while main is red, except a `Fixes main red` PR. Note what the merge commit's push run did; if it ends red, Main red applies.
4. Name what the PR ships to the layout hosts and the website ("What a PR ships").

## Who merges, and when main goes back in

The lead of a PR's project merges through `make land PR=N`, never with `--admin`; GitHub does the merge (lane P-L2b of [process-reset](../../../wiki/projects/process-reset.md)). `make land` starts a background job and returns at once with its log, `~/.cache/hart/land/<N>.log`; exit 0 means started, not merged. The job refuses a closed PR, one whose base is not main, or one GitHub reports as conflicting (merge `origin/main` into the branch and push, with `make sync-main`). It reads main's `strict` setting and prints a WARNING when it is off (then GitHub does not hold R52). It marks a draft ready and reads the PR again, then runs `factory/ci/guards.sh` on the PR's head merged with `origin/main` in a throwaway worktree under `~/.cache/hart/land/merged/` (about 20 s); a failed guard stops it with a STOP line naming the guard, before anything is armed. Then it runs `gh pr merge N --auto --merge --match-head-commit <head>` once, on the head it read (`SQUASH=1` for `--squash`, which the lead may use on a PR whose history later commits rewrote); if the branch moved first it stops: land again. Then it polls, a line every 3 minutes. GitHub merges only when the head is up to date with main and `check` passed on it. A PR behind main gets `gh pr update-branch N` (a merge; auto-merge stays on, since only a push by someone without write access turns it off); a network error tries again at the next poll, a conflict stops it. A push while auto-merge is armed is fine: `check` gates every head, and the log says who moved the head. A cancelled or stale `check` waits for the rerun; skipped or neutral counts as passed. A PR that stays clean with `check` passed and unmerged for 3 minutes is merged directly (`gh pr merge N --merge --match-head-commit <head>`), at most three times, then the job stops with exit 1. `check` failing, timing out, failing to start or needing action, a conflict, any other update-branch error or a closed PR stops the job with exit 1 and turns auto-merge off (exit 5 when it cannot be turned off). Twenty failed gh calls in a row, or two hours with no change on the PR, stop it with exit 5 and leave auto-merge as it is. When a gh call fails, the job reads the PR first: if it merged, the land goes on as a merge. After the merge it watches main's push run by full SHA, says what ships and runs the housekeeping. Every end, a crash or a signal included, writes a last line `land of #N ended with exit C`. `make land-wait PR=N` waits and exits with the job's code (0 merged and main green, 1 refused, 4 main red, 5 auto-merge armed or main's run not watched to the end); `WATCH=1` runs in the foreground with those codes. Several leads may land at once, with no queue between them: each merge is one commit with its own push run. The subagent guard blocks `land.py` and `make land` for subagents.

`main` requires `check` to pass on the PR's head and the branch to be up to date with main (`strict`; R52 in [`wiki/rulings.toml`](../../../wiki/rulings.toml); [ADR-042](../../../wiki/decisions/ADR-042-strict-off-main-push-run-watched.md), 2026-12-05 amendment), so GitHub serializes the merges. Arm auto-merge only once a PR's reviews are done, or a fast CI merges ahead of the findings. `make land` prints a WARNING, and writes a `note` event for the status portal, when a PR changes a path in `factory/agent/risky_paths.csv` (hooks, agents, `.claude/settings.json`, `.claude/workflows/`, `wiki/rulings.toml`, `factory/agent/`, `factory/ci/`, `tools/hosts/`, `.github/`, the Makefile, deploy scripts, `tools/hartlib/`, `jmri/build/schematic/`, `jmri/`, `cats/`, the domain and boundary files (`factory/pipeline/map/`, `factory/pipeline/domains.py`, `factory/audit/boundaries_baseline.csv`, `factory/audit/boundary_writes.py`), `factory/pipeline/checks.toml` and `factory/check.sh`; the same set as the lane workflow's `RISKY`) and its description has no line starting `Reviewed:` that names the review and a count of its verified findings (`3 findings`, `0 finding(s)`); the PR still lands (lane P-L35). Markdown files except `.claude/agents/*.md` are exempt, and so are Dependabot's PRs except paths under `.github/`. The review itself still runs by risk in the lane workflow; nobody adds the line by hand to get a PR landed. `make land` refuses a PR that carries a commit also on another open PR (not a merge from main, not a Dependabot PR's), naming that PR: one PR's work would ride the other's to main. It reads every changed path, old and new names of a rename, and checks both rules again when the head moves and before a direct merge, turning auto-merge off when it refuses.

`make ready` merges `origin/main` whenever main has moved past the branch's merge base, so its checks run on the tree CI checks; a conflict aborts and stops. Past that, `make land` brings the PR up to date with update-branch, and a lane merges by hand only on a conflict. Merge locally (never rebase; force-push is blocked), regenerate what the branch owns, push, and say in the PR or to the lead why. After an update-branch the lane's worktree is behind its own branch on origin; the next `make ready` merges that tip first (a fast-forward when the worktree has no commits of its own), so the push never needs force.

Friction events: `make ready` and `make sync-main` stopping on a conflict, a PR's `check` failing (once per PR), `make land` seeing main red and the merged-tree guards refusing each write one line, kind `friction` with a `sub` of `conflict`, `check_failed`, `main_red` or `merged_tree`, to `~/.cache/hart/events/friction/` (`events.friction`). They are kept apart from the event log the status portal reads, so the clean-merge rate does not count them; nothing shows them yet.

## Bringing main in

The repo has no merge drivers and no committed ledgers, so GitHub's update-branch (`gh pr update-branch N`) and a local merge (`make sync-main` in the lane's worktree) give the same result; a conflict needs the local merge. The pipeline map is built from `factory/pipeline/map/` (ADR-037, 2026-11-29 amendment); a branch that still changes the old `pipeline_map.json` gets a modify/delete conflict: carry its edits into `factory/pipeline/map/`, then `git rm` it. A branch that still edits the hand-tables ledger (`hand_tables.csv` under `factory/audit/`, now gone) drops those edits and deletes the file when it merges main. A branch from before ADR-036 that still changes `docs/pipeline-map/index.html` or `www/library/pipeline-map.html` gets a modify/delete conflict on them when it merges main: `git rm` them.

Generated files that several PRs regenerate: each branch regenerates its own; on a conflict, take main's copy and run the generator again, never merge one by hand.

## After a merge

Whoever merged watches main's push run of `check.yml` for the merge commit and reports how it ended: it catches what two PRs break together. `make land` does this itself; by hand, `gh run list --workflow check.yml --branch main --event push --commit <merge sha>` (the full 40-character SHA, since a short one matches nothing), then `gh run watch <id>`.

**Main red (owner, 2026-11-27):** while main's push run of `check` is red (failure, cancelled or timed out), `make land` refuses every PR. The PR that broke it fixes forward, or one PR reverts it. The fixing PR says `Fixes main red: <run id>` in its description, and `make land` lets one such PR through per red run. Nothing deploys: the deploy gate stops a red main itself (G0c, `ci_pass.py --main-red`).

## Ratchets

The mypy, habits and py-sizes ratchets measure against the base commit (`factory/audit/ratchet_base.py`: `CHECK_BASE`, else the merge base with `origin/main`), and so does `check_hand_tables.py` (a railroad table may not be added, and tables in code may not grow in total), so there is no baseline file to lower or merge and nothing to sweep at the end of a wave.

## No failed PRs

A branch becomes a PR only after these pass on it, in order. A lane runs steps 1 to 5 with one `make ready FILES=... MSG=... TITLE=... BODY_FILE=...` (`factory/agent/ready.py`), which stops at the first failure and reports the PR, the head and the remote log.

1. `git fetch`, merge `origin/main` when the rule above says so, then regenerate what the branch owns.
2. The ratchets: `check_mypy.py`, `check_habits.py`, `check_py_sizes.py` and `check_ruff.py`. The lane fixes any rise.
3. `git add` new files, then `build_pipeline_map.py`, `manifest.py check` and `build_pipeline_map.py --check`.
4. `make static`.
5. Push without a PR, then the gate `make ready` prints in one line. When a changed path feeds a check step that reads a private file (`factory/ci/changed_kind.py --private`; today the AnyRail plan), or with `REMOTE=1`: run `make remote CMD="./factory/check.sh"` with the log saved, and open the PR only on ALL PASSED. Otherwise GitHub's check is the gate: the PR opens as a draft and leaves draft only once that check passes.
6. `make land PR=N` arms auto-merge, as above. A draft is marked ready (`gh pr ready N`) first; GitHub merges it only once `check` passes on its head. Merge `origin/main` again only on a conflict, then rerun 2 to 4.

The remote box holds private files GitHub CI lacks (the AnyRail plan), so a remote pass does not prove CI will pass: run plan-reading tests without the plan too.

The owner's decisions on the gates (docs-only and light PRs, when the full remote run applies, batching lanes into fewer PRs) are in [`pr-gates.md`](pr-gates.md).

## What a PR ships

In the same message, name what the PR ships: its paths in `tools/hosts/live_paths.txt` (layout hosts) and under `www/` (website). Layout-host deploys stay with the owner, who plans them with the lead. A website deploy takes the deploy lock, so one runs at a time: a held lock stops `make deploy-site` and names the holder (`HART_DEPLOY_WAIT=<seconds>` waits first). A lane session does not deploy.
