# AI dispatcher

Status: paused (2026-12-08: practice paused after the first live run; the next build is under Next build, picked back up when the owner is ready)
Goal: A dispatcher on the desk radio that answers crews by itself: it hears a call, plans the route on the staging level, grants authority as far toward the destination as the track allows and says which switches it would line. It reads the layout over MQTT and sends nothing.

Opened 2026-12-08 from [plan F](../../archive/history/wiki/projects/future-directions.md#f-an-ai-dispatcher-on-the-frs-radios). It shares the desk radio cable and its audio settings with the [remote dispatcher](remote-dispatch.md); only one of the two runs at a time.

## How it works

`tools/hosts/mac/dispatcher/` (`dispatcher.sh setup | run | dry-run`, its own venv):

- **Hears:** the cable's input, a call ends after 1.2 s of quiet; Whisper large-v3-turbo (mlx) stays loaded, with the crew codes and track names as its prompt. About 1.5 s from end of call to reply.
- **Understands** (`understand.py`): crew code (fuzzy, so "NPL" is NVL), place after at/on/in, destination after the last to/onto, direction from eastbound or "head east". A call with no place uses the crew's last report.
- **Routes** (`route_table.py`, `plan.py`): legal moves come from the Staging Level panel in `tables.xml`, with JMRI's rule for which legs of each crossover join. The planner finds the cheapest path; a yard switch (one in no control point) costs far more, so trains stay on the main unless the destination is in the yard. A reversal is where the train leaves by the switch it came in on.
- **Dispatches** (`decide.py`), as a track-warrant desk: the whole route with its reversals, then authority to the next stop with switch positions and "report clear at …"; the read-back is checked (a wrong one gets "negative"); clear at the limit gets the next piece; a held or occupied track gets "hold"; a garbled call from a known crew gets "say again". The desk (crews, places, goals, authorities) is saved in `~/.local/state/hart/dispatcher-desk.pickle` across restarts.
- **Talks:** macOS speech, capped at −13 dBFS peak, after the 400 ms keying tone, over static at −50 dBFS. The command that would line each switch is logged as `would send (not sent): track/cmd/turnout/<n> THROWN`.

## Results, 2026-12-08

A full run by radio: NVL Scale → Barn → reverse → East Ext → reverse → Main East → East Lead → K-1, every piece read back and released, about 1.5 s per reply. Recordings are in the private `media/radio-tests/2026-12-08-live-d749/`.

## Stages

| # | Stage | Estimate | Done when |
|---|-------|----------|-----------|
| 1 | Manual exchange: an agent answers by hand, recorded | done 2026-12-08 | the owner hears a whole exchange |
| 2 | Always-on service: route table, planner, dispatching rules, saved desk, read-only MQTT | built 2026-12-08 | a full multi-piece run by radio |
| 3 | Live layout: run with the layout on; warn when MQTT state is stale; control points (East End, Princess) as destinations | half a day | a run where the switch states it reads are live |
| 4 | A fast Claude model to read calls in place of word rules; it fills the form only, the route table and desk still decide | a day | free phrasing parses as well as the test calls |
| 5 | Throwing switches: needs the owner's change to R2 in `wiki/rulings.toml` | owner | a ruling and a guard for what it may send |
| 6 | Main and upper levels: their switches are not on MQTT yet | open | |

## Next build

Agreed after the first live run, before the next practice session:

- **Desk journal:** one plain line per event (call-in, grant, read-back, clear, hold) replaces the saved snapshot. A restart replays it; a new session archives the old journal and starts empty.
- **Route helper:** a script works out every legal route between every pair of places from the panel and writes a route file the owner can read and mark (wrong, avoid). The dispatcher only looks routes up; a test fails when the file and the panel disagree.
- **Clearance to the destination:** one authority covers the whole route to the destination, reversals named in it, not one move at a time as in the first run. It stops short only where another train's authority, an occupied block or a held track stands; when that clears, the desk extends the authority to the next stop short of the destination or to the destination itself. Track behind the train is released when the crew reports clear at the limit; the desk goes by the engineer's reports, not block sensors. The desk may also ask the crew to report clear of a control point on the way, when another train may need it or the route crosses many control points, so it can release them behind the train.
- **Two layers:** hearing fills a fixed form (crew, kind, place, direction, destination), possibly with a model; deciding is fixed rules only, a per-crew state machine (requested, granted, read back, clear) with a test per rule. Other trains, superiority and more operators are added there.
- **Few tokens:** the model, if any, only fills the form from one call. It never sees the desk: every train's position, route and authority, conflicts between trains and which train goes first are tracked by the code and the route file. A call costs the same with one train or five.
- **Spoken names:** every track has a spoken form ("East Extension", never "E X T"). Spelled out letter by letter: crew codes (N V L), letter-number tracks (K two, S one) and OS. Nothing else.
- **First check each session:** a test phrase out the cable, since the transmit side has stopped keying twice.

## Open

- The cable's transmit side stopped keying twice in the session; a soft reset (`coreaudiod`, radio restart, radio-end replug) did not clear it, a different USB port did. A cable with a separate keying line would remove the static bed and this failure.
- Part 95 §95.347 (automatic control) bears on a dispatcher that answers by itself; see the [remote dispatcher's Part 95 reading](remote-dispatch.md#owner-rulings).
- Should through routes ever use the S tracks? Today the yard cost keeps them off unless the destination is there.
