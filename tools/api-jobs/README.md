# api-jobs launcher

`claude-api-job` runs one headless `claude -p` job billed to the Anthropic API key, with a budget, a worktree, a log and a result file.

```sh
tools/api-jobs/claude-api-job --name audit1 --agent repo-auditor --prompt "Audit ..." --budget 5
tools/api-jobs/claude-api-job --name voice --prompt-file brief.md --max-turns 60 --budget 8
```

Options: `--model M`, `--max-turns N` (default 80), `--budget USD` (default 5), `--total-cap USD` (default 200, or `$API_JOBS_TOTAL_CAP`), `--permission-mode` (default auto), `--no-worktree` (run in the main checkout, read-only jobs only), `--cwd DIR` (an existing worktree), `--dry-run` (print the plan; no key read, no spend), `--project SLUG --lane ID [--what "one line"]` (tie the worktree and PR to a project lane), `--brief ID` (the launch log's brief id; default: the lane).

Before any job folder is made, the launcher checks the cap with `factory/agent/api_pace.py`. Today's real API spend comes from the launch log's end lines for the local calendar day. A launch is refused when that spend plus `--budget` would pass `--total-cap`, or pass today's budget, or take the balance under the $15 reserve before Thursday 12:00. Today's budget is the balance left, less the reserve until Thursday 12:00, divided by the days to Thursday 2026-12-24 19:00 (budget-controls L4). It is also refused when the balance reading in `~/.config/hart/api-balance.toml` is missing or more than 24 hours old. Each refusal is one line on stderr and one `pace` line in the launch log. `--dry-run` shows the verdict in the plan and refuses nothing.

## Moved from private/

This launcher was `private/api-jobs/claude-api-job` (gitignored). It now lives here with the same name and options: change `$H/private/api-jobs/claude-api-job` to `$H/tools/api-jobs/claude-api-job` in any script that calls it. Nothing in this folder holds a key.

## The key

The launcher reads the key from `~/.config/hart/anthropic-api-key` when that file exists. The file must be a plain file owned by you with mode 600; any other mode is refused. With no such file it reads the macOS Keychain (generic password, service `anthropic-api-key`, account `$USER`). The key goes into the child's environment and nowhere else: not a file, not argv, and the log lines are scrubbed of it.

## Files

| File | What |
|------|------|
| `~/.cache/hart/api-jobs/<id>/log.jsonl` | the stream-json events |
| `~/.cache/hart/api-jobs/<id>/result.json` | status, cost, turns, final text |
| `~/.cache/hart/api-jobs/ledger.tsv` | one line per job, for the total cap |

When a job ends the launcher runs `factory/agent/launch_log.py end --result <id>/result.json --pool api --cap <budget> [--brief <id>]`, so the real spend lands in the launch log. A failure there is printed and does not change the job's exit status.

## Queue

`make job-queue` (`factory/agent/job_queue.py`) reads `~/.cache/hart/job-queue.toml`: rows `[[job]]` with `name`, `agent`, `brief` (a prompt file), `cap` (a positive number, default 2.5, passed as `--budget`), `after` (a list of PR numbers that must be merged) and `hold`. It takes the first row that is not held or already in `~/.cache/hart/job-queue.log` and has every prerequisite merged. When `make capacity CAN=edit` says go it prints the command for this launcher; `LAUNCH=1` starts it detached with its output discarded and logs it only if the job is still running (or exited 0) after 3 seconds; a missing brief or a job that fails at once is not logged and is tried again on the next tick. Nothing runs by itself: the desk tick calls `make job-queue LAUNCH=1`.
