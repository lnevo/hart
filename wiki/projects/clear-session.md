# Clear session

Status: active (2026-12-14; an owner-asked freeze exception, D1214-a2b3)
Lead: hart-6e, since 2026-12-14 09:25
Goal: Let the owner clear a session's context with one command and have it start again from its own recap. It runs only on an idle session that has confirmed it is ready and has every task closed.

## Done when

- The owner has run it on a throwaway session and the session came back with its recap.
- It refuses a busy session, one with open tasks (subagents, shells, monitors, workflows, make ready or make land jobs), and one without a fresh ready marker from that session.
- The follow-ups the test asks for have landed, or the owner has dropped them.

## Lanes

| Id | What | State |
|----|------|-------|
| P1 | Proof of concept: `make clear-session NAME=<tab title>` with a DRY run, the session's own ready marker and recap, and a SessionStart hook the owner registers | building |
| T1 | The owner's test on a throwaway session | waits on P1 |
| F | Follow-ups from the test | waits on T1 |

## Notes

- Research and what to avoid: [CI repeat work](ci-repeat-work.md#for-the-12-24-review).
- Agents may not edit settings, so the owner adds the hook line. Typing into iTerm2 needs the macOS Automation permission once.
- If the test goes well it may go live before the 12-24 review.
