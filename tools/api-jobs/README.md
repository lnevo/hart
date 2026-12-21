# api-jobs launcher

`claude-api-job` runs one headless `claude -p` job billed to the Anthropic API key, with a budget, a worktree, a log and a result file.

```sh
tools/api-jobs/claude-api-job --name audit1 --agent repo-auditor --prompt "Audit ..." --budget 5
tools/api-jobs/claude-api-job --name voice --prompt-file brief.md --max-turns 60 --budget 8
```

Options: `--model M`, `--max-turns N` (default 80), `--budget USD` (default 5), `--total-cap USD` (default 200, or `$API_JOBS_TOTAL_CAP`), `--permission-mode` (default auto), `--no-worktree` (run in the main checkout, read-only jobs only), `--cwd DIR` (an existing worktree), `--dry-run` (print the plan; no key read, no spend), `--project SLUG --lane ID [--what "one line"]` (tie the worktree and PR to a project lane), `--brief ID` (the launch log's brief id; default: the lane).

Before any job folder is made, the launcher checks the cap with `factory/agent/api_pace.py`. Today's real API spend comes from the launch log's end lines for the local calendar day. A launch is refused when that spend plus `--budget` would pass `--total-cap`, or pass today's budget, or take the balance under the $15 reserve before Wednesday 2027-01-20 12:00. Today's budget is $25 (`DAILY_CEILING` in `factory/agent/budget_forecast.py`), or the balance left less the reserve until Wednesday 2027-01-20 12:00 when that is smaller, and $0 from Wednesday 2027-01-20 19:00; the spend may come early in the month (owner, 2026-12-21). It is also refused when the balance reading in `~/.config/hart/api-balance.toml` is missing or more than 24 hours old. Each refusal is one line on stderr and one `pace` line in the launch log. `--dry-run` shows the verdict in the plan and refuses nothing.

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

There is one queue: `~/.cache/hart/api-jobs/queue/*.json`, one file per job, read in name order by `make api-pace` (`factory/agent/api_pace.py`). A file is a JSON object with `name`, `budget` (dollars, at most 50), `prompt_file` (an absolute path) and any of `agent`, `model`, `max_turns`, `project`, `lane`, `what`, `brief` (passed to this launcher), plus `after` (a list of PR numbers that must be merged, checked with `gh pr view`) and `hold` (true skips it); these two stay with the queue and are not passed to the launcher.

Each tick takes the first file that is not held and has every `after` PR merged; a file it cannot read holds the queue. It holds on the money rules above, while another job runs, and when `make capacity CAN=edit` says no; the capacity check runs last, only when everything else would launch. A job that waits for a PR holds the pace; jobs held by hand leave it idle. `TICK=1` (the desk's 30-minute brief) moves the file to `queue/launched/` and starts this launcher detached with its output discarded; it counts as launched only if the job is still running (or exited 0) after 3 seconds, otherwise the file goes back and the tick logs a hold. `make job-queue` is the old name of the same command (`LAUNCH=1` is `TICK=1`).

`factory/agent/api_pace.py --import-queue [TOML]` moves the rows of the old `~/.cache/hart/job-queue.toml` into the folder once: `cap` (default 2.5) becomes `budget`, `brief` becomes `prompt_file` (a relative one resolves in the main checkout, never a worktree), `agent`, `after` and `hold` carry over; names already in `~/.cache/hart/job-queue.log` or in the folder are skipped. Every row is checked as a queue file first, which is stricter than the old loader (`hold` must be true or false, `cap` at most 50), and a bad row writes nothing and is named. Afterwards the toml is renamed to `job-queue.toml.migrated`. The option goes alone, without `--tick`, `--usage` or `--balance`. Files sort by their number prefix, numbered files first.
