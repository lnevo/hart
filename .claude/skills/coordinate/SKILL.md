---
name: coordinate
description: Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, merging or closing out several agents' work, when setting a long job's progress-line cadence (ETA and milestone lines, intervals by job length), when more than one Claude session works on the repo, before merging any PR while another session runs, when a session messages about the merge queue ("ready #N", "go #N"), a claim or a file it owns, when starting lane agents beside other sessions' work, or after a merge out of turn.
---

# Hand-offs, lanes and other sessions

Sessions on this Mac share `main`, its capacity and the layout hosts. One session, the **coordinator**, holds the merge queue, and the others are **lane sessions**. `ListAgents` names the live sessions, `SendMessage` reaches one, `notify_when_idle` tells you when one finishes a turn. `AGENTS.md`, "Agents", says how to pick an agent. Merge mechanics and gates: [`merging.md`](merging.md), [`pr-gates.md`](pr-gates.md). Lane detail: [`handoff-notes.md`](handoff-notes.md). Brief template and code rules: [`brief-reference.md`](brief-reference.md).

## Start

1. `ListAgents` and `make orient`: who runs, what is claimed, which worktrees have unmerged commits.
2. Find the coordinator: `make orient` prints it (`Queue: ...`) from the `Coordinator:` line of the active project page ([`handoff-notes.md`](handoff-notes.md), "Coordinator line"). If no page names one, ask every listed session "who holds the merge queue?" before you merge. Alone, you hold the queue.
3. Tell the coordinator your plan in one message (lanes, expected PRs, the files each changes) and ask which open work touches those files and where your PRs go in the queue. Start no lane agent until it answers.
4. Before launching agents, `make capacity CAN=light` (or `edit`); launch only on go. To wait for a free slot, see `handoff-notes.md`, "Capacity".

## Hand-off

On "go" for a hand-off, run its independent items as parallel agents without being asked (`handoff-notes.md`, "Split").

- Size each brief to one PR's work within the agent's run budget ([`brief-reference.md`](brief-reference.md#run-budget)); split larger work into two lanes.
- Copy the [brief template](brief-reference.md#brief-template) and fill it in; keep every line. Write the attribution file first (`handoff-notes.md`, Ship), or `make ready` stops.
- Every editing agent ships with `make ready`, its only checkpoint; the coordinator lands every PR, after the lane's report. Say which agent and model got each item.
- Lane agents do not edit `wiki/projects/*.md` (the edit guard refuses it); they put what was built in the PR body, and the coordinator updates the lane's row when it lands the PR. A coordinator that leaves follows [`handoff-notes.md`](handoff-notes.md), "Hand-over".
- When the owner has asked for workflows, run lanes with the saved `lane` workflow; report cards with `rescore` ([`handoff-notes.md`](handoff-notes.md), "Workflows"). Start one `lane` run per lane, not several lanes in one run: a run returns its PRs only when every lane in it ends, so a ready PR waits on the slowest lane and its ETA passes (code-sweep S4, 2026-12-08).
- Review a one-off PR (no project) with `lane`, not by hand: `{lanes:[{id:'U-<n>', pr, head, files, brief, agentType}]}` with no project. It reviews, sends each finding to `finding-verifier` and fixes on the same PR, and the PR shows in the status page's Unowned group. Run `/code-review` and `make triage` by hand only on a diff that has no PR yet.
- A single one-off request stays Unowned. When requests start to batch into several related changes, suggest a project page to the owner once and carry on either way: a project is offered, never required. Work for a project that already has a page names it (`make wt PROJECT= LANE=`).

## While they run

Set each brief's interval by the job's expected length: under about 10 minutes, start and end lines only; 10 to 30 minutes, a line at least every 3 minutes; longer, every 5. The main session keeps the same intervals and logs around each long command. Watch the progress folder (Monitor recipe and logging: [`handoff-notes.md`](handoff-notes.md), "While they run"). Tell the owner only blockers, decisions and merges. Never report a pending agent's result before it arrives.

The coordinator names each lane once with `make wt PROJECT= LANE=` and types only ETAs, blockers and rulings with `make note` ([`dashboard`](../dashboard/SKILL.md) skill). The portal builds itself from logs. A lane session tells the coordinator its plan and each change.

## Files other sessions own

- The coordinator lists the files each open lane owns. A lane edits only its own; a file two lanes need goes to the earlier one, and the later lane waits or merges main in after it.
- Some files are shared by every lane (`tools/pipeline/checks.toml`, `tools/check.sh`, `tools/ci/unit_decls.py`); the coordinator names the session that owns them. Their rules: [`handoff-notes.md`](handoff-notes.md), "Shared files".
- A large diff to a file many branches touch (`checks.toml`, a lane file of `tools/pipeline/map/`) goes after the other open PRs that touch it, never between them.
- Put each lane's exclusions in its brief, with the reason.
- Every hand-written brief carries the template's "In flight" line (R54, `make inflight` before the first edit). The `lane` workflow adds it itself. The edit guard warns once per file an agent edits there.

## Merging

GitHub's auto-merge does the merges; several may land at once, and main's up-to-date rule puts them in order.

1. Finish the PR's reviews: findings go through `make triage` before any fix ([`handoff-notes.md`](handoff-notes.md), "Review and merge order").
2. Merge `origin/main` in only by the rule in `merging.md` (a conflict), regenerate what the PR owns, push.
3. Send the coordinator `ready #N`, giving the head commit, what the PR touches and that its review is done.
4. Wait for `go #N`. If you push again (a fix, an owner's choice, a merge of main by step 2's rule), tell the coordinator the new head and why.
5. On go: `make land PR=N` (how it runs and its exit codes: [`merging.md`](merging.md)). Send back the merge commit and how main's push run ended. If it ends red, Main red applies (`merging.md`).
6. In the same message, name what the PR ships: its paths in `tools/hosts/live_paths.txt` (layout hosts) and under `www/` (website). The coordinator runs both deploys, one at a time, and plans the layout deploy with the owner; a lane session does not deploy while others run.

**A merge without a go:** tell the coordinator at once, giving the merge commit, what the PR changed and whether it ships.

## Messages

The rules for a message's first line, replies, a peer's request and what to relay to the owner are in [`handoff-notes.md`](handoff-notes.md), "Messages".

## Finish

End with what is done (PR, agent, model), then what is still in progress, then the loose ends, in the order and groups of [`handoff-notes.md`](handoff-notes.md), "Finish". When your last PR merges beside other sessions, tell the coordinator what is left in your lanes and what waits on the owner. Remove your claims in the last commit (`orient.py unclaim`).
