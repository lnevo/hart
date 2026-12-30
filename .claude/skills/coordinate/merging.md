# Merging PRs: the mechanics

The one home for the merge rules, linked from the `coordinate` skill; not a skill itself.

## Lead's landing

Each lead lands its own PRs; GitHub's auto-merge does the merges. There is no merge queue, and no session sends `ready` or waits for a `go`.

1. Finish the PR's reviews: findings go through `make triage` before any fix ([`handoff-notes.md`](handoff-notes.md), "Review and merge order").
2. Merge `origin/main` in only by the rule below (the branch is behind at `make ready`, or a conflict), regenerate what the PR owns, push.
3. `make land PR=N`, then `make land-wait PR=N`, one PR per call: never in a loop and never with the output discarded. Report how the merge commit's push run stands ("After a merge"); if it ends red, Main red applies.
4. Name what the PR ships to the layout hosts and the website ("What a PR ships").

## Who merges, and when main goes back in

Every open PR has one lander: its project's lead (the `Leads:` line of `make orient`), or the session that took it up for an unowned PR. It merges through `make land PR=N`, never with `--admin`. Subagents may not run it.

`make land` (`factory/ship_merge.py`) arms GitHub's auto-merge (a merge commit) on the head it read, and returns. `factory/land/ship.py` starts it from an unpacked copy of one commit of `origin/main`, so main's code and lists decide each landing, not the checkout's; `ship.py land` on its own lands nothing. It refuses:

