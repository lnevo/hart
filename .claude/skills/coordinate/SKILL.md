---
name: coordinate
description: Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, landing or closing out agents' work, when setting progress-line cadence, when several sessions work on the repo, before landing a PR, or on an overlap or claim with another session.
---

# Hand-offs, lanes and other sessions

Sessions on this Mac share `main`, its capacity and the layout hosts. Each project has one **lead** session: it briefs and launches its own lanes, lands its own PRs with `make land`, keeps its page and ETAs, and asks the owner its own decisions with the project's name first. There is no merge queue and no `ready #N` / `go #N`: GitHub orders the merges (R52), and `make land` refuses while main is red, except a `Fixes main red` PR. Owner requests may come through the Dispatch-only lead agent; reply to it, or ask the owner directly with your project's name first. The [`dispatch-desk`](../dispatch-desk/SKILL.md) skill covers that session. `ListAgents` names the live sessions and `SendMessage` reaches one. `AGENTS.md`, "Agents", says how to pick an agent. Merge mechanics and gates: [`merging.md`](merging.md), [`pr-gates.md`](pr-gates.md). Lane detail: [`handoff-notes.md`](handoff-notes.md). Brief template and code rules: [`brief-reference.md`](brief-reference.md).

## Start

1. `ListAgents` and `make orient`: who runs, who leads each project (`Leads:`), what is claimed, which worktrees have unmerged commits. `make inflight` names the files other lanes are changing (R54).
2. Find your project's lead: the `Lead:` line of its active page ([`handoff-notes.md`](handoff-notes.md), "Lead line"; an old `Coordinator:` line still reads). If you start a project, you are its lead. A page with no lead is a warning from `make orient`: take it over with `make takeover`.
3. An overlap with another session's open work (`make orient`, `make inflight`): the earlier work goes first, and the later lane waits or merges main in after it. Message that session's lead only when the order is not clear.
4. Before launching a lane, `make capacity CAN=light` (or `edit`) and wait for a go from Dispatch, even when a slot is free; running lanes go on. With no Dispatch session, launch on `make capacity` alone. To wait for a free slot, see `handoff-notes.md`, "Capacity".
5. Past about 70% of your context, tell Dispatch, launch no new lanes and keep your page's handoff current so a fresh session can run `make takeover` ([`handoff-notes.md`](handoff-notes.md), "Hand-over").

## Hand-off

On "go" for a hand-off, run its independent items as parallel agents without being asked (`handoff-notes.md`, "Split").

- Size each brief to one PR's work within the agent's run budget ([`brief-reference.md`](brief-reference.md#run-budget)); split larger work into two lanes.
- Copy the [brief template](brief-reference.md#brief-template) and fill it in; keep every line. Write the attribution file first (`handoff-notes.md`, Ship), or `make ready` stops.
- Every editing agent ships with `make ready`, its only checkpoint; the lead lands its own PRs, after the lane's report. Say which agent and model got each item.
- Lane agents do not edit `wiki/projects/*.md` (the edit guard refuses it); they put what was built in the PR body, and the lead updates the lane's row when it lands the PR. A lead that leaves follows [`handoff-notes.md`](handoff-notes.md), "Hand-over".
- When the owner has asked for workflows, run lanes with the saved `lane` workflow; report cards with `rescore` ([`handoff-notes.md`](handoff-notes.md), "Workflows"). One `lane` run per lane ([`one-off.md`](one-off.md)).
- One-off requests and PRs with no project: review them with `lane` as lane `U-<pr>`; a project is suggested only when work batches ([`one-off.md`](one-off.md)).

## While they run

Set each brief's interval by the job's expected length: under about 10 minutes, start and end lines only; 10 to 30 minutes, a line at least every 3 minutes; longer, every 5. The main session keeps the same intervals and logs around each long command. Watch the progress folder (Monitor recipe and logging: [`handoff-notes.md`](handoff-notes.md), "While they run"). Tell the owner only blockers, decisions and merges. Never report a pending agent's result before it arrives.

The lead names each lane once with `make wt PROJECT= LANE=` and types only ETAs, blockers and rulings with `make note` ([`dashboard`](../dashboard/SKILL.md) skill). A lane session tells its lead its plan and each change.

## Files other sessions own

- The lead lists the files each of its open lanes owns, and `make inflight` shows other projects' files. A lane edits only its own; a file two lanes need goes to the earlier one, and the later lane waits or merges main in after it.
- Some files are shared by every lane (`factory/pipeline/checks.toml`, `factory/check.sh`, `factory/ci/unit_decls.py`); claim one with `make claim FILE=<path>` before the edit and `make unclaim FILE=<path>` after it lands; a claim held by another live session stops yours and names it, and `make inflight` and the edit guard name the holder. Their rules: [`handoff-notes.md`](handoff-notes.md), "Shared files".
- A lead owns its project end to end: plan, lanes, reviews, landing and its own owner questions. The Dispatch desk owns only what projects share: slots, the order between projects, the order of PRs on the same files, and the owner's front door. Claims and the deploy lock are tools; the desk orders who waits, and never holds or grants one by hand.
- With no live desk (`make orient` prints `Desk: none`), leads go first-come on `make capacity`, shared files go by `make claim` and deploys by the deploy lock.
- A large diff to a file many branches touch (`checks.toml`, a lane file of `factory/pipeline/map/`) goes after the other open PRs that touch it, never between them.
- Every hand-written brief carries the template's "In flight" line (R54, `make inflight` before the first edit). ([`brief-reference.md`](brief-reference.md), "In flight").

## Merging

Each lead lands its own PRs; there is no queue, no `ready #N` and no `go #N`. Finish the PR's reviews first (`make triage`), then `make land PR=N`. The steps, the exit codes, Main red and what a PR ships are in [`merging.md`](merging.md), "Lead's landing". A lane session that is not its project's lead hands its PR back to the lead with the head commit and a finished review.

## Messages

The rules for a message's first line, replies, a peer's request and what to relay to the owner are in [`handoff-notes.md`](handoff-notes.md), "Messages".

## Finish

End with what is done (PR, agent, model), then what is still in progress, then the loose ends, in the order and groups of [`handoff-notes.md`](handoff-notes.md), "Finish". When your last PR merges beside other sessions, tell Dispatch (or the owner) what is left in your lanes and what waits on the owner. Remove your claims in the last commit (`orient.py unclaim`).
