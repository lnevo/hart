# Desk hand-off

A hand-off names its successor: run `ListAgents`, ask the idle sessions, hand to the first that says yes, and send it the start-up. Ask the owner only when none answers. Write the text to a file, `make handoff-send TO=<successor> FROM=<you> FILE=<file>`, then `SendMessage` to the successor with `notify_when_idle`; its SessionStart hook (`handoff_start.py`) gives it the text and marks it read, and `make handoff-status TO=<successor>` shows read or waiting and whether the session is live. The successor reads `~/.cache/hart/desk-state.md` first.

The desk clears itself with `make clear-self` at a milestone and takes its role back from its recap ([`clear-session.md`](../session-lifecycle/clear-session.md)); the Superintendent does the same. One hand-off at a time (lead, Superintendent, desk), and the old session stands down after the new one says it has read the state.
