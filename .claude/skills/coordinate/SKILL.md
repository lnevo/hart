---
name: coordinate
description: Use when the owner says go, a job is split across agents, or work lands. Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, landing or closing out agents' work, when several sessions work on the repo, before landing a PR, or on an overlap with another session.
---

# Hand-offs, lanes and other sessions

Sessions on this Mac share `main`, its capacity and the layout hosts. Each project has one **lead** session: it stays slim. It plans with the owner, answers the owner's questions (decisions with the project's name first), launches background workers and lands their PRs with `make land`. Workers do all the building, reviews and measuring. The lead keeps the hand-off current on its page. There is no merge queue and no `ready #N` / `go #N`: GitHub orders the merges, and `make land` refuses while main is red, except a `Fixes main red` PR. The owner talks to each lead in its own window; no session relays between them. `ListAgents` names the live sessions and `SendMessage` reaches one. `AGENTS.md`, "Agents", says how to pick an agent. Merge mechanics and gates: [`merging.md`](merging.md). Lane detail: [`handoff-notes.md`](handoff-notes.md). Brief template and code rules: [`brief-reference.md`](brief-reference.md). Brief and context practices: [`lead-and-workers.md`](lead-and-workers.md).

## Start

1. `ListAgents` and `make orient`: who runs, who leads each project (`Leads:`), which worktrees have unmerged commits. `make inflight` names the files other lanes are changing (R6).
2. Find your project's lead: the `Leads:` line of `make orient` ([`handoff-notes.md`](handoff-notes.md), "Lead record"). If you start a project, you are its lead. A page with no lead is a warning from `make orient`: take it over with `make takeover`.
3. An overlap with another session's open work (`make orient`, `make inflight`): the earlier work goes first, and the later lane waits or merges main in after it. Message that session's lead only when the order is not clear.
4. Before launching a lane, `make capacity CAN=light` (or `edit`): the lead decides on its answer; running lanes go on. To wait for a free slot, see `handoff-notes.md`, "Capacity".
5. At 70% of the status line total, launch no new lanes and hand off now ([`handoff-notes.md`](handoff-notes.md), "Hand-over"; rungs: [`ladder.md`](../session-lifecycle/ladder.md)).

## Hand-off

On "go" for a hand-off, run its independent items as parallel agents without being asked (`handoff-notes.md`, "Split").

- Size each brief to one PR's work within the agent's run budget ([`brief-reference.md`](brief-reference.md#run-budget)); split larger work into two lanes.
- Copy the [brief template](brief-reference.md#brief-template) and fill it in; keep every line. Write the attribution file first (`handoff-notes.md`, Ship).
- Every editing agent ships with `make ready`, its only checkpoint; the lead lands its own PRs, after the lane's report. Say which agent and model got each item.
- Lane agents do not edit `wiki/projects/*.md`; they put what was built in the PR body, and the lead updates the lane's row when it lands the PR. A lead that leaves follows [`handoff-notes.md`](handoff-notes.md), "Hand-over".
- When the owner asks for it, or for a multi-lane project, run lanes with the saved `lane` workflow ([`handoff-notes.md`](handoff-notes.md), "Workflows"). One `lane` run per lane ([`one-off.md`](one-off.md)).
- One-off requests and PRs with no project: one worker builds the PR and the lead lands it, with a single read-only review only when `make land` asks for a `Reviewed: high` line; a project is suggested only when work batches ([`one-off.md`](one-off.md)).

## While they run

Say the plan and an ETA at the start, a line per milestone. Never report a pending agent's result before it arrives.

A lane starts with `make wt TOPIC=<topic>` and its PR body carries the `Lane:` line; a job that is stuck says so with `make blocked` ([`dashboard`](../dashboard/SKILL.md) skill). A lane session tells its lead its plan and each change.

## Files other sessions own

- The lead lists the files each of its open lanes owns, and `make inflight` shows other projects' files. A lane edits only its own; a file two lanes need goes to the earlier one, and the later lane waits or merges main in after it.
- `factory/pipeline/checks.toml`, `factory/check.sh` and `factory/ci/unit_decls.py` are shared by every lane, under the same rule. A lane edits its own steps in `checks.toml`, and the PR that carries a change also carries the move and its declaration, so they land together.
- What a lead owns: [`handoff-notes.md`](handoff-notes.md), "The lead". Questions to the owner: [`owner-decisions.md`](owner-decisions.md).
- Every hand-written brief carries the template's "In flight" line (R6, `make inflight` before the first edit). ([`brief-reference.md`](brief-reference.md), "In flight").

## Merging

Each lead lands its own PRs: [`merging.md`](merging.md), "Lead's landing" and "Waiting on a PR". A lane session that is not its project's lead hands its PR to the lead with the head commit and a finished review.

## Messages

The rules for a message's first line, replies, a peer's request and what to relay to the owner are in [`handoff-notes.md`](handoff-notes.md), "Messages".

## Finish

End with what is done (PR, agent, model), then what is still in progress, then the loose ends, in the order and groups of [`handoff-notes.md`](handoff-notes.md), "Finish". When your last PR merges beside other sessions, tell the owner what is left in your lanes and what waits on the owner.