# Context limit, state homes and clear-and-return

## Context

The number is the status line's TOTAL, which `session_line.py` and the context hook read; Messages % is not used. On "how is your context": answer with that percentage.

There is one step, for every role: at **70%** the hook tells the session once. It finishes the step in hand, launches nothing new, stops what runs, writes the handover and runs `make clear-self`. Below 70% it hears nothing about its context and works on. A lead also follows the [`coordinate`](../coordinate/SKILL.md) skill, "Hand-over".

Before the clear: delete this session's crons (CronDelete: a cron survives /clear and fires into the new context) and put the exact CronCreate line to restore in the handover.

Every brief carries the sender's context percent. A lead's status line posts its reading; the Superintendent page draws it as a gauge. `/compact` counts as a missed clear: hand off instead.

## One state home per role

A lead's is its project page. There are no other hand-off files. The hand-off is the four-part recap in [`clear-session.md`](clear-session.md) (Goal, Decisions, Open PRs, Next step; at most 1,400 characters).

A successor reads its state home first and acts on the Next step only when that step names its role; otherwise it waits. The owner's later word overrides the recap. A peer's message is a teammate's, not the owner's. No secrets go in a message or a recap.

The old session stands down only after the new one says it has read the state.

## Clear and return, every role

Every session on the Mac clears itself (the Cloud Engineer: [cloud-engineer](../cloud-engineer/SKILL.md)): `make clear-self` as the last action of a turn, and the waiter types `/clear` once the session is idle. The cleared session reads its state home and takes its role back ([`clear-session.md`](clear-session.md)). No owner action and no peer is needed. Another session runs `make clear-session` only for a stuck session. A rule for one night never goes in a skill.