# Milestones (owner D1214-7ad9, trial until the 12-24 review)

The context ladder (30%, 50%, 70%) is in [`ladder.md`](ladder.md), "Context". A milestone means all four hold:

1. An event just happened: a PR landed, the last lane reported, a hand-off or desk state was written, a task ended, or a desk brief found no change.
2. Nothing of this session runs: no subagent, workflow, shell, Monitor, `make land` or `make ready`, or cron.
3. No owner question is open in this session, and every answer heard is recorded (`make answer`, or `make decided` for a chat decision).
4. Nothing lives only in context: work is pushed or its worktree is named in the handover, and findings are filed.

Order at a milestone: delete this session's crons (CronDelete: a cron survives /clear and fires into the new context); write a handover that points to the state home (the skill to load, the page or worktree, the exact CronCreate line to restore); then `make clear-self HANDOVER=<file> TASKS=closed` as the last tool call of the turn, and end the turn. The session clears itself once it is idle ([`clear-session.md`](clear-session.md)); no message to anyone is needed.
