# Budget controls

Status: done (2026-12-19)
Goal: Show which pool each job draws from and what it really spent. Keep the plan and the API balance on the owner's targets to the credit's expiry, 2027-01-20 19:00.

Owner: the owner approved lanes L1 to L5 on 2026-12-19 at 00:52. Each lane is built on the plan with Agent subagents.

## Pools and targets

- **Plan.** Interactive sessions and the agents they start. Pace about 12% a day at most; keep 20% or more at the end. Only the owner can read the plan %.
- **API.** Only the api-jobs launcher, or anything else that calls the API directly. The balance was $61.91 at 00:44 on 2026-12-19. The promotional credit is $200, granted on the 21st of each month; it expires a month later with no rollover. Use it all by 2027-01-20 19:00, with a $15 reserve until 2027-01-20 12:00. The budget is the balance left divided by the days left, so unspent days roll forward. The dates move by hand at each renewal.

## Rules for every lane

- A change to a guard or the launcher gets `/code-review high`.
- Private-guard PR2 moves the api-jobs launcher. L1 and L2 must not overlap it.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| L1 | Pool tag at launch ([detail](#l1)) | process-engineer |  | #2794 | Merged |
| L2 | Real API spend ([detail](#l2)) | process-engineer | L1 | #2803 | Merged |
| L3 | Plan % from the statusline ([detail](#l3)) | process-engineer | L2 | #2808 | Merged |
| L4 | Pace guard ([detail](#l4)) | process-engineer | L1, L2 | #2811 | Merged |
| L5 | Forecast ([detail](#l5)) | process-engineer | L1 | #2806 | Merged |

## L1

- Every launch writes the pool, the cap and the brief id to one launch log.
- `make orient` and the GM page show totals by pool.

## L2

- The launcher writes the real tokens and dollars to the same log when a job ends.
- It flags any overrun above 25% of the cap.

## L3

Re-specified by the owner on 2026-12-19 at 10:33: no check-in question, no typed percentage.

- The statusline already receives `rate_limits.five_hour` and `rate_limits.seven_day` (used percentage and reset time) from Claude Code. On every refresh `statusline_context.py` saves both, with the time seen and the session, to `~/.cache/hart/statusline/plan-usage.json` (private, not published).
- `make usage` prints the 5-hour and weekly use, their resets, how long ago they were seen, and the pace line: 12% a day from the week start (the reset minus 7 days, taken from the weekly reset the statusline reports), capped at 80% so 20% is kept. It says "stale" when the reading is older than 30 minutes or no session has reported.
- The Dispatcher runs `make usage` instead of asking the owner. No `/usage` scraping, no new API calls. Plan pool only.

## L4

- The desk tick compares the API balance with the target line.
- Under the line it holds new api-jobs. Over the line it launches the next queued one.

## L5

- A budget forecast built on the launch log.
- This is proposal 4 of the factory-features page, left out earlier and now approved.
- `make budget-forecast` (and two lines in `make orient`) show the API spend rate against the daily budget, the projected balance at the USE_ALL_BY time or the day it runs out, a reserve warning, and the plan pool by launch counts and caps only. `BALANCE=` and `AT=` rebase it on a new balance reading.
