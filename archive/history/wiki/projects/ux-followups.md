# UX follow-ups (2026-12-07)

Status: done (2026-12-07)

Goal: Clears what [UX eight](../../../../wiki/projects/ux-eight.md) left: the seven review nits in the portal, notification and land code, and the two pages that show little with JS off. Weight is left out on the owner's word (2026-12-07).

UX eight closed with Website UX at 9.4 (#1867), every area at 8 or more by `make ux-measure`. Clarity is 9 because two pages fail its JS-off rule; the nits came from two `/code-review high` runs on #1858 and have not been verified.

## How this wave works

- Every nit goes to `finding-verifier` first (one launch per nit); only a CONFIRMED or PLAUSIBLE one is fixed. Each fix takes a test, and a failing test is compared against origin/main before it is called pre-existing.
- Site changes are invisible with JS on; `make ux-measure` before and after, and Layout, Mobile and Accessibility must not drop.
- Lanes run through the `lane` workflow; a page-only PR names no lane in its body.

## Lanes

| Lane | What | Agent |
|---|---|---|
| F-L1 (done) | Verify the seven nits below, one `finding-verifier` each, and record each verdict here | finding-verifier |
| F-L2 (done, #1872) | Fix the confirmed nits in one PR with a test each; `tools/agent/` and `tools/status/` take the high review | process-engineer |
| F-L3 (done, #1873, deployed) | JS-off copies of behind/wiring (a table of the zones and their devices) and library/pipeline-map (the seven lanes with their box counts and main outputs), written at build time; Clarity from 9 to 10 | site-builder |

## The seven nits

1. `tools/agent/owner_notify.py` (~258, `stale_reading`): `make notify DRY=1` writes the stale reading, so a later real check can count it as the second reading and notify the owner. **CONFIRMED**: `check` did not pass dry-run to `stale_reading`; fixed in #1872.
2. `tools/status/build.py` (~1362): `portal_notice` success lines go into the build's warnings list, so a healthy build reports a warning. **WRONG**: `after_build` returns nothing on a healthy build; a line appears only when the once-a-day notice fires. Not fixed.
3. `tools/status/close_rules.py` (~87, `next_batch`): adds days to a fixed-offset time, so the Dependabot batch ETA is an hour off across a clock change. **CONFIRMED**: shown time only, for a week each spring and autumn; fixed in #1872.
4. `tools/agent/land.py` (~610, `log_merge`): now runs before `watch_main` and catches only OSError, ValueError and ImportError; any other error ends the land after the merge and main's run is never read. **PLAUSIBLE**: no input found that raises another error; `log_merge` now catches any error (#1872).
5. `tools/agent/dependabot_batch.py` (~72): the `--log` append sits outside the try, so an unwritable events folder gives a traceback and exit 1, not 2. **CONFIRMED** (at ~147); fixed in #1872.
6. `tools/status/close_rules.py` (~14, `waits_on`): takes the first sentence on the page that says waits on, waiting for or blocked on, even about something else, and satisfies `no_waits`. **PLAUSIBLE**: no current page shows it; the search is now limited to the prose above the first heading (#1872).
7. `tools/status/close_rules.py` (~81): a paused page's dated Status note (`Status: paused (2026-12-05)`) becomes its waits line. **WRONG**: the Status note is the intended last fallback, pinned by a test. Not fixed.

## Report

Done 2026-12-07 by hart-0a. Of the seven nits, three were CONFIRMED, two PLAUSIBLE and two WRONG; the five real ones were fixed with a test each in #1872 (high review, no findings). #1873 put a zones-and-devices table on behind/wiring and a lanes table on library/pipeline-map, written at build time; deployed at 2c0171a8, and both pages read with JS off on the live site. `make ux-measure` on live: Clarity 9 to 10, Navigation, Layout, Mobile, Accessibility, Consistency and Links still 10, Weight 8 (left out). Website UX rescored 9.4 to 9.6 (#1875). Not checked: a real phone or screen reader; the new tables by eye beyond their text.

## Retro

- Verifying first paid: two of seven nits were wrong and two more could not be shown, so the fix PR stayed small.
- Subagents may not edit wiki/projects pages, so F-L2's brief to record the verdicts there could not be done; the coordinator writes the project page.
- The lane's before-and-after `make ux-measure` ran on a local server without gzip, so Weight read 2; measure on the live site after deploy.
- A rescore candidate for the content checklist turned up: the signals page says 177 routes where tables.xml and ai/control say 168 (`sml-pairs`, not yet in tools/agent/ux_content.toml).
