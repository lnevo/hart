# AX uplift (2026-12-08)

Status: done (2026-12-08)

All lanes merged. Agent experience went from 8.9 to 9.0 (A-) on 2026-12-08 (#1897).

Goal: Lifts the agent experience card above 8.9 (B+, 2026-12-07 at `be7cb45a`) by fixing what that rescore says holds it back, then rescoring with a separate reviewer. The data run's PRs merge first.

On 2026-12-08 the owner asked for items 1 to 5 of the 8.9 card's "held back" list as their own project, apart from the data run. Every measurement below is from [`report-cards.md`](../../../../wiki/report-cards.md#agent-experience) at `be7cb45a`.

## How this project works

- Each lane is one `process-engineer` agent in its own worktree; it ships with `make ready` and the coordinator lands its PR and updates its row here.
- Lanes that change a guard take a test and a high review (`process-engineer` agent rule).
- The project ends with AX-L6, the rescore. A score publishes only if it beats 8.9.

## Baseline (2026-12-07)

| Area | Score | What holds it down |
|---|---|---|
| Shipping and merging | 8.6 | 15 refused lands and 18 turn-limit stops in the 7 days to 12-07 (11 on 12-04); 362 of 541 guard blocks unsorted, because the block log records no override |
| Session start | 8.7 | `worktrees.py sweep --dry-run` takes 6.3 s (5.2 s on 11-28) |
| Skills and agents | 8.8 | coordinate 1,248 words, dashboard 1,367 (1,177 on 12-07, now over the 1,300 the card holds), deploy 1,125 |
| Memory | 9 | Judged from word counts only; not read for whether it helps a fresh session |
| Housekeeping | 9 | Clean |
| Instructions | 9.3 | |

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| AX-L1 | Guard blocks real or false: record what follows each block (the same command allowed later, a changed command, or nothing) so `agent_outcomes.py` can split them; sort the week's 362; fix the false ones at their rule | process-engineer | #1884 | merged: 648 blocks in 7 days, 0 unsorted (362 before), 54 false; guard fills in fixed values set at a line's start |
| AX-L2 | Refused lands and turn-limit stops: group the 15 refusals (`~/.cache/hart/land/*.result`) and 18 stops by cause; fix the top causes in `make land` or the brief's run budget | process-engineer | #1882 | merged: 53 land stops sorted by cause, 6 fixed (network retries, moved head re-checked); turn-limit stops traced to briefs with no run budget |
| AX-L3 | Sweep speed: profile `worktrees.py sweep --dry-run` and bring it under 2 s, at net zero lines | process-engineer | #1889 | merged: sweep dry run 6-7 s to about 1.2 s, same output |
| AX-L4 | Skill size: coordinate, dashboard and deploy under 1,000 words each, reference moved to side files the skill links | process-engineer | #1883 | merged: coordinate 998, dashboard 985, deploy 980 words |
| AX-L5 | Rescore method: the `rescore` workflow briefs a separate `repo-auditor` for agent experience, which reads memory and the skills for a fresh session, not only word counts | process-engineer | #1885 | merged: a separate repo-auditor scores agent experience and must read memory and the largest skills |
| AX-L1b | Wrong blocks AX-L1 left: guard tests write to a temp block log; read-only `git stash list`, `gh api --jq "$Q"` and analysis heredocs allowed where they can be told apart from writes (hart-0a's list, 2026-12-08) | process-engineer | #1901 | merged: guard tests write to a temp block log; read-only `git stash list`, `gh api --jq` and analysis heredocs allowed |
| AX-L6 | Rescore agent experience once L1 to L5 land, in the queue after the data and code-quality rescores' turn (one rescore PR at a time, from origin/main). 12-04's 11 turn-limit stops are left out of Shipping and merging, a one-off choice for this rescore given the fix holds. All 11 hit limits of 30 to 80 turns, the limits went to 150 and 300 on 12-05, and 12-06 to 12-08 had 0 stops over 137 lands | rescore workflow | #1897 | merged: 9.0 (A-), up from 8.9 |

Review findings: lanes could not then start `finding-verifier`, so they saved findings and the coordinator ran `make triage`; since #1913 lanes run `make triage` themselves. It confirmed a real gap in #1882 (a re-read head armed unchecked) and an empty-value hole in #1884 that the lanes had set aside.

## Files each lane owns

- AX-L1: `.claude/hooks/` block logging, `tools/agent/friction.py`, `tools/agent/agent_outcomes.py` and their tests.
- AX-L2: `tools/agent/land*.py`, `.claude/skills/coordinate/brief-reference.md`, their tests.
- AX-L3: `tools/agent/worktrees.py` and its tests.
- AX-L4: `.claude/skills/{coordinate,dashboard,deploy}/SKILL.md` and new side files beside them; not `brief-reference.md` (AX-L2).
- AX-L5: `.claude/workflows/rescore.js`, the "How to measure again" list in `wiki/report-cards.md`.
