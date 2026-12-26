# Desk hand-off

A hand-off names its successor: run `ListAgents`, ask the idle sessions, hand to the first that says yes, and send it the start-up. Ask the owner only when none answers. Send the text with `SendMessage` and `notify_when_idle`. The successor reads `~/.cache/hart/desk-state.md` first.

The desk clears itself with `make clear-self` at a milestone and takes its role back from its recap ([`clear-session.md`](../session-lifecycle/clear-session.md)); the Superintendent does the same. One hand-off at a time (lead, Superintendent, desk), and the old session stands down after the new one says it has read the state.
