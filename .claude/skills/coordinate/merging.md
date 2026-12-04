# Merging PRs: the mechanics

The one home for the merge rules, linked from the `coordinate` skill; not a skill itself. It is the only place the `make land` steps are written; other docs mention `make land` in one line and link here (owner, 2026-11-28).

## Who merges, and when main goes back in

The main session merges through `make land PR=N`, never with `--admin`; GitHub does the merge (lane P-L2b of [process-reset](../../../wiki/projects/process-reset.md)). `make land` starts a background job and returns at once with its log, `~/.cache/hart/land/<N>.log`; exit 0 means started, not merged. The job refuses a closed PR, one whose base is not main, or one GitHub reports as conflicting (merge `origin/main` into the branch and push, with `make sync-main` while the merge drivers remain). It marks a draft ready, then runs `gh pr merge N --auto --merge --match-head-commit <head>` (`SQUASH=1` for `--squash`). It waits for the merge with no time limit while `check` is queued or running, a line every 3 minutes. A push while auto-merge is armed is fine: `check` gates every head. `check` failing, a conflict or a closed PR stops the job with exit 1 and turns auto-merge off. After the merge it watches main's push run by full SHA, says what ships and runs the housekeeping. Every end, a crash or a signal included, writes a last line `land of #N ended with exit C`. `make land-wait PR=N` waits and exits with the job's code (0 merged and main green, 1 refused, 4 main red, 5 auto-merge armed or main's run not watched to the end); `WATCH=1` runs in the foreground with those codes. Several sessions may land at once: each merge is one commit with its own push run. The subagent guard blocks `land.py` and `make land` for subagents.

`main` requires `check` to pass on the PR's head, and since `strict` was turned off (owner, 2026-11-27) not an up-to-date branch ([ADR-042](../../../wiki/decisions/ADR-042-strict-off-main-push-run-watched.md)). Arm auto-merge only once a PR's reviews are done, or a fast CI merges ahead of the findings.

A PR does not merge `origin/main` in just because main moved: only when GitHub shows a conflict. GitHub's `check` runs on the merge of the head with main at each push; what a check that predates a later change on main misses, main's push run after the merge catches. Merge locally (never rebase; force-push is blocked), regenerate what the branch owns, push, and say in the PR or to the coordinator why.

## Merge drivers

`.gitattributes` lists the merge drivers: the union merge (`tools/audit/py_sizes.csv`, `docs/INDEX.md`) and the hand-tables driver (`tools/audit/hand_tables.csv`, set up by `make wt` and the session-start hook, `tools/ops/merge_drivers.py`). They run only in a local `git merge origin/main`, not in GitHub's merge button, update-branch or web conflict editor, so a PR that touches any of these files merges main locally and pushes. The pipeline map has no driver (ADR-037, 2026-11-29 amendment); a branch that still changes the old `pipeline_map.json` gets a modify/delete conflict: carry its edits into `tools/pipeline/map/`, then `git rm` it. A branch from before ADR-036 that still changes `docs/pipeline-map/index.html` or `www/library/pipeline-map.html` gets a modify/delete conflict on them when it merges main: `git rm` them.

Generated files that several PRs regenerate (`docs/INDEX.md` and the like): each branch regenerates its own; on a conflict, take main's copy and run the generator again (`python3 tools/ops/build_docs_index.py` for the index), never merge one by hand.

## After a merge

Whoever merged watches main's push run of `check.yml` for the merge commit and reports how it ended: it catches what two PRs break together. `make land` does this itself; by hand, `gh run list --workflow check.yml --branch main --event push --commit <merge sha>` (the full 40-character SHA, since a short one matches nothing), then `gh run watch <id>`.

**Main red (owner, 2026-11-27):** while main's push run of `check` is red (failure, cancelled or timed out), the queue holder gives no "go". The PR that broke it fixes forward, or one PR reverts it. Nothing deploys: the deploy gate stops a red main itself (G0c, `ci_pass.py --main-red`).

## Baseline sweep (owner, 2026-11-27)

Lanes do not lower baselines (`mypy_baseline.json`, `habits_baseline.json`, `py_sizes.csv`, `hand_tables.csv`); a count that falls passes with a note. At the end of each wave the queue holder runs `make baselines` in one PR, which lowers the first two and `hand_tables.csv`. `py_sizes.csv` rows are caps with 10 percent headroom that are never lowered; the sweep only drops the rows of files gone or at or under their limit. A lane still adds or changes a row for a new or moved file.

## No failed PRs

A branch becomes a PR only after these pass on it, in order. A lane runs steps 1 to 5 with one `make ready FILES=... MSG=... TITLE=... BODY_FILE=...` (`tools/agent/ready.py`), which stops at the first failure and reports the PR, the head and the remote log.

1. `git fetch`, merge `origin/main` when the rule above says so, then regenerate what the branch owns.
2. The ratchets without `--update`: `check_mypy.py`, `check_habits.py`, `check_py_sizes.py` and `check_ruff.py`. The lane fixes any rise; baselines follow the sweep above.
3. `git add` new files, then `build_pipeline_map.py`, `manifest.py check` and `build_pipeline_map.py --check`.
4. `make static`.
5. Push without a PR, then the gate `make ready` prints in one line. When a changed path feeds a check step that reads a private file (`tools/ci/changed_kind.py --private`; today the AnyRail plan), or with `REMOTE=1`: run `make remote CMD="./tools/check.sh"` with the log saved, and open the PR only on ALL PASSED. Otherwise GitHub's check is the gate: the PR opens as a draft and leaves draft only once that check passes (owner, 2026-11-28).
6. `make land PR=N` arms auto-merge, as above. A draft is marked ready (`gh pr ready N`) first; GitHub merges it only once `check` passes on its head. Merge `origin/main` again only on a conflict, then rerun 2 to 4.

The remote box holds private files GitHub CI lacks (the AnyRail plan), so a remote pass does not prove CI will pass: run plan-reading tests without the plan too.

The owner's decisions on the gates (docs-only and light PRs, when the full remote run applies, batching lanes into fewer PRs) are in [`pr-gates.md`](pr-gates.md).
