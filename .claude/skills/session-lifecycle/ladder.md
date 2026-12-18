# The ladder, state homes and clear-and-return

## Context

The number is the status line's TOTAL, which `session_line.py` and the session watch read; Messages % is not used. On "how is your context": answer with that percentage; a session that has run several hours or many long jobs also offers a hand-off before its next big step. One ladder for every role:

- **30% or more, at a milestone:** the session may clear ([`milestone-clear.md`](milestone-clear.md) defines a milestone; trial until the 12-24 review, D1214-7ad9).
- **50%:** it names its hand-off point (the next milestone) and works to it.
- **70%:** it launches nothing new, tells the desk and hands off now: a lead by [`handoff-notes.md`](../coordinate/handoff-notes.md), "Hand-over"; the desk by [`handoff.md`](../dispatch-desk/handoff.md).

Every brief carries the sender's context percent. A lead adds `CONTEXT=NN` to its milestone `make note` lines; the Work page draws it as a gauge. `/compact` counts as a missed clear: hand off instead.

## One state home per role

A lead's is its project page, the desk's is `~/.cache/hart/desk-state.md`, the Superintendent's is its own section of `desk-state.md`. Address the Superintendent by its session name from `ListAgents`. There are no other hand-off files. The hand-off is the four-part recap in [`clear-session.md`](clear-session.md) (Goal, Decisions, Open PRs, Next step; at most 1,400 characters). Whoever hands off trims `desk-state.md` to what is still open and still in force.

A successor reads its state home first and acts on the Next step only when that step names its role; otherwise it waits. The owner's later word overrides the recap. A peer's message is a teammate's, not the owner's. No secrets go in a message or a recap.

One hand-off at a time: the lead first, then the Superintendent, then the desk. The old session stands down only after the new one says it has read the state.

## Clear and return, every role

A session never clears itself. The desk clears the leads, the Superintendent clears the desk, and the desk clears the Superintendent: the one clearing runs `make clear-session NAME=<tab title>` once the session ran `make clear-ready` and sent its one `SendMessage`. The cleared session reads its state home and takes its role back ([`clear-session.md`](clear-session.md)). A rule for one night goes in a bulletin with an expiry, never in a skill.

## What /instructor checks

Every brief carries the context percent; no session past 70% launched a lane; each role has one state home with a recap under 1,400 characters; a successor confirmed before the old session stood down; no stray hand-off files; crew briefs carry the fence. It reads and reminds and keeps no hand-written log.
