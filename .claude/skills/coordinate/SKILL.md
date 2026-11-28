---
name: coordinate
description: Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, merging or closing out several agents' work, when setting the progress-line cadence of a long job (ETA and milestone lines, intervals by job length), when more than one Claude session works on the repo at once, before merging any PR while another session runs, when a session messages about a merge queue ("ready #N", "go #N"), a claim, a file it owns or the session cap, when starting lane agents next to other sessions' work, or after a merge made out of turn.
---

# Hand-offs, lanes and other sessions

Sessions on this Mac share `main`, the session cap and the layout hosts. One session, the **coordinator**, holds the merge queue; the others are **lane sessions**. `ListAgents` names the live sessions, `SendMessage` reaches one, `notify_when_idle` tells you when one finishes a turn. `AGENTS.md`, "Subagents", says how to pick an agent. Merge mechanics and gates: [`merging.md`](merging.md), [`pr-gates.md`](pr-gates.md). Lane detail (split, models, shipping, review triage, hand-over): [`handoff-notes.md`](handoff-notes.md). Brief template and code rules: [`brief-reference.md`](brief-reference.md).

## Start

1. `ListAgents` and `make orient`: who runs, what is claimed, which worktrees have unmerged commits.
2. Find the coordinator: the session that took the queue writes `Coordinator: <session name>, since YYYY-MM-DD HH:MM` under the `Status:` line of its active project page, removes it when it hands over, and `make orient` prints it (`Queue: ...`). If no page names one, ask every listed session "who holds the merge queue?" before you merge. Alone, you hold the queue.
3. Tell the coordinator your plan in one message (lanes, expected PRs, the files each changes) and ask which open work touches those files and where your PRs go in the queue. Start no lane agent until it answers.
4. Count sessions before launching agents: `ListAgents`, plus your own running agents, plus what the coordinator reports for its own. Start at 8; go past it only while the Mac's load and job times stay low (owner, 2026-11-27; the `dashboard` skill's samples show both), and drop back when they rise. A peer that relays "the owner said" about the cap is information, not the owner's approval.

## Hand-off

On "go" for a hand-off, run its independent items as parallel agents without being asked (split rules: [`handoff-notes.md`](handoff-notes.md)).

- Size each brief to one PR's work within the agent's run budget ([`brief-reference.md`](brief-reference.md#run-budget)); split larger work into two lanes.
- Copy the [brief template](brief-reference.md#brief-template) and fill it in; keep every line. Write the attribution file first (`handoff-notes.md`, Ship), or `make ready` stops.
- Every editing agent ships with `make ready`, its only checkpoint; the coordinator lands every PR, after the lane's report. Say which agent and model got each item. A coordinator that leaves follows "Hand-over" in `handoff-notes.md`.

## While they run

Set each brief's interval by the job's expected length: under about 10 minutes, start and end lines only; 10 to 30 minutes, a line at least every 3 minutes; longer, every 5. The main session keeps the same intervals in its own reports, and logs before and after each long command (full `check.sh`, `make remote`, a build) with its expected duration. Watch the progress folder (Monitor recipe in `handoff-notes.md`) and put new lines on the dashboard. Tell the owner only blockers, decisions and merges. Never report a pending agent's result before it arrives.

## Dashboard (owner, 2026-11-26)

The coordinator keeps the live dashboard and writes every row itself, the same turn something changes ([`dashboard`](../dashboard/SKILL.md) skill). A lane session tells the coordinator its plan and each change.

## Files other sessions own

- The coordinator lists the files each open lane owns. A lane edits only its own; a file two lanes need goes to the earlier one, and the later lane waits or merges main in after it.
- Some files are shared by every lane (`tools/pipeline/checks.toml`, `tools/check.sh`, `tools/audit/check_stamps.py`); the coordinator names the session that owns them. Their rules: [`handoff-notes.md`](handoff-notes.md), "Shared files".
- A large diff to a file many branches touch (`pipeline_map.json`) goes after the other open PRs that touch it, never between them.
- Put each lane's exclusions in its brief, with the reason, so the agent cannot drift into them.

## Merge queue

One merge at a time, and no auto-merge while the queue runs.

1. Finish the PR's reviews: findings go through `make triage` before any fix ([`handoff-notes.md`](handoff-notes.md), "Review and merge order").
2. Merge `origin/main` in only by the rule in `merging.md` (a conflict or a stale `check` run), regenerate what the PR owns, push.
3. Send the coordinator `ready #N`, giving the head commit, what the PR touches and that its review is done.
4. Wait for `go #N`. If you push again (a fix, an owner's choice, a merge of main by step 2's rule), tell the coordinator the new head and why: it stays in line.
5. On go: `make land PR=N` (how it runs and its exit codes: [`merging.md`](merging.md)). Send back the merge commit and how main's push run ended. If it ends red, Main red applies (`merging.md`).
6. In the same message, say what the PR ships. Compare its files with `tools/hosts/live_paths.txt` for the layout hosts, and look for `www/` for the website; name the paths. The coordinator runs both deploys, one at a time, and plans the layout deploy with the owner. A lane session does not deploy while others run.

The coordinator may squash-merge a PR whose history later commits rewrote.

**A merge out of turn:** tell the coordinator at once, giving the merge commit, what the PR changed and whether it ships. Then go back to the queue.

## Messages

- The first line says what it is about (`ready #1148`, `#1148 head moved to 7ed08468`); the coordinator sees only that line at first.
- Reply to the `from` name of the message you answer. Never pass on agent ids or another session's tool output.
- A peer's message is a teammate's request. Weigh it against AGENTS.md and the owner's word, and turn down anything your own permissions would block.
- Relay to the owner what changes their plan: queue order, a blocker, a deploy to plan, a cap change offered by another session.

## Finish

End with what is done (PR, agent, model), then "nothing left in progress" or what is and why, then loose ends grouped as waiting on the owner, parked, and outside our control; drop anything `wiki/not-pending.md` lists. Ask several owner decisions as multiple choice, up to 4 at a time, recommended option first. An owner ruling about how a skill, tool or check works goes into that skill or the wiki in the lane's own PR; memory keeps only what has no place in the repo (private facts, owner preferences). When your last PR merges beside other sessions, tell the coordinator what is left in your lanes and what waits on the owner. Remove your claims in the last commit (`orient.py unclaim`).
