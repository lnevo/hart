# One-off work and lane runs

Detail for the coordinate skill's Hand-off list.

## One lane run per lane

Start one `lane` run per lane, not several lanes in one run: a run returns its PRs only when every lane in it ends, so a ready PR waits on the slowest lane and its ETA passes (code-sweep S4, 2026-12-08).

## A PR with no project

Review a one-off PR (no project) with `lane`, not by hand: `{lanes:[{id:'U-<n>', pr, head, files, brief, agentType}]}` with no project. It reviews, sends each finding to `finding-verifier` and fixes on the same PR, and the PR shows in the status page's Unowned group. Run `/code-review` and `make triage` by hand only on a diff that has no PR yet.

## One-off requests

A single one-off request stays Unowned. When a second request of the same nature arrives, ask the owner one plain question, in plain words with no codes: "Are we working on <topic> as a project?" (D1214-6f9f).

- **Yes:** ask the three follow-ups together as one multiple-choice batch: (a) what done looks like, as a draft for the owner to edit; (b) for factory work, how we measure it, with a recommended pick; (c) a backlog item that offsets the new technical debt, with a recommended pick. Then read back the final answers before starting.
- **No:** do the work as a one-off. If more requests follow on the same path, push back: "This looks like a project. Are we working on <topic> as a project?"

A project page's Goal names a fault someone hit, never a card score; no new process project opens after loose-ends (owner D1213-6bde). Work for a project that already has a page names it (`make wt PROJECT= LANE=`).

`make ready` refuses a new PR it would file under Unowned when the PR adds an ADR (a new file under `wiki/decisions/`) or the same session (its Claude-Session line) has another Unowned PR open or merged in the last 24 hours. The refusal asks "Are we working on <topic> as a project?": ask the owner. Yes: add `wiki/projects/<topic>.md` to the PR, or start the project with `make takeover PROJECT=<topic>` or `make wt PROJECT=<topic>`, and run it again. No: `ONEOFF=1` ships it under Unowned anyway and says so in the PR body.

## Proposed topics

`make ready` adds a line `Proposed: <topic>` to a new Unowned PR's body, the topic of its `agent/<who>/<topic>` branch (harness folder names such as `wf_...` propose nothing). `python3 factory/agent/lanes.py status` and the status portal show its open PRs as "proposed: <topic>", grouped by topic.

- A project page adopts the topic when its name is the topic, or when it holds a line `Proposed as: <topic>`. Its PRs then count as lanes of that page, with no PR body edited.
- A topic whose PRs are all merged or closed, with no page, is a closed one-off and drops off both lists by itself.
- A topic whose open PRs all had no activity for 48 hours, or whose sessions were cleared after the PR opened (the session registry's derived-from record), shows as "stale proposed: <topic>": raise it with the owner once. A PR that adds `wiki/projects/<slug>.md` is filed as `Lane P0` of that page before the page merges.
