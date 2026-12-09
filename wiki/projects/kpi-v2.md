# Report cards v2: scored by script, no agent in the scoring (2026-12-08)

Status: proposal, waiting on the owner's decisions below (2026-12-08)

Goal: every report card scored by a script from counts and shares, with a record of how each score was made, so a rescore costs no agent time and two runs at one commit give the same number. Asked by the owner on 2026-12-08: "the goal is for the tests not to be heavy on token and AI usage. We need programmatic checks that are objective as well as having good checks and controls."

Built so far (this PR; `scores.json` is not changed):

- `tools/agent/report_cards_v2.py`, `tools/agent/report_cards_v2_measures.py`, the rubric `tools/agent/report_cards_v2.toml` and `tools/audit/tests/test_report_cards_v2.py`.
- `python3 tools/agent/report_cards_v2.py measure` takes about a minute and writes `~/.cache/hart/report-cards/v2-<commit>-<measures>.json` with every measure, every area score and a provenance line: commit, rubric hash and measures hash.

## How v2 scores

- Each measure maps to 0-10 through a fixed table in the rubric. A 10 is a target the repo can reach, not today's state, so a card can show slippage and room to improve.
- An area is the plain mean of its measures, and a card the plain mean of its areas. Nothing is rounded until it is shown.
- A measure that did not run leaves its card **incomplete**, with no score. In v1, an area that was not measured dropped out of the mean and lifted the card. An area is left out only when the rubric does not list it: data areas 6 and 7 are not in the rubric.
- Measures come in three kinds:
  - **Tree:** read from the files at one commit, so they can be repeated at any commit.
  - **Window:** the last 7 days from `gh` and the logs the tools already write (`friction.py`, `agent_outcomes.py`, `agent_launch_count.py`).
  - **Machine:** worktrees, memory and orient timing on this Mac, recorded as measured.
- The one area that still needs an agent is UX Content and value. Its answers would live in `tools/agent/ux_content_answers.csv`, and only a claim whose page or source changed would be looked up again.

## The grades, v1 against v2, at `2440108d` (2026-12-08)

| Card | v1 (current, mostly judged) | v2 (script) | What moves it in v2 |
|---|---|---|---|
| Project | A-, 9.2 | A-, 9.29 | Verification 8.64: 65% of graded files have a test (`tested_share`). Subagents 8.62: 4.4 turn-limit stops per 100 launches |
| Code | A, 9.41 | A, 9.50 | The same formula; the code is newer (grade point 3.799) |
| Data | A-, 9.1 | A, 9.33 | Drift 8.0: 8 of 10 kinds clean, and loco and car are not compared in repo mode. Two CSV masters have no sidecar (`devices_generated.csv`, `devices_field.csv`) |
| Website UX | A+, 9.6 (rounded from 9.556) | A, 9.57 | The eight measured areas as before (7 at 10, Weight 8). Content 8.1 from the 12-07 answers |
| Agent experience | A-, 9.0 | A-, 9.20 | Shipping and merging 8.91: 3.9 refused lands per 100, false block share 8%, 64% of findings confirmed. Root and folder `AGENTS.md` total 2,153 words |

Every v2 card ends at A- or A. Data and agent experience come out higher, because v1 held some areas down by judgment. Project and UX come out about the same.

## Backfill: v2 tree measures at the earlier rescore commits

Window and machine measures cannot be taken again for past days, so these use tree measures only.

| Commit (rescore) | Code | Data | Project tree areas | AX tree areas |
|---|---|---|---|---|
| `c948929a` (data, 11-27) | B, 8.38 | incomplete: no drift report yet | Org 7.18, AI 7.58 | Skills 7.85 |
| `75d10992a` (code, 11-27) | B, 8.37 | incomplete | Org 7.18, AI 7.58 | Skills 7.85 |
| `05b351e0` (12-07) | B+, 8.73 | incomplete | Org 8.03, AI 9.35 | Skills 9.19 |
| `600adf58` (data phase 2) | A, 9.40 | C+, 7.73 (drift 0: both kinds of the time unclean) | Org 9.02 | Skills 9.84 |
| `afa746da` (data phase 3) | A, 9.42 | A, 9.33 | Org 9.02 | Skills 9.84 |

The backfill matches the direction of v1 at every step, and it shows two places where v1's judgment was kinder than the measures. At `600adf58`, data scores C+ on drift alone, where v1 gave B+. On 11-27, organization scores 7.2, where v1 gave 8.5.

## Strategy: bringing the old measures in

