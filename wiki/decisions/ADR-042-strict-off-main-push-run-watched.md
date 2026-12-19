# ADR-042 — Main no longer requires branches to be up to date

- **Status:** Accepted (owner, 2026-11-27); `strict` back on by the 2026-12-05 amendment, off again by the 2026-12-18 amendment ([R52](../rulings.toml))
- **Amended 2026-12-04** (lane P-L2b of [process-reset](../projects/process-reset.md)): GitHub does the merges and `make land` watches main's push run ([`merging.md`](../../.claude/skills/coordinate/merging.md)); the land queue (`land_queue.py`) and its hook rule are gone. Several sessions may land at once.
- **Amended 2026-12-18** (owner, 18:32 option B, accepted 18:40; plan in the Superintendent's strict-off job): **`strict` is off again; R52 asks only that a PR's own `check` passed.** Evidence: 0 of 182 main runs red, 102 update-branch merges for 177 PRs, about 5.4 min per behind land. How: `strict` goes off in main's branch protection right after this change merges (set by the owner's session, not by a land); `check` stays required, admins included. `make land` runs the guards on the PR head merged with `origin/main` before it arms; it resyncs only on a GitHub conflict, never on the main checkout and never with a forced push; it warns when `strict` is on. `land_wait.py` keeps its update-branch step for a BEHIND PR, which goes quiet while strict is off. Unchanged: main's push run is watched, the main-red rule and the deploy gate (`ci_pass.py`). Red lasts until main's check passes again; a pending rerun does not end it. Decisions 2 and 3 below apply again.
- **Amended 2026-12-05** (lane P-L14 of [process-reset](../projects/process-reset.md)): **`strict` is on again.** Why: the owner's ruling [R52](../rulings.toml), that a PR merges only when it is up to date with main and its check passed on that head (the merge rule in [ADR-039](ADR-039-data-masters-in-git.md)). It is safe now because the merge drivers are gone (#1639), so GitHub's update-branch gives the same result as a local merge and decision 4 no longer applies. Main requires `check` and an up-to-date branch. GitHub then merges an armed PR only when its head is up to date and `check` passed on that head ([auto-merge](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/incorporating-changes-from-a-pull-request/automatically-merging-a-pull-request), [protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [required checks](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks)). The rule is in force through the `strict` setting on main's branch protection. `make land` keeps a PR up to date with `gh pr update-branch`, reads the setting on every land and prints a WARNING when it is off; its steps are in [`merging.md`](../../.claude/skills/coordinate/merging.md). A conflict still needs a local merge (`make sync-main`, or `make ready`), and `make ready` merges the branch's own updated tip from origin before it pushes. Decisions 1 to 3 below are replaced; decision 5 (the merger watches main's push run), the Main red rule and the deploy gate stay.
- **Amended 2026-12-11** (owner, lane CM-3 of [clean-merges](../projects/clean-merges.md)): **`make land` may resync a PR itself.** Merge drivers are back (`toml-entries` for the rulings and map TOML, `csv-rows` for `factory/audit/boundaries_baseline.csv`; `.gitattributes`), and GitHub merges by line with no drivers, so GitHub can call a PR CONFLICTING or DIRTY that git merges cleanly here. When GitHub says so, `make land` (`factory/agent/land_resync.py`) merges the PR's head with `origin/main` in memory; when that is clean and the PR's branch has its own agent worktree on this Mac, at the PR head with nothing uncommitted, it runs `make sync-main` there (`factory/agent/sync_main.py`), `make ready`'s fast checks, and a plain push to the PR's branch, then arms the new head. Never on the main checkout or main, never a forced push, at most two resyncs in one land run. A real conflict, a failed check or a refused push STOPs as before, with the reason. **Amended 2026-12-13** (lane LE-24 of [loose-ends](../projects/loose-ends.md)): when the branch has no worktree, or its worktree is not at the PR head, has uncommitted changes or a merge in progress, or is the main checkout, land commits the in-memory merge itself (`git merge-tree`, `git commit-tree`, head first, then main) and plain-pushes it, leaving every worktree as it is; no fast checks run there, because land's merged-tree guards and GitHub's required check run on the new head before it merges. Each resync and each such STOP writes a friction event (`events.friction`, `resync` or `conflict`).
- **Date:** 2026-11-27
- **Deciders:** lnevo
- **Related:** [ADR-041](ADR-041-baselines-lowered-at-wave-end.md) (baselines lowered at wave end)

## Context

Main's branch protection required the `check` status and `strict`: a PR could merge only when its branch held the latest `main`. With several sessions merging at once, every merge sent each other open PR back to merge `main` in, push and wait for another CI run, even when the two PRs shared no file. ADR-041 removed the largest source of those merges, the baseline lists every PR rewrote. This ADR removes the rule itself.

The order was set by the owner on 2026-11-27: PR A (ADR-041: the baseline sweep and the union merge for the two ratchet lists) and PR B (the deploy gate stops on a red main, and the Main red rule in the `coordinate` skill) merge first, with `strict` still on. Then the owner turns `strict` off and keeps `check` as the one required status. PR C changes the agent rule text to match.

## Decision

1. **`strict` goes off after PR A and PR B** (owner). `check` stays required on the PR's head.
2. **A PR merges once `check` passes on its head** and, beside other sessions, the queue holder gives go. It does not merge `main` in again because main moved.
3. **Merge `main` in only when GitHub shows a conflict**, or when the PR's last `check` run is older than the latest change on main to a file the PR touches.
4. **Files with merge drivers merge locally only.** The union merge (`tools/audit/py_sizes.csv`, `docs/INDEX.md`; `archive/history/wiki/STATUS_LOG.md` until 2026-11-29) and the hand-tables driver (`tools/audit/hand_tables.csv`) run in a local `git merge origin/main`, never in GitHub's merge button, update-branch or the web conflict editor. A PR that touches one of them merges main locally and pushes. `.gitattributes` holds the full list.
5. **Whoever merged watches main's push run** of `check.yml` for the merge commit and reports how it ended. A red run falls under the Main red rule in `.claude/skills/coordinate/merging.md`.

### Deploys (owner rulings, 2026-11-27)

The layout deploy gate (G0c in `tools/hosts/deploy/gate.sh`) and the website deploy ask `ci_pass.py --main-red` about main's push run:

- a run that ended red (failure, cancelled or timed out) stops the deploy;
- a run still in progress does not block;
- no push run for the commit yet does not block, and the deploy says so;
- a `gh` or API error does not block: the deploy prints a warning naming the error and goes on to G4.

## What is caught where

- **On the PR:** the `check` job runs on GitHub's merge of the PR head with main as it was when the run started. It catches what the PR breaks on its own and against that main. A docs-only or light PR runs the quick checks only, and a full PR skips jobs whose inputs match main's last passing stamps (`docs/pipeline-map/checks-and-remote.md`).
- **On main after the merge:** the push run takes the full path, every job with no stamp skips. It catches what two PRs break together when neither run saw the other's change, and what a PR's skips or light path missed. The weekly scheduled run stays as a second net.

## Consequences

- An open PR no longer waits for a fresh CI run each time another PR merges.
- A break between two PRs shows on main, not on a PR. The merger's watch, the Main red rule and the deploy gate keep it from shipping or piling up.
- The rule text lives in `.claude/skills/coordinate/merging.md`, with a short summary in the `coordinate` skill (which took in `handoff` on 2026-11-28) and `/done` step 3.
