# UX follow-ups (2026-12-07)

Status: active
Coordinator: hart-0a, since 2026-12-07 22:20

Goal: Clears what [UX eight](ux-eight.md) left: the seven review nits in the portal, notification and land code, and the two pages that show little with JS off. Weight is left out on the owner's word (2026-12-07).

UX eight closed with Website UX at 9.4 (#1867), every area at 8 or more by `make ux-measure`. Clarity is 9 because two pages fail its JS-off rule; the nits came from two `/code-review high` runs on #1858 and have not been verified.

## How this wave works

- Every nit goes to `finding-verifier` first (one launch per nit); only a CONFIRMED or PLAUSIBLE one is fixed. Each fix takes a test, and a failing test is compared against origin/main before it is called pre-existing.
- Site changes are invisible with JS on; `make ux-measure` before and after, and Layout, Mobile and Accessibility must not drop.
- Lanes run through the `lane` workflow; a page-only PR names no lane in its body.

## Lanes

| Lane | What | Agent |
|---|---|---|
| F-L1 | Verify the seven nits below, one `finding-verifier` each, and record each verdict here | finding-verifier |
| F-L2 | Fix the confirmed nits in one PR with a test each; `tools/agent/` and `tools/status/` take the high review | process-engineer |
| F-L3 | JS-off copies of behind/wiring (a table of the zones and their devices) and library/pipeline-map (the seven lanes with their box counts and main outputs), written at build time; Clarity from 9 to 10 | site-builder |

## The seven nits

1. `tools/agent/owner_notify.py` (~258, `stale_reading`): `make notify DRY=1` writes the stale reading, so a later real check can count it as the second reading and notify the owner.
2. `tools/status/build.py` (~1362): `portal_notice` success lines go into the build's warnings list, so a healthy build reports a warning.
3. `tools/status/close_rules.py` (~87, `next_batch`): adds days to a fixed-offset time, so the Dependabot batch ETA is an hour off across a clock change.
4. `tools/agent/land.py` (~610, `log_merge`): now runs before `watch_main` and catches only OSError, ValueError and ImportError; any other error ends the land after the merge and main's run is never read.
5. `tools/agent/dependabot_batch.py` (~72): the `--log` append sits outside the try, so an unwritable events folder gives a traceback and exit 1, not 2.
6. `tools/status/close_rules.py` (~14, `waits_on`): takes the first sentence on the page that says waits on, waiting for or blocked on, even about something else, and satisfies `no_waits`.
7. `tools/status/close_rules.py` (~81): a paused page's dated Status note (`Status: paused (2026-12-05)`) becomes its waits line.

## Next

1. A session runs `make takeover PROJECT=ux-followups`.
2. F-L1 and F-L3 in parallel; F-L2 once F-L1's verdicts are in.
3. Deploy F-L3, show the two pages with JS off on the live site, `make ux-measure`, then rescore UX (publishes only above 9.4).
4. `make close-project PROJECT=ux-followups`, the retro and a short report here.
