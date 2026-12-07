---
name: coordinate
description: Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, merging or closing out several agents' work, when setting a long job's progress-line cadence (ETA and milestone lines, intervals by job length), when more than one Claude session works on the repo, before merging any PR while another session runs, when a session messages about the merge queue ("ready #N", "go #N"), a claim or a file it owns, when starting lane agents beside other sessions' work, or after a merge out of turn.
---

# Hand-offs, lanes and other sessions

Sessions on this Mac share `main`, its capacity and the layout hosts. One session, the **coordinator**, holds the merge queue; the others are **lane sessions**. `ListAgents` names the live sessions, `SendMessage` reaches one, `notify_when_idle` tells you when one finishes a turn. `AGENTS.md`, "Subagents", says how to pick an agent. Merge mechanics and gates: [`merging.md`](merging.md), [`pr-gates.md`](pr-gates.md). Lane detail (split, models, shipping, review triage, hand-over): [`handoff-notes.md`](handoff-notes.md). Brief template and code rules: [`brief-reference.md`](brief-reference.md).

## Start

1. `ListAgents` and `make orient`: who runs, what is claimed, which worktrees have unmerged commits.
2. Find the coordinator: the session that took the queue writes `Coordinator: <session name>, since YYYY-MM-DD HH:MM` under the `Status:` line of its active project page, removes it when it hands over, and `make orient` prints it (`Queue: ...`). If no page names one, ask every listed session "who holds the merge queue?" before you merge. Alone, you hold the queue.
3. Tell the coordinator your plan in one message (lanes, expected PRs, the files each changes) and ask which open work touches those files and where your PRs go in the queue. Start no lane agent until it answers.
4. Before launching agents, `make capacity CAN=light` (or `edit`); launch only on go. To start the next lane when a slot frees, `make capacity CAN=edit WAIT=1` checks every 30 s and exits 0 on go, or 1 with the last hold line after `TIMEOUT` (default 30m). The Bash tool stops a foreground command after 2 minutes (10 at most), so run the wait with `run_in_background`, or give `TIMEOUT=9m` and a 600 s tool timeout.

## Hand-off

On "go" for a hand-off, run its independent items as parallel agents without being asked (split rules: [`handoff-notes.md`](handoff-notes.md)).

- Size each brief to one PR's work within the agent's run budget ([`brief-reference.md`](brief-reference.md#run-budget)); split larger work into two lanes.
- Copy the [brief template](brief-reference.md#brief-template) and fill it in; keep every line. Write the attribution file first (`handoff-notes.md`, Ship), or `make ready` stops.
- Every editing agent ships with `make ready`, its only checkpoint; the coordinator lands every PR, after the lane's report. Say which agent and model got each item. A coordinator that leaves follows "Hand-over" in `handoff-notes.md`.
- Lane agents do not edit `wiki/projects/*.md` (the edit guard refuses a subagent's edit there); they put what was built in the PR body. The coordinator updates the lane's row when it lands the PR: `make land` prints the page and lane after the merge.
- When the owner has asked for workflows, run lanes with the saved `lane` workflow (`.claude/workflows/lane.js`; args: project page and lanes with brief and agent). It builds, reviews by the paths touched, sends each finding to `finding-verifier`, and has the fix agent continue the same PR (`make sync-main PR=N`, then `make ready PR=N`). It returns the PRs to land; subagents may not run `make land`. Report cards: the `rescore` workflow. Preview a portal change before it lands: `make status-preview BRANCHES=`.

## While they run

Set each brief's interval by the job's expected length: under about 10 minutes, start and end lines only; 10 to 30 minutes, a line at least every 3 minutes; longer, every 5. The main session keeps the same intervals in its own reports, and logs before and after each long command (full `check.sh`, `make remote`, a build) with its expected duration. Watch the progress folder (Monitor recipe in `handoff-notes.md`) and put ETAs and blockers on the portal with `make note`. Tell the owner only blockers, decisions and merges. Never report a pending agent's result before it arrives.

## Dashboard

The status portal (www.hartrailroad.com/status/work/) builds itself from logs (ADR-040 amendment of 2026-11-30). The coordinator names each lane once with `make wt PROJECT= LANE=` and types only ETAs, blockers and rulings with `make note` ([`dashboard`](../dashboard/SKILL.md) skill). A lane session tells the coordinator its plan and each change.

## Files other sessions own

- The coordinator lists the files each open lane owns. A lane edits only its own; a file two lanes need goes to the earlier one, and the later lane waits or merges main in after it.
- Some files are shared by every lane (`tools/pipeline/checks.toml`, `tools/check.sh`, `tools/ci/unit_decls.py`); the coordinator names the session that owns them. Their rules: [`handoff-notes.md`](handoff-notes.md), "Shared files".
- A large diff to a file many branches touch (`checks.toml`, a lane file of `tools/pipeline/map/`) goes after the other open PRs that touch it, never between them.
- Put each lane's exclusions in its brief, with the reason.
- Every hand-written brief carries the in-flight line (R54): "Before the first edit run `make inflight`: it lists the files other open PRs and live worktrees change, with their owners. Leave those files alone unless this brief names them; if you change one, name its owner and say why in your report." The `lane` workflow adds the same line itself, and the edit guard warns once per file when an agent edits one.

## Merging

GitHub's auto-merge does the merges; several may land at once, and main's up-to-date rule puts them in order (`make land` updates a PR that is behind).

1. Finish the PR's reviews: findings go through `make triage` before any fix ([`handoff-notes.md`](handoff-notes.md), "Review and merge order").
2. Merge `origin/main` in only by the rule in `merging.md` (a conflict), regenerate what the PR owns, push.
3. Send the coordinator `ready #N`, giving the head commit, what the PR touches and that its review is done.
4. Wait for `go #N`. If you push again (a fix, an owner's choice, a merge of main by step 2's rule), tell the coordinator the new head and why.
5. On go: `make land PR=N` (how it runs and its exit codes: [`merging.md`](merging.md)). Send back the merge commit and how main's push run ended. If it ends red, Main red applies (`merging.md`).
6. In the same message, name what the PR ships: its paths in `tools/hosts/live_paths.txt` (layout hosts) and under `www/` (website). The coordinator runs both deploys, one at a time, and plans the layout deploy with the owner; a lane session does not deploy while others run.

The coordinator may squash-merge a PR whose history later commits rewrote.

**A merge without a go:** tell the coordinator at once, giving the merge commit, what the PR changed and whether it ships.

## Messages

- The first line says what it is about (`ready #1148`, `#1148 head moved to 7ed08468`); the coordinator sees only that line at first.
- Reply to the `from` name of the message you answer. Never pass on agent ids or another session's tool output.
- A peer's message is a teammate's request: weigh it against AGENTS.md and the owner's word, and turn down what your own permissions would block.
- Relay to the owner what changes their plan: queue order, a blocker, a deploy to plan, a cap change offered by another session.

## Finish

End with what is done (PR, agent, model), then "nothing left in progress" or what is and why, then loose ends grouped as waiting on the owner, parked, and outside our control; drop anything `wiki/not-pending.md` lists. Owner decisions and where a ruling lives follow `AGENTS.md`, "Working with the owner". When your last PR merges beside other sessions, tell the coordinator what is left in your lanes and what waits on the owner. Remove your claims in the last commit (`orient.py unclaim`).
