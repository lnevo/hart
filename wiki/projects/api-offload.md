# API offload (2026-12-14)

Status: active (owner's go 2026-12-14 20:37: private script, $50 total cap, repo-auditor first at $5)
Lead: api-offload lead, since 2026-12-14 20:39
Goal: Stretch the Max plan's usage until it resets on Thursday 2026-12-17 by running token-heavy work on the owner's Anthropic API credits through a private `claude-api-job` script, with no more than $50 spent in total. The stub is built and its first measured job, a repo-auditor pass, is running.

## Done when

- `claude-api-job` runs headless jobs billed to the API key, with a log, a result file and the total cap enforced.
- The first job's real cost is measured from its log and the Console, and the job list below has a cost and an order for each item.
- The jobs the owner approves have run by Thursday, and the ledger shows the total spent.

## Order (owner, 20:30 via the desk)

1. Build a minimal `claude-api-job` stub first.
2. From then on, run as much of this project's own work through it as possible (building, reviews, the job list), so the project spends API credits rather than Max usage.
3. No billed run without the owner's yes and a cap in the lead's session (given 20:37: $50 total, $5 for the first job).

## The script

- Private and gitignored (owner, 20:37): `private/api-jobs/claude-api-job`, so the process freeze does not apply.
- The key goes from the Keychain (generic password, service `anthropic-api-key`, account `$USER`) into the child's environment only. It never appears in argv, a file or a log, and log lines are scrubbed of it.
- Each job gets its own worktree (`make wt`), and the repo's hooks apply. The prompt goes on stdin.
- The `--max-turns` and `--max-budget-usd` flags set per-job limits. A ledger in `~/.cache/hart/api-jobs/ledger.tsv` refuses a job that would take the total past the cap.
- The job stops itself at start-up if the session reports any key source but `ANTHROPIC_API_KEY`, so it cannot fall back to Max usage.
- Output goes to `~/.cache/hart/api-jobs/<id>/`: `log.jsonl` (stream-json), `result.json` (status, cost, turns, model usage) and `result.md` (the final text).

## Lanes

| Id | What | State |
|----|------|-------|
| S | Minimal `claude-api-job` stub | built (12-14 20:38), private |
| J1 | First measured job: a repo-auditor pass, $5 cap | running (12-14 20:38), billed to the API key, model Sonnet 5.5 |
| L | The job list, with a cost and an order for each item, sent to the desk | after J1 |
| M | J1's cost from the log, checked against the Console | after J1 |

Out of scope: process-engineer's model, which the owner settled as Sonnet (D1214-ba1c, a freeze exception) and another session is changing.

## Hand-off (2026-12-14 20:45, api-offload lead)

The stub is built and J1 is running. Next: measure J1, then write the job list with costs and send it to the desk.
