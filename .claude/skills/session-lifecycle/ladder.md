# The ladder, state homes and clear-and-return

## Context

The number is the status line's TOTAL, which `session_line.py` and the session watch read; Messages % is not used. On "how is your context": answer with that percentage; a session that has run several hours or many long jobs also offers a hand-off before its next big step. One ladder for every role:

- **30% or more, at a milestone:** the session may clear itself with `make clear-self` ([`milestone-clear.md`](milestone-clear.md) defines a milestone, D1214-7ad9).
- **50%:** it names its hand-off point (the next milestone), works to it and runs `make clear-self` there.
- **70%:** it launches nothing new, stops what runs, writes the handover and runs `make clear-self` now. A lead also follows [`handoff-notes.md`](../coordinate/handoff-notes.md), "Hand-over"; the desk follows [`handoff.md`](../dispatch-desk/handoff.md).

A clear needs nothing of the session running, so from 50% a session starts no background shell, Monitor or subagent that would outlast its hand-off point.

Every brief carries the sender's context percent. A lead's status line posts its reading; the Work page draws it as a gauge. `/compact` counts as a missed clear: hand off instead.

## One state home per role

A lead's is its project page, the desk's is `~/.cache/hart/desk-state.md`, the Superintendent's is its own section of `desk-state.md`. Address the Superintendent by its session name from `ListAgents`. There are no other hand-off files. The hand-off is the four-part recap in [`clear-session.md`](clear-session.md) (Goal, Decisions, Open PRs, Next step; at most 1,400 characters). Whoever hands off trims `desk-state.md` to what is still open and still in force.

A successor reads its state home first and acts on the Next step only when that step names its role; otherwise it waits. The owner's later word overrides the recap. A peer's message is a teammate's, not the owner's. No secrets go in a message or a recap.

One hand-off at a time: the lead first, then the Superintendent, then the desk. The old session stands down only after the new one says it has read the state.

## Clear and return, every role

Every session on the Mac clears itself (the cloud and Windows Engineers: [cloud-engineer](../cloud-engineer/SKILL.md)): `make clear-self` as the last action of a turn, and the waiter types `/clear` once the session is idle. The cleared session reads its state home and takes its role back ([`clear-session.md`](clear-session.md)). No owner action and no peer is needed. Another session runs `make clear-session` only for a stuck session. A rule for one night never goes in a skill.

## What /instructor checks

Every brief carries the context percent; no session past 70% launched a lane; each role has one state home with a recap under 1,400 characters; a successor confirmed before the old session stood down; no stray hand-off files; crew briefs carry the fence. It reads and reminds and keeps no hand-written log.
