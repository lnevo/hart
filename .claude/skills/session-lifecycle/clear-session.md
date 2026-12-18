# Owner-triggered /clear with a recap (proof of concept)

Owner D1214-a2b3: the owner clears a session; the session confirms first, idle and with every task closed.

1. The session writes its handover (`## Goal`, `## Decisions` with ids, `## Open PRs` with `#N`, `## Next step`; an empty section says `none`; at most 1,400 characters, so the recap shows inline at session start), stops everything it runs, then runs `make clear-ready HANDOVER=<file> TASKS=closed`. TASKS=closed is its word for subagents and workflows, which nothing records.
2. Within 10 minutes the owner, or an idle helper session the owner provides (D1214-cad5), runs `make clear-session NAME=<tab title> DRY=1` from another tab, then again without DRY.
3. It types `/clear`, then Return as a second write, into that iTerm2 tab, and waits for the cleared line in the session events log; the SessionStart hook `worktree_sweep.py` gives the new session the handover. Once the recap is marked used and the input line is empty, it types `/rename <tab title>` (so the phone app shows the tab title again) and then `Continue from your recap before /clear.` the same way, so the cleared session goes on without waiting for a prompt.

It refuses on a busy session, an open shell, Monitor or land job, a stale or used marker, a changed handover, or text on the input line. Only the owner, the helper the owner names, or the role that clears it ("Who clears whom" below) runs `make clear-session`; it prints "cleared ... with the recap" when the new session has its handover.

## Who clears whom (D1214-8f14)

Every role clears and returns: the desk clears the leads, the Superintendent clears the desk, the desk clears the Superintendent. The session writes its handover with its role in `## Next step`, stops everything, runs `make clear-ready`, and sends one `SendMessage` to the clearing role. That role runs `make clear-session NAME=<tab title> DRY=1`, then without DRY, and checks for "with the recap". The cleared session reads its state home first and takes its role back.

With a free session instead, the role is handed to it first (Holder line for the desk, start-up message), and the old session stands down only after the new one says it has read the state.

The input check treats Claude Code's placeholder hint on the empty prompt line (`Try "..."`) as empty.
