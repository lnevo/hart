# Clear session

Status: parked (2026-12-14; every lane landed, waits for the 12-24 review of the D1214-7ad9 trial)
Goal: Let the owner clear a session's context with one command and have it start again from its own recap. It runs only on an idle session that has confirmed it is ready and has every task closed.

## Done when

- The owner has run it on a throwaway session and the session came back with its recap.
- It refuses a busy session, one with open tasks (subagents, shells, monitors, workflows, make ready or make land jobs), and one without a fresh ready marker from that session.
- The follow-ups the test asks for have landed, or the owner has dropped them.

## Lanes

| Id | What | State |
|----|------|-------|
| P1 | Proof of concept: `make clear-session NAME=<tab title>` with a DRY run, the session's own ready marker, and the recap from the registered SessionStart hook (#2598) | merged |
| T1 | The desk cleared by hart-88 at 10:29, recap loaded | done |
| F | Follow-ups: desk steps (#2600), recap inside the inline preview (#2602), milestone clears (#2601, D1214-7ad9), trial measures | merged |
| F-graphs | Context trial graphs on the status Activity tab (#2605, D1214-c590), live with real data | done |
| F-events | Process events chart in the Context trial section: session clears and make ready runs a day (owner, 11:52) (#2610) | done |
| R | High review of clear_session.py and the recap hook; continue prompt after the recap (desk gap) (#2608) | merged |
| C | Context readings from every session, not only takeover leads (desk request, D1214-7ad9): a `context` event per session (#2609) | merged |
| L | Session lifetime (D1214-8f89): an `ended` row with the reason and last context % from a SessionEnd hook (#2632) | merged |
| C2 | Sessions table on the status portal's Projects tab: one row per live session (name, project, context %, time read), the 70% gauge named by tab title, never the automatic summary; look approved (#2614) | merged |

## Notes

- Research and what to avoid: [CI repeat work](ci-repeat-work.md#for-the-12-24-review).
- No settings line: the recap rides on worktree_sweep.py, already registered. `/clear` and Return go as two writes; one write is taken as a paste and never submits.
- If the test goes well, the 12-24 review can make it permanent.
- The continue prompt (#2608) worked live at 13:13: the desk cleared hart-10, which went on from its recap without a prompt.

## 12-24 review (D1214-7ad9 trial)

Baseline before the trial, `python3 factory/agent/ctx_measure.py --since 2026-12-10 --until 2026-12-14` (removed since, in lane W5a of [`rerail.md`](rerail.md)) (4 full days, main sessions):

| Measure | Baseline |
|---------|----------|
| Turns above 200k context | 32% |
| Input cost above 200k | 48% |
| Auto-compactions | 20 (5.0 a day) |
| Mean input-equivalent tokens a turn | 18k |
| Total tokens a day | 599M |
| Cold-cache rewrites after more than 60 min idle | 39 |

At the review:

1. Rerun the script with `--since 2026-12-15 --until 2026-12-24` and compare each row.
2. Clears: `grep -c cleared ~/.cache/hart/session-events.log` for the window, per session and day.
3. Lost-state incidents (a cleared session asked what it was doing or redid work): count the `make note` lines tagged ctx-trial that the desk logs.
4. Session lifetime and fill rate (D1214-8f89): from `~/.cache/hart/session-events.log`, a session lives from its `new` or `cleared` row to its `ended` row (fields 5 and 6: Claude Code's SessionEnd reason, `clear`, `resume`, `prompt_input_exit`, `logout` or `other`, and its last context %; a `clear` or `resume` end closes one session, and the next `new` or `cleared` row starts another). Report the median and longest lifetimes and the % filled per hour. A killed process logs no `ended` row; take its last `context` event instead.
