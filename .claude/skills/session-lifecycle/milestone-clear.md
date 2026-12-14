# Milestone clears (owner D1214-7ad9, trial until the 12-24 review)

Every role clears its context at a milestone once context is at least 30%. A milestone means all four hold:

1. An event just happened: a PR landed, the last lane reported, a hand-off or desk state was written, a task ended, or a desk brief found no change.
2. Nothing of this session runs: no subagent, workflow, shell, Monitor, `make land` or `make ready`, or cron.
3. No owner question is open in this session, and every answer heard is recorded (`make answer`).
4. Nothing lives only in context: work is pushed or its worktree is named in the handover, and findings are filed.

Ceilings: the desk clears at 50% at its next idle moment. No idle sessions are kept (owner, 10:46): with every lead busy the desk waits for the next lead milestone, so 50% is soft then; it asks the owner for a session only when its context is critical. A lead keeps the 70% rule and clears itself when its lanes report; `make takeover` stays the fallback. A free session clears at task end.

Order: delete this session's crons (CronDelete: a cron survives /clear and fires into the new context, tested 10:40); write a handover that points to the state (the skill to load, the page or worktree, the exact CronCreate line to restore); `make clear-ready HANDOVER=<file> TASKS=closed`; one SendMessage to the desk, addressed by its name or `[ref]` from ListAgents (a tab title is not an address); the desk runs `make clear-session NAME=<title> DRY=1`, then without DRY. The desk itself is cleared by a lead ([`clear-session.md`](clear-session.md), "The desk").
