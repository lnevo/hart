# API offload (2026-12-14)

Status: active (owner's go 2026-12-14 20:37; cap raised to $100 at 20:47; scope settled 21:05)
Lead: api-offload lead, since 2026-12-14 20:39
Goal: Run the owner's requested and ongoing work on the owner's Anthropic API credits through a private `claude-api-job` script while Max usage runs low, until it resets on Thursday 2026-12-17, within $100. The script works for read-only and building jobs; about $3 is spent.

## Scope (owner, 21:05; supersedes 20:53 and 21:03)

- Offload work the owner asks for in the next two days, and work already under way: fix workers, and leads' background workers through the how-to below.
- No busy work and no sweeps run for their own sake. No scheduled or cron jobs.
- **Wednesday 2026-12-16, night:** once the day's work is done, decide whether to run sweeps, based on how much Max capacity the owner has left. A list of candidate quality jobs is kept for that check in `~/.cache/hart/api-jobs/joblist.md`.

## Done when

- `claude-api-job` runs headless read-only and building jobs billed to the API key, with a log, a result file and the total cap enforced.
- Leads can launch a background worker through it in place of the Agent tool.
- The Wednesday-night check is made, and the ledger shows the total spent.

## The script

- Private and gitignored (owner, 20:37): `private/api-jobs/claude-api-job`, so the process freeze does not apply.
- The key goes from the Keychain (generic password, service `anthropic-api-key`, account `$USER`) into the child's environment only. It never appears in argv, a file or a log, and log lines are scrubbed of it.
- Each job gets its own worktree on an `agent/claude/api-*` branch (`make wt`), and the repo's hooks apply. Read-only jobs can run in the main checkout with `--no-worktree`. The prompt goes on stdin.
- The `--max-turns` and `--max-budget-usd` flags set per-job limits. A ledger in `~/.cache/hart/api-jobs/ledger.tsv` refuses a job that would take the total past the cap ($100). The ledger checks only at start, so jobs started together can go past the cap by up to their combined budgets.
- The job stops itself at start-up if the session reports any key source but `ANTHROPIC_API_KEY`, so it cannot fall back to Max usage.
- Output goes to `~/.cache/hart/api-jobs/<id>/`: `log.jsonl` (stream-json), `result.json` (status, cost, turns, model usage) and `result.md` (the final text).

## How a lead offloads a worker

Write the worker's brief to a file, as you would for the Agent tool. It must stand alone: the job knows only the brief, the repo and its rules. A building brief ends with "ship with `make ready TITLE=... BODY_FILE=...` (Bash timeout 600000 ms); never land; final answer = the PR number". Then run, in the background:

```
/Users/lnevo/hart/private/api-jobs/claude-api-job --name <short-name> --agent <agent-type> \
  --budget <usd> --max-turns <n> --project <your-page> --lane <id> [--what "<one line>"] \
  --prompt-file <brief>
```

- Read the result from `~/.cache/hart/api-jobs/<id>/result.md`; the command's last line names it. Land the PR with `make land` as usual.
- Read-only workers (reviewers, verifiers, auditors) add `--no-worktree`, and leave out `--project` and `--lane`.
- Budgets measured on Sonnet: about $0.012 a turn. A verifier costs about $0.05, a docs fix $0.25, an audit $0.42.
- Check `make capacity CAN=light` first. The Mac is the limit, not the API rate.

## Measured (2026-12-14)

| Job | Agent | Turns | Cost |
|-----|-------|-------|------|
| J1, repo audit | repo-auditor | 36 | $0.42 |
| 9 finding verifiers | finding-verifier | 2–5 each | $0.04–0.07 each |
| Job briefs | general | 19 | $0.91 |
| F1, wiki fixes | docs-keeper | 18 | $0.23 |

## Lanes

| Id | What | State |
|----|------|-------|
| S | `claude-api-job` script | built (12-14 20:38), private; branch name fixed and project lanes added 21:08 |
| J1 | First measured job: a repo-auditor pass | done (12-14 20:44), $0.42; 9 findings, 7 confirmed and 2 plausible |
| F1 | Wiki fixes: repo trim off open work, ADR-007 notes ADR-044 (v1-2, v1-5) | #2645 (12-14) |
| F2 | Delete `win_run.sh-e` (owner, 20:51); share `_names` and `_text` (v1-1, v1-6, v1-8) | running |
| F3 | One `esc()` for the no-JS portal builders (v1-7) | queued after F2 |
| F4 | Move the 36 done project pages and the CSV to the archive (owner, 20:51; v1-3, v1-4); hold back any page that code or tests use | queued; the first try rewrote code and tests and was undone |

Out of scope: process-engineer's model, which the owner settled as Sonnet (D1214-ba1c) and another session is changing.

## Hand-off (2026-12-14 21:10, api-offload lead)

The script works for read-only jobs, and F1 shows the building path, with a project lane line in the PR body. F2 to F4 run one at a time. Next: land them, send the desk the how-to above, and make the Wednesday-night check.
