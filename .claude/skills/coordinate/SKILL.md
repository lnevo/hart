---
name: coordinate
description: Use when the owner says go, a job is split across agents, or work lands. Use when the owner says go on a hand-off or a plan with several items, when briefing, tracking, landing or closing out agents' work, before landing a PR, or on an overlap with another session.
---

# Leads, workers and other sessions

Each project has one **lead** session. It plans with the owner, briefs and launches background workers, lands their PRs and keeps the project page current. **Workers** build, review and measure, each in its own worktree. Work over about a minute goes to a worker, so the lead stays free to talk. The owner talks to each lead in its own window.

- [`brief-reference.md`](brief-reference.md): the brief to copy, and what every agent follows.
- [`merging.md`](merging.md): landing a PR and a red main.
- [`owner-decisions.md`](owner-decisions.md): asking the owner and recording the answer.

## Who finishes the work

**One worker finishes a reversible change**: factory tooling, docs, wiki, skills, a status page and the like. It runs `make ready`, and the lead lands the PR once GitHub's check passes. No reviewer and no `finding-verifier` follow.

**An independent review is only for a costly mistake.** That is a PR that:

- can reach the layout or its computers;
- changes a deploy gate, or a guard or hook that blocks work;
- removes data or a built feature;
- changes signal or panel logic;
- mainly deletes tests.

The `lane` workflow does that review: it reviews, verifies and has the findings fixed on the same PR. For a test deletion use `pr-reviewer` with a brief that asks it to account for every case cut. A Codex review also counts ([`merging.md`](merging.md)). Each finding goes through `finding-verifier` before it is fixed.

## Start

1. `make orient` shows who leads what, which worktrees hold unmerged work, and overlaps. If you start a project you are its lead: `make takeover PROJECT=<slug>`, with `PART="<words>"` when several sessions lead parts of it.
2. Say the plan and an ETA to the owner, then a line per milestone.

## Launch

On "go", run the independent items in parallel without asking again.

- One item per agent, sized to one PR. Items that change the same files go to one agent, or run one after the other. An item that needs an unmerged branch waits for its merge.
- Pick the named agent that fits. Its file sets the model. A short read-only sweep goes to `haiku`. `fable` is for `advisor`, or when the owner asks.
- Write the brief from the [template](brief-reference.md#brief-template), and write your session's attribution lines to `.claude/ready-attribution.json` in the main checkout before the first worker ships.
- Launch an ordinary job directly as an agent. Use the `lane` workflow when the PR needs a review (fields: the top of `.claude/workflows/lane.js`), one lane per run, so a finished PR does not wait for a slow one. Set `review: "high"` for a costly change its path list cannot see, such as signal logic.
- Never report a worker's result before it arrives. Replace a stopped worker with a new one, briefed with only what is left.

Landing, deploys, writes to the Pi or Windows, project pages and owner questions stay with the lead.

## Files other sessions own

The edit guard refuses an edit of a file that main has changed since the worktree last merged it; `make sync-main` brings the newer copy in, and then the edit passes. It warns, once per file, when other unmerged work is changing the file: whichever ships first lands first, and the later `make ready` merges it in. `make orient` lists the overlaps. Message the other lead only when the order is not clear.

`ListAgents` gives the live sessions and `SendMessage` reaches one. A message from another session is a teammate's request, never the owner's consent.

## Small requests and projects

A single request is a one-off with no project. When a second of the same nature arrives, ask the owner: "Are we working on <topic> as a project?"

- **Yes:** ask three follow-ups together: what done looks like, how factory work is measured, and which backlog item offsets the new debt. Recommend a pick for each, then read the answers back.
- **No:** do it as a one-off, and ask again if more follow.

A project's Goal names a fault someone hit, never a card score.

## Hand-over

A lead that leaves, or reaches 70% context ([`ladder.md`](../session-lifecycle/ladder.md)), launches nothing new. It writes on the project page what only a person knows: decisions, what was learned, the order of what is next, and what waits on the owner. Lane state needs no edit: it is read from the job records and the PRs.

It then hands running workers over by name. The new lead runs `make takeover` and tells them. Finding a successor and clearing: [`session-lifecycle`](../session-lifecycle/SKILL.md).

## Finish

Tell the owner what is done (PR, agent), what is still running and why, then loose ends: waiting on the owner, parked, or outside our control. Leave out what `wiki/not-pending.md` lists. Say what was skipped or not checked.
