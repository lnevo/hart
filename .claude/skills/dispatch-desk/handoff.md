# Desk hand-off

A hand-off names its successor: run `ListAgents`, ask the idle sessions, hand to the first that says yes, and send it the start-up. Ask the owner only when none answers. The successor reads `~/.cache/hart/desk-state.md` first.

The desk never clears itself: the Superintendent clears it, and it clears the Superintendent ([`clear-session.md`](../session-lifecycle/clear-session.md), "Who clears whom", D1214-8f14). One hand-off at a time (lead, Superintendent, desk), and the old session stands down after the new one says it has read the state.

