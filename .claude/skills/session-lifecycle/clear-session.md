# Owner-triggered /clear with a recap (proof of concept)

Owner D1214-a2b3: the owner clears a session; the session confirms first, idle and with every task closed.

1. The session writes its handover (`## Goal`, `## Decisions` with ids, `## Open PRs` with `#N`, `## Next step`), stops everything it runs, then runs `make clear-ready HANDOVER=<file> TASKS=closed`. TASKS=closed is its word for subagents and workflows, which nothing records.
2. Within 10 minutes the owner runs `make clear-session NAME=<tab title> DRY=1` from another tab, then again without DRY.
3. It types `/clear` into that iTerm2 tab; the SessionStart hook `clear_recap.py` gives the new session the handover.

It refuses on a busy session, an open shell, Monitor or land job, a stale or used marker, a changed handover, or text on the input line. Agents never run `make clear-session` against a real session.