- a PR that is not open into `main`, or that GitHub reports as conflicting (`make sync-main PR=N`, then `make ready PR=N`);
- a PR labelled `hold`. Whoever records an owner hold adds the label and runs `gh pr merge N --disable-auto`; any lead removes it only citing the recorded decision id in the PR (D1214-05bf);
- a red main, except a fix (Main red, below);
- a PR that carries a commit also on another open PR (not a merge from main, not a Dependabot PR's);
- a draft whose `check` has not passed. A draft whose check passed is marked ready.

A PR GitHub reports as behind main gets `gh pr update-branch N` and a stop: run `make land` again when the check is green.

`main` requires `check` to pass on the PR's head and no longer an up-to-date branch (`strict` off; [ADR-042](../../../wiki/decisions/ADR-042-strict-off-main-push-run-watched.md), 2026-12-18 amendment). Main's full push run, the main-red rule and the deploy gate catch what two PRs break together. Arm auto-merge only once a PR's reviews are done, or a fast CI merges ahead of the findings.

`make land` also refuses a PR that changes a path in main's `factory/ci/risky_paths.csv` (a file moved out of one counts) when its description has no line that starts `Reviewed: high`, names the one commit that was reviewed and holds a count of findings, such as `Reviewed: high (Codex, <sha>), 3 findings, all fixed`. A line in a comment, a code block or a quote does not count. A risky file changed between that commit and the head is refused; a merge of main alone is not, unless a conflict in a risky file was settled by hand. After fixes, have them checked and name the head that was checked last. The line states a review that was done. The lane workflow returns it in `reviewed` after a high review; after a Codex or `/code-review high` review the lead writes it. Never write it for a review that did not run. A PR of more than 3,000 files is refused (GitHub lists no more): split it. Markdown files and files in a `tests/` folder are exempt, and so are Dependabot's PRs while every commit is its own, except paths under `.github/`. When a lane is stuck, run it again on the PR as it stands (`checkOnly`). `python3 factory/ship.py risky --pr N` says whether a PR touches the list.

A Codex review starts with one line, as a background shell whose end is the notice: `make codex-review NAME=<job> PR=<n> HEAD=<sha> BRIEF=<file>` (`LANE=<lane brief>`; a second round adds `OLD=<last reviewed sha> LAST=<last review>`). It refuses from 70% of the Codex week. The last line names `findings.md`: its findings are unverified and stay off GitHub.

`make ready` merges `origin/main` whenever the branch is behind it, after first merging the branch's own tip on origin when the worktree lacks it. A conflict aborts and stops. Resolve it with `make sync-main`, then `make sync-main CONTINUE=1`, and push with `make ready`. Never rebase; force-push is blocked. Git and merge questions go to the `advisor`.

## Bringing main in

A branch that still changes the old `pipeline_map.json` or a file under `factory/pipeline/map/` gets a modify/delete conflict when it merges main: `git rm` it (the map is gone, D1224-4213). A branch that still edits the hand-tables ledger (`hand_tables.csv` under `factory/audit/`, now gone) drops those edits and deletes the file when it merges main. A branch from before ADR-036 that still changes `docs/pipeline-map/index.html` or `www/library/pipeline-map.html` gets a modify/delete conflict on them when it merges main: `git rm` them.

Generated files that several PRs regenerate: each branch regenerates its own; on a conflict, take main's copy and run the generator again, never merge one by hand.

## After a merge

Whoever merged reports how main's push run of `check.yml` for the merge commit ended, or that it is still running: it catches what two PRs break together. `make land-wait` watches it to the end; on the first failed or timed-out run of a red streak it raises the owner's `main-red` notice naming the PR, and `make land` and the deploy gates read the red run from GitHub. By hand, `gh run list --workflow check.yml --branch main --event push --commit <merge sha>` (the full 40-character SHA, since a short one matches nothing), then `gh run watch <id>`.

**Main red (owner, 2026-11-27):** while main's push run of `check` is red (failure, cancelled, timed out, not started or waiting for an approval), `make land` refuses every PR. The PR that broke it fixes forward, or one PR reverts it. The fixing PR's title starts `Fixes main red:` and its description has the line `Fixes main red: <run id>`; `make land` lets one such PR through per red run. Nothing deploys: the deploy gate stops a red main itself (G0c, `ci_pass.py --main-red`).

## Waiting on a PR

After `make land`, wait with `make land-wait PR=N`, started with Bash `run_in_background`, one per PR, so the session wakes once. Never write an until-loop, a Monitor script or `gh` polling for it. It returns 0 when the PR is merged and main's push run is green, 1 when nothing merged, 4 when main is red, 5 when it could not watch to the end (including no merge within an hour), 6 when all is as for 0 but the PR merged with a head or a `hold` label that `make land` did not pass. While it waits, a push to the PR or a `hold` label turns auto-merge off and ends it with 1: run `make land` again. Its log is `~/.cache/hart/land/<N>.log`.

On 0 it fast-forwards the main checkout, sweeps the PR's worktree once it may go, and deploys the website when the merge changed a file the site build reads, `www/` or railroad data (`deploy_inputs` in `factory/audit/portal_inputs.py`, tests aside; owner decision D1222-2def, widened 2026-12-29): a held deploy lock skips it, a failure raises one owner notice and is not retried on that commit. A site change whose merge did not end green goes out with the next green merge. Deploy the site by hand only after it has ended, and only if it says `site deploy: skipped` or `FAILED`, or if it exited 5 without a merge and the PR merged later with a site change. A session still starts Pi and Windows deploys.

## Ratchets

The mypy ratchet measures against the base commit (`factory/audit/ratchet_base.py`: `CHECK_BASE`, else the merge base with `origin/main`), so there is no baseline file to lower or merge and nothing to sweep at the end of a wave.

## No failed PRs

A lane ships with one `make ready TITLE=... BODY_FILE=...` (`FILES=` and `MSG=` override). It stops at the first failure, and:

1. commits every changed file, new ones included;
2. merges `origin/main` when the branch is behind it;
3. runs the private host values test (one test of `tools/hosts/tests/test_load_env.py`, skipped where `hart.env` is missing), the public-text check and the golden compare, which builds the site when a changed file feeds it (no portal check, and no other unit tests than those in step 4);
4. for a change that is not docs only: when a changed path feeds a check step that reads a private file (`factory/ci/changed_kind.py --private`; today the AnyRail plan), runs the plan checks on dev (`factory/ship_plan.py`, D1220-9fd5 A): the plan jobs and the unit tests that skip without the plan;
5. pushes, and opens or updates the PR. A change that is not docs only opens as a draft until GitHub's `check` passes.

Ruff and the mypy ratchet (`check_ruff.py`, `check_mypy.py`) and the static jobs run in CI (owner 12-20 Q4). The lane regenerates what its change owns and fixes any finding CI reports (a rise in a mypy count is a warning, a rise in a lint count prints nothing); `make static` (about 20 s) is an optional local run. To force a remote run, run `make remote CMD="./factory/check.sh"` first, with the log saved, and run `make ready` only on ALL PASSED.

Dev and the remote box hold private files GitHub CI lacks (the AnyRail plan), so a pass there does not prove CI will pass: run plan-reading tests without the plan too.

The owner's decisions on the gates (docs-only PRs, when the full remote run applies, batching lanes into fewer PRs) are in [`pr-gates.md`](pr-gates.md).

## What a PR ships

In the same message, name what the PR ships: its paths in `tools/hosts/live_paths.txt` (layout hosts) and under `www/` (website). Layout-host deploys run as needed through the deploy skill (R1). A website deploy takes the deploy lock, so one runs at a time: a held lock stops `make deploy-site` and names the holder (`HART_DEPLOY_WAIT=<seconds>` waits first). A lane session does not deploy.
