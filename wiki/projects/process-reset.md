# Process reset (2026-12-04)

Status: active
Claimed: hart-f9

The owner, 2026-12-04: rules keep going unfollowed, there are too many of them, many are old or irrelevant, and the code base keeps growing. Goals: add a skill without a word budget, excellent code quality, the best agent experience, and a fast, efficient software factory. This page replaces the hand-off `.claude/progress/process-turns-rules-handoff.md` (from hart-1e) and takes a fresh look at it. The LCOS node re-plan waits on lanes P-L1 to P-L3.

## Owner's choices (2026-12-04)

- **The agent decides the process.** The owner judges results and is asked only about safety, live writes and new looks.
- **Prune `tools/audit/` by evidence:** delete a check that caught nothing real in about 60 days and guards no safety rule. Every deletion is listed in its PR with its catch count. This reverses the 2026-11-29 "not chosen" in [slim-down](slim-down.md).
- **GitHub enforces the merge order**, not our own queue. The repo is owned by a user, which GitHub's merge queue does not support, so the fallback is a branch rule that requires branches to be up to date, plus auto-merge.

## Principles

1. A rule a machine can check becomes a check or hook, and its prose is deleted. Prose stays only for judgment calls.
2. Context loads only when needed: `AGENTS.md` is a short index; detail lives in skills and folder `AGENTS.md` files, which load when their work starts. No word budget.
3. Every check has to justify itself with what it catches. A check that never fails is removed.
4. Agents run to completion and their work survives a stop.
5. Concurrency follows capacity, not a number in prose (owner, 2026-12-04: "the process needs to be flexible"). The cap of 3 was about load; light work can run 8 agents, and more compute may come. A capacity tool reports free slots from the cores, the load and the remote workers, and heavy jobs take a slot from it. Adding a machine raises the limit with no rule edit.

## Lanes

| Lane | What | Who |
|------|------|-----|
| P-L0 | This page; diagnosis (rule inventory, check evidence); target design with the advisor | hart-f9 |
| P-L1 | Hand-off items 1 to 3: turn limits, progress files that survive a stop, subagents commit their own work, `make land` waits out queued runners | tool-fixer (opus) |
| P-L2 | GitHub branch rule (up to date) and auto-merge; `make land` and the `coordinate` skill shrink to match | hart-f9 |
| P-L3 | Rules to code: each checkable rule in `AGENTS.md`, folder `AGENTS.md` files and skills becomes a check or hook; prose deleted; process budget removed | hart-f9 + tool-fixer |
| P-L4 | Audit prune by evidence | tool-fixer (opus) |
| P-L6 | Capacity tool: free agent and heavy-job slots from cores, load and remote workers; replaces the fixed session cap in `AGENTS.md`, `coordinate` and `triage.py` | tool-fixer (opus) |
| P-L5 | One quality bar enforced in CI on changed code (lint, types, tests) | tool-fixer (opus) |

## Done when

Every lane is merged with tests, `AGENTS.md` fits on one screen, no process budget check remains, and the owner has a short report with the before and after numbers.
