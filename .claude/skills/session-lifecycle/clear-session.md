# /clear with a recap: each session clears itself

A session clears itself; it needs neither the owner nor a peer.

1. The session writes its handover (`## Goal`, `## Decisions` with ids, `## Open PRs` with `#N`, `## Next step`; an empty section says `none`; at most 1,400 characters, so the recap shows inline at session start; each file it names by path must be there and, outside `wiki/`, at most 100,000 bytes) and stops everything it runs.
2. As the **last action of the turn** it runs `make clear-self HANDOVER=<file> TASKS=closed`. TASKS=closed is its word for subagents and workflows, which nothing records. The command runs the `make clear-ready` checks, writes the ready marker and starts a detached waiter. Then the session ends its turn with no more tool calls: the PreToolUse hook `context_gauge.py` spends the marker at any later tool call, and says so in one line. Once the waiter has typed `/clear`, a tool call no longer spends it, so a `/clear` queued behind a running turn keeps its recap. That holds for 12 minutes from `make clear-self` (the recap's own limit); after that the marker is dead and tool calls say nothing. A `/clear` left unsent on the input line never runs: clear the line, and the session runs `make clear-self` again.
3. The waiter waits until the session's registry status has been idle for two polls in a row. It then reruns every check: the marker, no open shell or job, and an empty input line. It types `/clear`, then Return as a second write, into the session's own iTerm2 tab and waits for the cleared line in the session events log. The SessionStart hook `worktree_sweep.py` gives the new session the handover. The waiter then types `/rename <tab title>` and `Continue from your recap before /clear.`, so the cleared session goes on without a prompt.

The waiter types nothing, logs why and leaves the session alone when:
- the session does not go idle within 2 minutes (the turn went on after `make clear-self`, so the handover is out of date);
- the session ran a tool call after `make clear-self` (the marker is spent; the handover misses that work);
- the session goes idle and then busy again (a new prompt or message came);
- a check still fails 20 seconds after the session went idle (an open shell, Monitor or `make land-wait`, a used or changed marker, or text on the input line);
- another clear runs.

Its log is `~/.cache/hart/clear/<pid>-self.log`. After a refusal the session runs `make clear-self` again at its next quiet point. `DRY=1` writes the marker and starts no waiter.

## Fallback: a stuck session

When a session cannot run `make clear-self` (it is wedged, or its waiter keeps giving up), another session clears it. The stuck session runs `make clear-ready HANDOVER=<file> TASKS=closed` if it can. Within 10 minutes any idle session runs `make clear-session NAME=<tab title> DRY=1`, then the same without DRY, and checks for "with the recap". The checks are the waiter's.

The cleared session reads its state home first and takes its role back. The input check treats Claude Code's placeholder hint on the empty prompt line (`Try "..."`) as empty.