1. **Code:** keep the series as it is. v2 uses the same formula, so there is no break.
2. **UX:** keep the eight measured areas (`ux_measure.py`, unchanged rubric). Move Content and value to the answers file. An agent checks only items whose page hash or source changed since their last answer, which is the only token cost left.
3. **Data, project and AX:** start a v2 series at the switch date. Keep the v1 points in `scores.json` with `"method": "v1"`, and draw them as the series before the switch. Slippage compares v2 only with v2. Backfilled tree points can go in as `"method": "v2-tree"` from 12-07, where every card is complete.
4. **Old judged areas:**
   - Data 6 (SQLite) and 7 (database) leave the card, as the owner ruled.
   - Project Workflow and Subagents, and AX Shipping and Housekeeping, now come from counts.
   - The memory, skill and guard-block reads by agents stop. Their lint measures (dead references, word counts, `maxTurns`) take over.
5. **Controls:**
   - `scores.json` keeps each v2 score's provenance, and the measures file is committed under `docs/report-cards/measures/`.
   - `report_cards_page.py check` scores the committed measures again with the rubric of the recorded hash, and fails on any difference. This closes the gap in ruling R57 for every card.
   - The run itself is repeatable: tree measures from a commit, window measures from a recorded date range.
6. **Cadence:**
   - The status portal's cron on the Mac runs v2 once a day; the window measures need this Mac's logs.
   - CI runs only the tree part, which needs no logs and no agent.
   - A monthly check, the only planned AI use, hand-grades 10 random files against the code grader and looks at a few UX pages on a real phone. Its findings change the rubric, never a score.

## What it does not yet do

- `tested_share` matches a test to a file by its stem, so a test named differently from its file is missed. The number is a floor.
- Machine measures are noisy: orient took 1.0 s in one run and 2.4 s in the next, and the worktree count changes by the hour. They are recorded as measured, not averaged over days.
- Drift reads the repo copies. The live mode (`make drift LIVE=1`) needs the Pi and a clear operating flag, so it stays out of the daily run.
- The UX areas at 10 stay at 10. A stricter measure (weight on arrival, axe incomplete counts) would need a new UX rubric, which `ux_rubric.toml` says is named in the rescore that uses it.
- No v2 score is in `scores.json`, and the portal shows v1.

## Owner decisions (2026-12-08)

- Rubric targets: as written.
- Drift: check loco and car live. The drift measure now takes `make drift LIVE=1 ALL=1` when the operating flag is clear, and the data card is incomplete while operating. The live run on 2026-12-08: loco clean (DecoderPro and Operations Pro 17 of 17; the STS side holds no locos and is not a gap), car not clean, with 4 cars in the live STS that are not in the master (CO377700, COST1, COW86, MOW0017). The other 8 kinds are clean, so drift is 9 of 10.
- Backfill: none. v2 starts at the switch; v1 keeps its history as scored.
- Switch: done on 2026-12-08 (local date). `report_cards_v2.py record` appended the first v2 points: project 9.305, data 9.528, UX 9.57, agent experience 9.381 (code 9.500 equals that day's last score, so no point). Measures and rubric are kept under `docs/report-cards/`, and `report_cards_page.py check` recomputes every v2 point. The rescore steps in the dashboard skill now run v2.
- Project and data history: stored unrounded (#1977), as Website UX already is (#1973).
- Website UX: scored with rubric ux-2 from 2026-12-09; every earlier UX point is scaled by 0.9478 (ux-2 card 9.070 over ux-1 card 9.570 of one run) and marked `scaled` in `scores.json`.
- Privacy and security: a seventh project area (the process reset placed security and supply chain on this card). It counts open Dependabot and secret-scanning alerts, workflow actions not pinned to a commit hash, and whether `check_public_text.py` (private name, personal email, document authors) and `test_private_hosts.py` (LAN addresses, R26) pass. It scored 9.7 at the first measure (2 open high alerts, both protobuf), which takes the project card from 9.305 to about 9.36. It counts from the next rescore; the rubric hash changes, and points already stored keep their own kept rubric.
- The 4 STS cars: already in the car master. Drift counts them as extra because it skips MOW cars on the STS side, while the seed sends them by `mow_equipment`. That fix is open: [data-phase3](data-phase3.md), Left for later.

## Decisions asked on 2026-12-08

1. Switch: (a) switch now, v1 kept as the earlier series (recommended); (b) run both for one rescore and compare; (c) keep v1.
2. Targets in `report_cards_v2.toml`: (a) as written (recommended); (b) stricter, so today lands nearer B+; (c) name the ones to change.
3. Drift kinds that repo mode does not compare (loco, car): (a) count them as not clean, as now (recommended); (b) leave them out until the live run.
4. Backfill: (a) add the `v2-tree` points from 12-07 (recommended); (b) start v2 at the switch with no history.
