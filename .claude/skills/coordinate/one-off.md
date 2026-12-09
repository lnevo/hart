# One-off work and lane runs

Detail for the coordinate skill's Hand-off list.

## One lane run per lane

Start one `lane` run per lane, not several lanes in one run: a run returns its PRs only when every lane in it ends, so a ready PR waits on the slowest lane and its ETA passes (code-sweep S4, 2026-12-08).

## A PR with no project

Review a one-off PR (no project) with `lane`, not by hand: `{lanes:[{id:'U-<n>', pr, head, files, brief, agentType}]}` with no project. It reviews, sends each finding to `finding-verifier` and fixes on the same PR, and the PR shows in the status page's Unowned group. Run `/code-review` and `make triage` by hand only on a diff that has no PR yet.

## One-off requests

A single one-off request stays Unowned. When requests start to batch into several related changes, suggest a project page to the owner once and carry on either way: a project is offered, never required. Work for a project that already has a page names it (`make wt PROJECT= LANE=`).
