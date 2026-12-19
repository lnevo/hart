# Factory features

Status: active (2026-12-18)
Lead: Dispatcher desk, since 2026-12-19 08:50
Goal: Builds the owner-approved features that make the agent factory run better, taken from the suggested-features proposals. Each is built on Claude Code's own features, and lanes L2, L8, L10 and L3 have merged.

Owner: the owner. There is no separate lead: the Dispatcher desk runs the lanes. The owner approved proposals 1, 2, 3, 5, 6, 8, 9 and 10 from `~/Documents/Railroad org/jobs/suggested-features/PROPOSALS.md` and skipped 4 and 7. Budget is about $10 in all; the owner's yes covers lanes L5 and L6 going over $2. Lane ids are the proposal numbers.

## Rules for every lane

- Build on Claude Code's own features instead of custom plumbing.
- First, the lane's process-engineer confirms with the `claude-code-guide` agent that each feature it needs exists in this Claude Code version.
- Each PR body says which Claude Code features it uses.
- A change to a guard or a hook gets a high review.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| L2 | Landing queue ([detail](#l2)) | process-engineer | | #2777 | Merged |
| L8 | Review-round limit ([detail](#l8)) | process-engineer | | #2775 | Merged |
| L10 | After-merge steps ([detail](#l10)) | process-engineer | L2, L8 | #2786 | Merged |
| L1 | Context monitor ([detail](#l1)) | process-engineer | L10, check-pool PR | | Running (released by the owner 08:52) |
| L9 | Hand-off ([detail](#l9)) | process-engineer | L10, check-pool PR | | Running (released by the owner 08:52) |
| L3 | Decisions inbox: owed list and owner inbox ([detail](#l3)) | process-engineer | L1, L9 | #2786 | Merged |
| L5 | Desk state ([detail](#l5)) | process-engineer | L1, L9 | #2795 | Running (PR open) |
| L6 | Queue launcher ([detail](#l6)) | process-engineer | L1, L9 | | Queued; joins the api-jobs batch after #2794 lands |

The lead takeover merged in #2785.

L1, L9, L5 and L6 also wait for the check-pool PR to land. L6 needs its capacity fix.

## L2

- Monitor on `~/.cache/hart/land/` and `gh event listen` for checks.
- PushNotification when a PR is stuck over 15 minutes.

## L8

- Count review rounds inside the lane Workflow script.
- At round 3, AskUserQuestion to the owner.

## L10

- `gh event listen` for merge events, or Monitor on the land logs.
- The list of after-merge steps shows in the SessionStart bulletin.

## L1

- The status line context data is written per session by a hook.
- A SessionStart hook shows the gauge.
- PushNotification when the forecast crosses 60%.
- A PreCompact or Stop hook drafts the recap.
- One set of thresholds: fix `session_watch` against the session-lifecycle ladder.

## L9

- SendMessage with notify_when_idle for the hand-off.
- A SessionStart hook on the successor marks the hand-off read.
- ListAgents shows who is live.

## L3

- SessionStart bulletin of items waiting on the owner.
- AskUserQuestion, recommended option first.
- PushNotification.

## L5

- The desk state is regenerated and injected by a SessionStart hook.
- ListAgents gives the live sessions.

## L6

- A desk tick through CronCreate, ScheduleWakeup or `/schedule`.
- Background agents start behind a `make capacity` gate.
- Needs the check-pool capacity fix landed first.

## Handoff (2026-12-18)

Set up by the Dispatcher desk. L2 and L8 run first, then L10, then L1 and L9, then L3, L5 and L6. Close the page when all lanes have landed.
