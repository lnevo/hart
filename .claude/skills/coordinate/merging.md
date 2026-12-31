# Landing a PR

Each lead lands its own PRs. A PR nobody leads is landed by the session that takes it up.

## What `make ready` checks

`make ready` commits, merges `origin/main` when the branch is behind, checks, pushes and opens the PR. Its checks are:

- no private host values, and the public-text check;
- the unit tests that use a changed file, directly or through imports;
- the golden compare of built outputs, which lists the differences in the PR body and stops only when a build fails;
- the plan checks, when the change feeds a check that reads the private AnyRail plan;
- the UX rules on changed site pages, which only warn.

It does not run the static checks. GitHub's `check` runs those on the PR. `make static` (about 20 s) runs most of them on the Mac and is optional. A PR that is not docs only opens as a draft, and `make land` marks it ready once `check` has passed.

## Steps

1. If the PR needs a review ([`SKILL.md`](SKILL.md), "Who finishes the work"), finish it before you land. `make land` itself refuses a PR that changes a path in `factory/ci/risky_paths.csv` without a `Reviewed: high` line for its head. The `lane` workflow returns that line; after another review the lead writes it ([PR template](../../../.github/pull_request_template.md)).
2. `make land PR=N` as a background command, one per PR. A draft waits for its check. It ends when main's run has ended, removes the worktree, and deploys the website when the merge changed it. When it refuses, it says why and what to do. If it was stopped after it armed the merge, `make land-wait PR=N` takes it up again.
3. Tell the owner what landed, how main's run ended, and what still has to go to the Pi or Windows (paths in `tools/hosts/live_paths.txt`). Those deploys follow the [`deploy`](../deploy/SKILL.md) skill, once after the last merge of a batch. If `make land` says the site deploy was skipped or `FAILED`, run `make deploy-site`.

Land first the PRs that others build on. A `hold` label stops a landing: add it when the owner says to hold a PR, with `gh pr merge N --disable-auto`, and remove it only on the owner's recorded decision.

## Conflicts

Run `make sync-main` in the PR's worktree, edit the files it lists, run `make sync-main CONTINUE=1` (`ABORT=1` gives up), then `make ready`. Uncommitted work can stay in the tree; when git refuses because of it, commit or stash the files the message names. From another worktree use `make sync-main PR=N` and `make ready PR=N`. Take main's copy of a generated file and run its generator again. Never rebase.

## Main red

While main's `check` is red or a serious CodeQL alert is open, nothing lands but the fix, and a red main also stops deploys. `make land` gives the fix to one session as a job (`main-red-<run>` or `codeql-<number>`): the one whose merge turned main red, or else the first it stops. That session runs `make wt TOPIC=<job>`, fixes forward or reverts, and lands it; only that branch lands. Every other landing waits and goes on by itself, so start no fix without the job. The job passes on when its session ends, or when it is past due with no PR and no `make blocked`.

## Codex review

`make codex-review NAME=<job> PR=<n> HEAD=<sha> BRIEF=<file>`, as a background command. A second round adds `OLD=<last reviewed sha> LAST=<last review>`. The findings it names are not verified and stay off GitHub: pass them to a `lane` run on the PR in its `findings` field.
