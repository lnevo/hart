# Owner-triggered /clear with a recap (proof of concept)

Owner D1214-a2b3: the owner clears a session; the session confirms first, idle and with every task closed.

1. The session writes its handover (`## Goal`, `## Decisions` with ids, `## Open PRs` with `#N`, `## Next step`), stops everything it runs, then runs `make clear-ready HANDOVER=<file> TASKS=closed`. TASKS=closed is its word for subagents and workflows, which nothing records.
2. Within 10 minutes the owner, or an idle helper session the owner provides (D1214-cad5), runs `make clear-session NAME=<tab title> DRY=1` from another tab, then again without DRY.
3. It types `/clear`, then Return as a second write, into that iTerm2 tab, and waits for the cleared line in the session events log; the SessionStart hook `worktree_sweep.py` gives the new session the handover.

It refuses on a busy session, an open shell, Monitor or land job, a stale or used marker, a changed handover, or text on the input line. Only the owner, the helper the owner names, or the desk's successor (dispatch-desk skill, Hand-off) runs `make clear-session`; it prints "cleared ... with the recap" when the new session has its handover.
