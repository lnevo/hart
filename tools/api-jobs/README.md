# api-jobs launcher

`claude-api-job` runs one headless `claude -p` job billed to the Anthropic API key, with a budget, a worktree, a log and a result file.

```sh
tools/api-jobs/claude-api-job --name audit1 --agent repo-auditor --prompt "Audit ..." --budget 5
tools/api-jobs/claude-api-job --name voice --prompt-file brief.md --max-turns 60 --budget 8
```

Options: `--model M`, `--max-turns N` (default 80), `--budget USD` (default 5), `--total-cap USD` (default 200, or `$API_JOBS_TOTAL_CAP`), `--permission-mode` (default auto), `--no-worktree` (run in the main checkout, read-only jobs only), `--cwd DIR` (an existing worktree), `--dry-run` (print the plan; no key read, no spend), `--project SLUG --lane ID [--what "one line"]` (tie the worktree and PR to a project lane), `--brief ID` (the launch log's brief id; default: the lane).

Before any job folder is made, the launcher checks the cap with `factory/agent/api_pace.py`. Today's real API spend comes from the launch log's end lines for the local calendar day. A launch is refused when that spend plus `--budget` would pass `--total-cap`, or pass today's budget, or take the balance under the $15 reserve before Wednesday 2027-01-20 12:00. Today's budget is $25 (`DAILY_CEILING` in `factory/agent/budget_forecast.py`), or the balance left less the reserve until Wednesday 2027-01-20 12:00 when that is smaller, and $0 from Wednesday 2027-01-20 19:00; the spend may come early in the month. The balance left is the reading in `~/.config/hart/api-balance.toml` less what the launcher spent since; a job with no known spend counts at its full cap. It is also refused when there is no reading, when the reading is not valid or is dated ahead of now, when the balance left is at or under the reserve, and when the launch log cannot be read. A reading over 7 days old blocks nothing: the lines say so and name `make api-pace BALANCE=<dollars>`, and the owner gets one reminder per old reading. Each refusal is one line on stderr and one `pace` line in the launch log. `--dry-run` shows the verdict in the plan and refuses nothing.

## Codex and Grok: `crew-job`

Use `crew-job` for a one-shot question or review of more than about a minute that suits the Codex or Grok (Cursor) subscription. It runs in the foreground, so start it as a background command and the calling window is told when it exits.

```sh
tools/api-jobs/crew-job --name review-x --crew codex --brief /path/to/brief.txt
```

`--crew` is `codex` or `grok`; `--model` replaces the default model. The job runs read-only in `~/Documents/Railroad org/jobs/<name>/`, which holds `brief.txt`, `result.md` and `run.log`; copy any files the brief needs into that folder first. A name that already ran is refused. The last lines printed are the result's path, `done` or `FAILED` with the reason, and the exit status (0 only for a result that is not empty). The start goes in the launch log under `codex` or `grok`.

The brief is sent to an outside service: no secrets, private hosts or addresses. Read-only stops writes, not reads, so the brief's first line says what the crew may read ([`brief-reference.md`](../../.claude/skills/coordinate/brief-reference.md), "Outside crew").

## Moved from private/

This launcher was `private/api-jobs/claude-api-job` (gitignored). It now lives here with the same name and options: change `$H/private/api-jobs/claude-api-job` to `$H/tools/api-jobs/claude-api-job` in any script that calls it. Nothing in this folder holds a key.

## The key

The launcher reads the key from `~/.config/hart/anthropic-api-key` when that file exists. The file must be a plain file owned by you with mode 600; any other mode is refused. With no such file it reads the macOS Keychain (generic password, service `anthropic-api-key`, account `$USER`). The key goes into the child's environment and nowhere else: not a file, not argv, and the log lines are scrubbed of it.

## Files

| File | What |
|------|------|
| `~/.cache/hart/api-jobs/<id>/log.jsonl` | the stream-json events |
| `~/.cache/hart/api-jobs/<id>/result.json` | status, cost, turns, final text |
| `~/.cache/hart/api-jobs/ledger.tsv` | one line per job, read only by the portal's api_spend (the total cap reads the launch log) |

When a job ends the launcher runs `factory/agent/launch_log.py end --result <id>/result.json --pool api --cap <budget> [--brief <id>]`, so the real spend lands in the launch log. A failure there is printed and does not change the job's exit status.

## Which runner: `runner: cloud | windows | mac | api`

Every job carries one line, `runner: cloud`, `runner: windows`, `runner: mac` or `runner: api`, written by the lead that orders it, who chooses the runner. Pick the first that fits, in this order:

1. **cloud**: the job needs only the repo, Linux and the GitHub REST API (read-only work, measurements, proposals, draft PRs). It runs on the plan, not the credit. At most 3 cloud sessions at once (guidance only; no code checks it).
2. **windows**: the Windows box's WSL, for anything the Mac can run except landing and deploys. It needs no reserved capacity. While the operating flag is set, a `windows` job waits; it does not move to the API.
3. **mac**: the job touches the owner's machines (JMRI, Pi and Windows hosts, landing and deploys, secrets, the Mac-only logs).
4. **api**: neither fits (unattended or long, or both others are busy). Only this runner spends credit.

If a cloud, windows or mac job is not picked up in 4 hours, the poster relabels it one step down and says so in the brief. No code routes jobs.

## Queue

The queue is for `runner: api` jobs only: `~/.cache/hart/api-jobs/queue/*.json`, one file per job, read in name order by `make api-pace` (`factory/agent/api_pace.py`). A file is a JSON object with `name`, `runner` (`"api"`), `budget` (dollars, at most 50), `prompt_file` (an absolute path) and any of `agent`, `model`, `max_turns`, `project`, `lane`, `what`, `brief` (passed to this launcher), plus `after` (a list of PR numbers that must be merged, checked with `gh pr view`) and `hold` (true skips it); `runner`, `after` and `hold` stay with the queue and are not passed to the launcher.

Each tick takes the first file that is ready. It skips, and names in the brief, a file that is held, waits for a PR, cannot be read, has no `runner` line, or has another runner; then it tries the next. `make api-pace HOLD=<name>` sets `hold` in the named file and `RELEASE=<name>` clears it.

Whether the first ready file starts depends on the money rules above, on fewer than 2 jobs running (at most 2 at once; a hand launch is held to the same count), and on `make capacity CAN=edit` saying go; the capacity check runs last, only when everything else would launch. A missing balance reading, one dated ahead, or a launch log that cannot be read holds every job and is the one thing to fix; the hold line says so. `TICK=1` (the desk's 30-minute brief) moves the file to `queue/launched/` and starts this launcher detached with its output discarded; it counts as launched only if the job is still running (or exited 0) after 3 seconds, otherwise the file goes back and the tick logs a hold.
