# API offload (2026-12-14)

Status: active (owner's go 2026-12-14 20:37; cap raised to $100 at 20:47; scope settled 21:05)
Lead: api-offload lead, since 2026-12-14 20:39
Goal: Run the owner's requested and ongoing work on the owner's Anthropic API credits through a private `claude-api-job` script while Max usage runs low, until it resets on Thursday 2026-12-17, within $100. The script works for read-only and building jobs; about $3 is spent.

## Scope (owner, 21:05; supersedes 20:53 and 21:03)

- Offload work the owner asks for in the next two days, and work already under way: fix workers, and leads' background workers through the how-to below.
- No busy work and no sweeps run for their own sake. No scheduled or cron jobs.
- **Wednesday 2026-12-16, night:** once the day's work is done, decide whether to run sweeps, based on how much Max capacity the owner has left. A list of candidate quality jobs is kept for that check in `~/.cache/hart/api-jobs/joblist.md`.

## Cleaning plan, 2026-12-24 to 2027-01-08 (draft for the owner, Thu 2026-12-17 19:00)

Owner (21:29): the API credit is promotional until 2027-01-08. Spend it on the next cleaning phases of the code, starting with duplicate checks and CI that does no useful work. This is a plan only: nothing runs until the owner says go. The core of six phases costs about $11–16. The limits are the Mac and the owner's review, not money.


Drafted 2026-12-14 21:46 by an api-offload API job ($1.13) from the files and the GitHub history. Nothing has run.

### What was measured

- **`check` workflow:** 1,000 runs since 12-12 04:26 UTC: 863 passed, 123 cancelled (a newer push replaced them, or a guard cancelled them), 12 failed. The 12 failures: 5 in a shard's check.sh, 4 in the docs path's quick checks (all on one branch), 2 in the report-cards job and 1 in guards (on main).
- **Check steps (`trim_catches.py`, 60 days, 3,256 runs, 183 failed):** of the 71 steps in `factory/pipeline/checks.toml`, 20 caught at least one bad PR. Another 21 failed but caught nothing (they failed on main or on infrastructure). **51 never failed in CI**, including 16 `panels-*` steps.
- **The CI count only sees CI.** `make ready` and `make static` run the same steps before a push, and their logs (539 ready logs) have no failure line per step that a script can count. **Local catches: not measured.** So "never failed in CI" may only mean "always caught on the Mac first".
- **Jobs that run only on some PRs:** in 101 sampled green PR runs, `habits` and `trim-measure` ran 3 times and were skipped 98 times. They run only when a PR lowers the test count, so they are not waste.
- **Steps that never fail by design:** the signal-twin note (`check.yml:74`, `|| true`), the shard labels (continue-on-error) and `report-cards-warm` (continue-on-error). They are notes and cache fills, not checks. Whether anyone reads the twin note: not measured.
- **`dependabot-automerge`:** of 1,000 runs, 998 were skipped and 2 ran. A skipped run uses no minutes, so this is only clutter.
- **CodeQL (GitHub's default setup, no workflow file):** 4 analyses on every PR and every push (52 of the last 200 runs). `java-kotlin` takes 87 s to scan one file (`jmri/scripts/mqtt_overlay/MqttAdapter.java`) and `actions` takes 43 s. Alerts fixed so far: 8, all JavaScript or Python. 11 were dismissed (their rules were not read). 0 are open.
- **Rules with more than one enforcer (`wiki/rulings.toml`, 60 rows):** 9 rows have 2 or more enforcers that are not tests (R3–R6, R26, R27, R47, R54, R65). They are layered on purpose: a hook stops the act while it happens, and a check catches it on the PR. R2–R6 are safety rules. **None of them is a candidate.** R65 (the `report-card-points` step plus the report-cards gate) may overlap; not checked.
- **One script in two steps:** `jmri/build/schematic/check_approved.py` runs as both `panels-approved-desks` and `panels-approved-live`. Neither step has ever caught anything; I didn't read their arguments.
- **Guards run 3 times** (in make ready, in make land on the merged tree, and in CI). This stays: the owner kept all three under D (3 bad landings stopped out of 261).
- **Test overlap:** `~/.cache/hart/trim/t0/redundant.csv` lists 3,984 tests whose covered lines another test also covers. It was measured on 12-11, before repo-trim's cuts, so it is out of date. Covering the same lines is not the same as guarding the same behaviour.

### 1. Candidate phases, in order of value

Cost = turns × $0.012 (Sonnet), × 1.7 for Opus on guard changes, plus review and finding-verifiers at about $0.05 each.

| # | What | Evidence | Risk: what a test must still guard | Agent | Freeze | API cost |
|---|------|----------|-----------------------------------|-------|--------|----------|
| P0 | Log one line per check step (pass or fail, seconds) from make ready, make static and check.sh. Have `trim_catches.py` read these lines too, so local catches count. | 51 of 71 steps never failed in CI; local catches cannot be counted | None: it only logs. A test confirms the line is written. | process-engineer | Exception needed to run before 12-24 | 45 turns $0.54 + review $0.20 + verifiers $0.15 ≈ **$0.90** |
| P1 | Turn off CodeQL's `java-kotlin` analysis, which scans one file | 87 s on every run; 0 Java alerts ever | That file loses its scan. A Java change could get a lane that turns the scan back on. | Owner (a GitHub setting) | No (not in the repo) | **$0** |
| P2 | Read-only audit of the 51 steps that never failed and the 21 that failed but caught nothing, after about a week of P0 data. Sort each step: backed by a ruling (keep), repeated by a test or another step (merge), move to nightly, or delete. Include R65, `check_approved` and the twin note. | Catches cache; `checks.toml` | Read-only | repo-auditor + finding-verifier | No | 60 turns $0.72 + 15 verifiers $0.75 ≈ **$1.50** |
| P3 | Carry out what the owner approves from P2. Batch it into about 4 lanes by domain (the panels steps, the data steps, the site and portal steps, the factory steps). | P2's list | Each step keeps one enforcer. Every ruling enforcer keeps passing `check_rulings.py`. Deletions are the owner's call (R21). | tool-fixer (factory/audit, checks.toml); process-engineer for CI | No, after 12-24 | 4 × ($0.48 + $0.20 + $0.15) ≈ **$3.30**; any hook change ×1.7 |
| P4 | Repeated work in the tests: redo DS (about 65 deploy tests build the same package, 100–120 CI job-seconds per run) on Windows or CI. Split or cache the 190 s pipeline-map drawing test. | ci-repeat-work.md DS row and hand-off | The deploy-gate tests (R1) must still pass on the real package | tool-fixer | No, after 12-24 | 2 × $0.85, plus half again for a retry ≈ **$2.50** |
| P5 | B: PRs run the changed tests plus a core set; main, nightly and weekly runs get the full suite. Only if the owner approves B at 12-24. | ci-repeat-work.md, "For the 12-24 review"; 863 green full runs | A test the selector misses turns main red after the merge. Needs a main-red alarm and a weekly full run. | process-engineer on Opus, high review | Decided at 12-24 | 80 turns × $0.02 ≈ $1.63 + high review $0.60 + verifiers $0.30 ≈ **$2.60** |
| P6 | Remove overlapping tests by domain, using a fresh coverage and mutant run (heavy: Windows) | 3,984 rows from before repo-trim; not current | A test that only one test's mutant kills stays | tool-fixer | No | Audit $1 + 5 lanes × $0.85 ≈ **$5.30** (optional) |

### 2. Timeline

- **Before 12-24 (exception):** P0 only, so P2 has local catch data by about 12-22. The owner can make the P1 setting change any time. The P2 audit is read-only and could run 12-22 or 12-23, so its list is ready for the review.
- **12-24 review:** pick from the P2 list, decide B (P5), and decide P6.
- **Batch 1 (12-26 to 12-28, 2 jobs):** P4 DS, then the P4 drawing test. One P3 lane next to them.
- **Batch 2 (12-29 to 01-02, 2–3 jobs at a time on `make capacity`):** the rest of P3.
- **Batch 3 (01-03 to 01-06, 1 job):** P5 alone, because it changes what gates a merge. Then measure 5 code PRs.
- **01-07 to 01-08:** P6 if approved and there is room. Close, and record the cost in the ledger before the credit ends.

### 3. Cost against the credit

| | Cost |
|--|------|
| Core (P0–P5) | about $10.80 |
| With P6 | about $16.10 |
| Plus 50% for retries and the lead's turns | $16–24 |
| api-offload cap | $100, about $8 spent by 12-14, so **about $92 left** |
| Weekly API budget | $200; no week goes past about $15 |

Most of the credit stays unspent. The $0.012 per turn was measured on short jobs. A building job that runs make ready carries more context per turn, so the real cost could be up to 2× these figures and still fit easily.

### 4. Questions for the owner

1. **Run P0 (logging only) before 12-24 as a freeze exception?** A. Yes, so P2 has a week of local data (recommended). B. No, start everything on 12-24. C. Yes, and also run the P2 audit before the review.
2. **CodeQL:** A. Turn off `java-kotlin` only (recommended). B. Turn off `java-kotlin` and `actions`. C. Leave it as it is.
3. **A step that caught nothing in CI or locally in 60 days, with no ruling behind it:** A. Move it to nightly or weekly runs on main (recommended). B. Delete it. C. Keep it on PRs.
4. **B (PRs run only the changed tests):** A. Decide at 12-24, build in batch 3 (recommended). B. Drop it for this window.
5. **P6 test overlap:** A. Park it until after B, because B changes which tests run on PRs (recommended). B. Run it in this window.
6. **Spare credit:** A. Use Opus for every lane's review (about +$5) (recommended). B. Keep reviews at their usual level and leave the credit unspent.

### Not measured

- Checks caught by `make ready` or `make static` before a push (P0 fixes this).
- Why 5 of the 13 nightly runs since 12-08 were cancelled.
- The rules behind the 11 dismissed CodeQL alerts.
- The arguments of the two `check_approved` steps.
- Whether R65's two enforcers overlap.
- Whether anyone reads the twin note.

## Done when

- `claude-api-job` runs headless read-only and building jobs billed to the API key, with a log, a result file and the total cap enforced.
- Leads can launch a background worker through it in place of the Agent tool.
- The Wednesday-night check is made, and the ledger shows the total spent.
- The owner has decided the cleaning plan on Thursday 2026-12-17.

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
| F1 | Wiki fixes: repo trim off open work, ADR-007 notes ADR-044 (v1-2, v1-5) | merged, #2645 (12-14) |
| F2 | Delete `win_run.sh-e` (owner, 20:51); share `_names` and `_text` (v1-1, v1-6, v1-8) | #2649 (12-14), landing |
| F3 | One `esc()` for the no-JS portal builders (v1-7) | #2648 (12-14), landing |
| F4 | Move the 36 done project pages and the CSV to the archive (owner, 20:51; v1-3, v1-4); hold back any page that code or tests use | running (12-14 21:40) on the API; the first try rewrote code and tests and was undone |
| P | Cleaning plan for 12-24 to 2027-01-08 (owner, 21:29) | drafted (12-14 21:46, $1.13); the owner decides on Thu 12-17 19:00 |

Out of scope: process-engineer's model, which the owner settled as Sonnet (D1214-ba1c) and another session is changing.

## Hand-off (2026-12-14 21:50, api-offload lead)

F1 has merged. F2 and F3 are landing, and F4 is running on the API. The cleaning plan is drafted above for the owner's Thursday 19:00 discussion. Next: land F2 to F4, make the Wednesday-night check on sweeps, then bring the plan's questions to the owner on Thursday.
