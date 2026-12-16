# API offload (2026-12-14)

Status: active (FP6, D1215-0a81; then the night sweep check of 2026-12-16; the cleaning phases start 2026-12-24)
Lead: api-offload lead, since 2026-12-15 17:07
Goal: Run the owner's requested and ongoing work on the owner's Anthropic API credits (promotional until 2027-01-08) through a private `claude-api-job` script, starting with cutting the time each PR waits. About $27 of the $100 cap is spent, and the first cleaning PRs have landed.

## Scope (owner, 21:05; supersedes 20:53 and 21:03)

- Offload work the owner asks for in the next two days, and work already under way: fix workers, and leads' background workers through the how-to below.
- No busy work and no sweeps run for their own sake. No scheduled or cron jobs.
- **Wednesday 2026-12-16, night:** once the day's work is done, decide whether to run sweeps, based on how much Max capacity the owner has left. A list of candidate quality jobs is kept for that check in `~/.cache/hart/api-jobs/joblist.md`.

## Decisions, 2026-12-14 21:57 to 2026-12-15 00:47 (these supersede the draft below)

- Start now, phased; freeze exceptions for P0 and P4 (D1214-e6f2). CodeQL: java-kotlin off (D1214-3cfa); done in GitHub settings on 12-15 00:50. It scanned one copied JMRI file (ADR-034) 222 times on 12-14: 281 runner-minutes and no waiting time.
- Idle check steps: the owner reviews them on the [check steps review page](https://claude.ai/artifact/4pZdoX1Bkq6BSyH6SkJQJZ) (D1214-5d17). The panels steps stay on every PR (D1214-53be). Nothing goes to nightly that guards the panel or a deploy: a break found the next day is hard to trace.
- P6 (overlapping tests) dropped; trim through P4 instead (D1214-5829).
- Path-gating: gate now, no shadow week (D1214-12a6, supersedes D1214-b88d). The always-run floor: guards, the report-cards and trim gates, every static step including all 17 panels steps and both approval fingerprints, mypy, ruff, public-text, the 38 ruling-enforcer test files, and CodeQL. Unknown paths run everything; a push to main runs everything; each gated run logs what it skipped.
- Deploy wait (D1214-1fbf, supersedes D1214-01b4 and D1214-fbe6): the Pi waits for main's push run; Windows (UAT) never waits; the website waits only when a deploy touches the deploy script or its gate, page or data builders, server config, or a new data feed. It lands before any gating PR.
- Schematic check: keep on PRs; narrow its fingerprint to what the drawings read, commit it beside the sheets (replaced only on republish), draw the level sheets in parallel, and name what broke (owner, 12-14 22:3x and 12-15 00:45; Fable's advice in `~/.cache/hart/api-jobs/adv-schematic.md`).
- SOQ: no longer updated; its check and R49 retired, the generator archived for a future AP certification (owner, 12-15 00:45).

### Waiting time saved (measured on 12-14's 48 code PRs, by an API job)

About 9.5 hours over the day (8 to 10.5): `make ready` without the Windows full suite (#2595) about 5.6 h; the CI test fixes (#2611, #2626, #2613, #2607) about 1.9 h; the crossing test (#2655) about 55 min; fewer reruns (#2625) about 30 min; a lighter `make ready` (#2628) about 27 min; deploy tests once (#2654) 0 to 20 min. Not landed: path-gating about 150 min a day. Still to confirm on real PRs (ci-repeat-work's 5-PR measure).

## Cleaning plan, 2026-12-24 to 2027-01-08 (draft; decided early, see above)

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

## Milestones

- P4 test fixes and the deploy wait merged | 2026-12-15 | done (#2654, #2655, #2662, #2663, #2665)
- Path-gating baseline (median green code PR check 368 s → 315 s after P4) | 2026-12-15 07:50 | done
- Path-gating phase 2: deploy and layout unit jobs | 2026-12-15 09:16 | done (#2678)
- Path-gating phase 3: factory audit and portal unit jobs | 2026-12-15 | closed, not worth it (#2685)
- Fingerprint rule R66 and helper; caches moved | 2026-12-15 11:30 | done (#2684, #2683, #2686, #2687)
- FP5: remove the panel-step skip and golden panels reuse (D1215-70c3) | 12-15 12:50 | done (#2690)
- FP6: golden stamp reuse and the tracer back; make panels still runs every step (D1215-0a81, reverses D1215-70c3) | 12-15 18:40 | done (#2699)
- FP9: golden runs on every PR that changes a panels input (D1215-c464) | 12-15 20:22 | done (#2707)
- FP11: golden stops rebuilding panels; G2, panel stamps and the tracer removed | 12-15 23:40 | done (#2710)
- Sweep check: run sweeps or not, by the owner's Max capacity left | Wed 2026-12-16 night | waiting
- Owner decides the cleaning plan (BO 2's standing go ends) | Thu 2026-12-17 19:00 | waiting
- Cleaning plan review: P2 list, B (P5) | 2026-12-24 | waiting
- API credit ends; cost recorded in the ledger | 2027-01-08 | waiting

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
| S | `claude-api-job` script | built (12-14), private; `--project`/`--lane` and `--cwd` (fix an open PR in its worktree) added |
| J1, F1–F4 | First audit and its fixes | merged: #2645, #2648, #2649, #2652 (12-14); F4 held back 24 done pages that code or tests name |
| P | Cleaning plan | decided (see Decisions) |
| P0 | Per-step check log, so local catches count (D1214-e6f2) | merged, #2653 (12-15) |
| P2 | Audit of the 72 check steps; owner review page | page published (12-14 22:08); waiting on the owner's answers |
| P4a | Deploy tests build their package once | merged, #2654 (12-15); about 52 s on the Mac, little waiting in CI |
| P4b | Crossing drawing test 171 s → 20 s | #2655, merged 12-15 (the submodule 403 was transient) |
| P4c | Drawing tests stop triggering on wiki and www/scripts (D1214-5829) | #2663 (12-15), landing. The review found files the drawing reads that never triggered it (every `AGENTS.md`, `.claude/commands`, `checks.toml`, every `.py` the map draws); with those added the tests run on 152 of the last 195 merged PRs, so the gate is now correct but saves no time. The run is cheap since #2655 (about 20 s) |
| SOQ | Retire the SOQ check and R49; archive the generator | #2658, merged 12-15. Its trim-measure run (the test count fell) found three things that were already wrong: `check_hand_tables`' repo test had no merge base in CI's detached tree (the test now passes `CHECK_BASE=HEAD` then), the guard test inherited `CHECK_BASE` (now hermetic), and the `ready_tools` warm-cache branch was covered only by chance (now has its own test). Nit: `www/behind/agents.html` still lists R49 |
| DW | Pi deploys wait for main's push run; website waits for 4 kinds of change (D1214-1fbf) | #2662, merged 12-15 after an Opus review: 3 verified fixes (re-check the operating flag after the wait, 4 builder rows, the new-feed folder rule); 1 finding wrong |
| SC | Schematic check: narrow committed fingerprint, parallel level sheets, clear failures | #2665, merged 12-15 after an Opus review: the script's hash is in the fingerprint; a dirty plugin submodule forces a draw |

| TM | trim-measure installs ruff | #2669 closed: ruff was not the cause (see SOQ) |
| PG2 | Path gate: the deploy and layout unit jobs skip when nothing they read changed (D1214-12a6) | #2678, merged 12-15 after an Opus review (1 fix: `tools/env/` read through bash). Saves about 78 job-seconds per code PR; it shortens the wall time only when the slowest shard shrinks. `factory/ci/path_gate.py` logs every skip in the plan job's summary |
| PG3 | Path gate for unit-guards and unit-portal | #2685 closed, not landed. The worker ran out of turns, and the Opus review found 4 false-skip gaps (unit-guards lacks RUNNER and the skills submodule; three wiring tests; four ready/land tests outside the floor). Measured over 94 code PRs: unit-guards would skip on 8 (about 30 s net per PR, since 53% of its files are floor), unit-portal on 0. A real gain needs unit-guards split by domain (12-24 review) |
| FP1 | `hartlib.core.fingerprint` and ruling R66 (commit a fingerprint only when it proves a published output; the rest are deletable caches) | #2684, merged 12-15 |
| FP4 | Dead `.cache/hart/check-stamps` deleted; `step-timings.tsv` rotates to 30 days; stamp savings measured (about 346 s in 3 weeks) | #2683, merged 12-15 |
| FP2 | Photo caches on the helper (web-jpeg goes cold once) | #2686, merged 12-15 |
| FP3 | UX, report-card and plan caches on the helper (they go cold once) | #2687, merged 12-15 11:26 |
| R49 | Drop the withdrawn R49 from the Agents page; the #2654 cache `mv` race (owner D1215-3697) | #2692, merged 12-15 13:20. #2658 was checked: it removed nothing the SOQ pages link to |
| CS1 | Check steps: drop the signal twin note; merge json-schemas, skill-triggers and token-contrast into their neighbours (owner D1215-c035; 5 and 6 declined) | #2696, merged 12-15 15:45; $1.81 on the API (job $1.10, Opus review $0.72: no important findings, 2 doc nits fixed) |
| FP6 | Golden G2's stamp reuse, the tracer and the inputs audit back; only the hand-rebuild skip and `--full` stay removed (owner D1215-0a81) | #2699, merged 12-15 18:40, $5.99: the restore passed the ratchets with no baseline raised (one factory ceiling row, 1,105 lines); panels and approval fingerprints unchanged; Opus review 0 important, 2 nits fixed |
| FP5 | Remove the panel-step skip and golden G2's panels reuse (owner D1215-70c3: "No to skip things") | #2690, merged 12-15 12:50: about 3,140 lines removed net; panels and approval fingerprints unchanged. The API job hit its $4 cap before its PR; the lead fixed four leftover `--full` uses (one was CI's cache-warm step, which would have stopped warming), ran a local Opus review (7 nits: stale text fixed, golden's wider panels rebuild and the end of the inputs audit accepted as intended) |

Out of scope: process-engineer's model (D1214-ba1c, done by another session).

## Queued for the next session

1. The Wednesday 12-16 night check on sweeps stands; the quality list is in `~/.cache/hart/api-jobs/joblist.md`.

## Hand-off (2026-12-15 14:35, api-offload lead)

Hand-off (2026-12-15 23:40): FP6 (#2699, $5.99), FP9 (#2707, $0.67), FP10 (#2708, $1.06) and FP11 (#2710, $2.52) are merged; FP7 and FP8 dropped. Golden now rebuilds only the site and document builds and the parked CTC folder, and reuses main's newest cached build; `make panels CHECK=1` is the panels check. G2, the panel stamps and the tracer are deleted, so the "Golden measured" bullets above are history. Not measured: golden's time per run after FP10 and FP11. No job is running and no PR is open. Leads run on Sonnet and stay thin (owner, 12-15 21:25). Next: the sweep check of 12-16 and the cleaning plan of 12-17.

Spend: $55.82 by the ledger before FP6 (CS1 added $1.81); FP6 added $5.99 (it runs about 2% low against the Console). FP5's job cost $3.91 and stopped at its $4 cap before its PR; the lead finished it locally (#2690), and R49 (#2692) was done locally too. Every lane is merged or closed (PG3 #2685 closed; its worktree and branch are removed). No job is running and no PR is open. Jobs, briefs and results are under `~/.cache/hart/api-jobs/`. Watch each PR with one `make land-wait` (desk rule, D1215-904a); launch jobs one at a time; keep an Opus worker's brief to one suite group. A worktree without the plugin submodule needs `SCHEMATIC_PLUGIN=<main checkout>/external/model-railroad-skills/plugins/schematic-maps` for `make ready`. Next: the queue above; the weekly usage resets Thursday, so new lanes wait for the desk's go.

## Golden measured (2026-12-15 19:20, after FP6)

- A docs-only PR builds nothing: golden.toml ignores `docs/**`, `wiki/**`, `.claude/**` and tests, so G2 has no part in it.
- G2's saving is 0 s today. On a one-file `factory/agent` change, panels still built (199 s): the schematic step is never stamped. Since #2665 (12-15 02:33), `publish_draft.py` runs `git status` in the plugin, and `status` is not in `traced_read.GIT_READ`. Fix: FP7.
- Corrected: wiring-deck fails only when golden runs under an interpreter without python-pptx (the 19:20 measure used Homebrew python3). make ready runs it under hart-python, where it passes and the base cache is reused (FP8 dropped).
- FP7 would have saved about 200 s per golden run, but FP9 runs golden only when a panels input changed, and then panels builds anyway; FP7 dropped (desk, 12-15 20:10).
- FP11 also removes G2, the panel stamps and the tracer (owner via the desk, 12-15 21:03): with no panels build in golden nothing reads them.

