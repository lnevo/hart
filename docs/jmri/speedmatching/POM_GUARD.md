# Programming on the main: the guard

Describes the guard that every speed-matching CV write on the main must pass through, and how a write reaches the decoder.

Part C of [`RERUN_PLAN.md`](RERUN_PLAN.md). Every CV write on the main for speed matching goes
through `jmri/layouts/hart/scripts/speedmatch/pom_guard.py`; `pom_write.py` next to it is the
only thing that sends one, from inside the Pi's JMRI. Tests:
`jmri/layouts/hart/scripts/tests/test_pom_guard.py`, `test_pom_guard_ledger.py`,
`test_pom_guard_refusals.py` and `test_pom_guard_roster.py`, with `pom_guard_fixture.py` (run with `make test`, or by a local
`./factory/check.sh` as part of `unit-jmri`; CI does not run them).

## How a write reaches the decoder

On the CS-105 over LCC, JMRI 5.16's ops-mode programmer is an `OlcbProgrammer` built for one
DCC address. A write is an addressed memory-config write to that loco's train node
(`06.01.00.00.C0|hi.lo` for a long address) in space `0xF8`, CV n at offset n-1. Without
RailCom the CS-105 answers "no RailCom" and JMRI reports the write as OK, so OK means "sent";
the check is the re-measure, then a full read-back on the programming track at the end.
A POM read without RailCom fails the same way, so old values usually come from the ledger
or the roster.

## Ledger commands on the Pi

The ledger lives on the Pi, in the folder `speedmatch.py ledger-dir` prints: `speedmatch/ledger` in
the Pi's home, the parent of `HART_PI_USERFILES` (`/home/pi/speedmatch/ledger` by default). The
writer uses that folder, and every ledger command gets it as `--ledger-dir`. The commands need
`pom_guard.py`, `pom_guard_roster.py` (which it imports) and `pom_guard_cli.py` in
`/tmp/speedmatch` on the Pi. A `speedmatch.py pom` drop leaves them there, but a ledger step can
come before any drop, so copy them first:

```
S=jmri/layouts/hart/scripts/speedmatch
LD=$(python3 $S/speedmatch.py ledger-dir)
ssh pi 'mkdir -p /tmp/speedmatch'
scp $S/pom_guard.py $S/pom_guard_roster.py $S/pom_guard_cli.py pi:/tmp/speedmatch/
ssh pi "python3 /tmp/speedmatch/pom_guard.py seed-ledger 'CSX 2738' /tmp/preflight_CSX_2738_<time>.log --ledger-dir $LD"
ssh pi "python3 /tmp/speedmatch/pom_guard.py clear-ledger 'CSX 2738' CV68 --ledger-dir $LD"
ssh pi "python3 /tmp/speedmatch/pom_guard.py archive-ledger 'CSX 2738' --ledger-dir $LD"
```

## Checklist before an apply

1. PanelPro running on the Pi, the owner not operating, only the test loco on the track.
2. **Break every consist involving the target** with `ops/hart-ops/bin/cs105.sh consist detach LEAD FOLLOW`,
   including any led by an address that is not in the roster. The guard queries every
   rostered loco's train node, but it cannot list consists led by unrostered addresses, so
   apply also needs `CONSISTS_BROKEN = True` (`--consists-broken`) as your confirmation (it is logged).
3. **Read the decoder on the programming track first** (the Part B preflight) and seed the
   ledger from that log, so old values are real reads, not roster values that may be
   decoder-definition defaults:
   `seed-ledger` on the Pi ([Ledger commands on the Pi](#ledger-commands-on-the-pi): copy the
   guard first, then run it with `--ledger-dir`). The log is JSON
   (`{"roster_id": .., "cvs": {cv: value}}`) or text with one `CV<n> = <value>` per line.
   Without that, an apply that would take any old value from the roster needs
   `ROSTER_OLD_OK = True` (`--roster-old-ok`, logged), and the plan marks those rows `roster (may be a default)`.
4. A dry run first (`speedmatch.py pom` without `--apply`), and read its `PLAN` and `WARNING`
   lines.
5. Any CV29 change (speed table on or off) is done on the programming track, not here.

## What it refuses, and why

| Refused | Why |
|---|---|
| Any address not taken from the roster entry | the proposal names a roster id, never an address |
| Address 0 | the DCC broadcast address: every decoder on the track would take the write |
| Short address outside 1-127, long outside 1-10239 | not a valid DCC address (10239 is the NMRA long maximum JMRI uses) |
| Long/short flag that disagrees between `roster.xml`, the entry file, CV17/CV18 or CV29 bit 5 | the write would go to a different decoder than the one in the roster |
| Another roster entry with the same address number, or a `roster.xml` entry with no id | two locos would take the write, or the roster cannot be checked |
| CV19 not 0 in a read or the ledger | the decoder is in an advanced consist. A roster-only CV19 (or a short target equal to another entry's roster CV19) is a `WARNING`, because roster values can be defaults: BO 3545 and BO 6944 record 127 |
| A consist query that is missing, failed, has no line that is exactly `END`, does not cover every roster loco, or lists a node's listener indices other than exactly 0..count-1 once each | consist state unknown: fail closed. If the query has not finished within `CONSIST_TIMEOUT`, its thread may still be running in JMRI; wait until its log ends with `END`, then run again |
| A roster loco's train node that did not answer, unless its id is in `ABSENT_OK` | a silent lead could hold the target as a listener; `ABSENT_OK` entries are logged |
| The target not answering, having a listener, or being any node's listener | 2121 leads an LCC consist with 2738; break it first, make it again afterwards |
| Apply without `CONSISTS_BROKEN = True` | consists led by unrostered addresses are invisible to the query |
| CV29 | its real value cannot be read on the main; a whole-byte write could flip direction or address bits. Programming track only |
| Any other CV than 3, 4, 25, 66, 67-94, 95 | only momentum, speed table and trim are needed; CV1, 17, 18, 19 (addresses, consist) and CV8 (reset) are named in the refusal |
| A value (in a proposal, the ledger or `--reads`) that is not an integer 0-255 | a CV is one byte |
| A CV the ledger marks `unknown` | an earlier write timed out or failed, so the decoder may hold either value |
| A CV with no read, ledger or roster value | no rollback would be possible |
| A ledger file that exists but does not parse, or has bad entries (also for `clear-ledger`) | fail closed: it is never treated as empty |
| Apply with any old value from the roster, without `ROSTER_OLD_OK = True` | roster values may be decoder-definition defaults |
| A second run for the same loco while `<ledger dir>/<roster id>.lock` exists | one run per loco. A lock left by a crash is removed by hand, after checking the last run's log ends with `END` |
| Writing without `APPLY = True`, without a ledger, without a rollback path, or onto an existing rollback file | dry run is the default, and a rollback is never overwritten |

`pom_write.py` runs the guard's checks once, after the consist query and before it sends
anything (it refuses if the guard will not load), checks that JMRI's own roster entry agrees
with the files, uses only the CS-105 connection's `OlcbProgrammerManager`, and checks once that
the programmer it got is for the roster address. A read that times out aborts the run before
any write, since the read may still be in flight; a Java exception during a read aborts the
same way, and during a write it stops the run like a failed write. It never touches track power, emergency
stop, throttles, turnouts or MQTT.

## Old values, the ledger and skips

Without RailCom the roster is the only record of a decoder, and it goes stale as soon as a
write on the main lands. So the guard keeps a ledger per loco
(`<roster id>.json` in the folder `speedmatch.py ledger-dir` prints, on the Pi; the writer's `LEDGER_DIR`): per CV, the last
value read from the decoder (`read`) or sent with an OK reply (`sent`), or `unknown`. Every
entry carries a sequence number from a counter in the ledger, not a clock. Reads from any run,
dry runs included, are recorded there. Old values, for the plan and the rollback file, come in
this order, and each row says which (`old_source`):

1. `read`: read from the decoder in this run;
2. `ledger`: the ledger entry (read or sent);
3. `roster (may be a default)`: the roster's recorded value, which may be a decoder-definition
   default; an apply that uses one needs `ROSTER_OLD_OK = True`.

A CV is skipped as "already holds the value" only when it was read in this run.

## After the session: archive the ledger

The programming-track read-back at the end replaces the ledger. Read the full table back,
update the roster (Pi first, then sync), then move the ledger aside so the next run starts
from the roster:

```
ssh pi "python3 /tmp/speedmatch/pom_guard.py archive-ledger 'CSX 2738' --ledger-dir $LD"
```

It moves `CSX_2738.json` to `CSX_2738.<time>.json` (`$LD` and the copy step as in
[Ledger commands on the Pi](#ledger-commands-on-the-pi)).

## Recovering from a failed or timed-out write

A write that times out, fails or raises an exception stops the run and marks that CV
`unknown` in the ledger; the next run refuses it. At the stop the guard writes
`<ROLLBACK>.partial.json`: the old values of only the CVs this run wrote plus the one that
stopped it. (The full `<ROLLBACK>` file, written before the first write, is the rollback for a
run that completed.) The last log line before `END` names the steps, for example:

```
STOPPED at CV68 (timeout): it may hold 30 (new) or 27 (old) and is marked unknown in the
ledger. Writes before it stand. To roll back: 1) python3 pom_guard.py clear-ledger
"CSX 2738" CV68 --ledger-dir /home/pi/speedmatch/ledger  2) apply
/home/pi/speedmatch/rollback_2738_20261113T1500.json.partial.json as the proposal
```

1. `clear-ledger` (validated like any ledger load) accepts that CV68's value is not known.
   Its old value then comes from the roster, marked `roster (may be a default)`, so the
   rollback apply needs `--roster-old-ok`; or read CV68 on the programming track and
   `seed-ledger` instead.
2. Fetch the partial rollback file (`speedmatch.py drop --fetch <its path>`) and apply it as the
   proposal: `speedmatch.py pom <file> --apply --consists-broken --send`, which picks a new
   rollback name.

Without step 1 the rollback is refused too, so an unknown CV is never planned by accident.

## Proposal file

```json
{"roster_id": "CSX 2738",
 "writes": [{"cv": 67, "value": 14}, {"cv": 68, "value": 28}],
 "note": "optional", "source": "optional"}
```

Inside a write only `cv`, `value`, `note` and `old_source` are allowed; other top-level keys
are ignored. A rollback file has the same shape, so it is applied the same way.

## Dry run on the Mac

With a consist query log from the Pi (`ops/hart-ops/bin/cs105.sh consist query NODE...` over every roster
loco's train node):

```
python3 jmri/layouts/hart/scripts/speedmatch/pom_guard.py proposal.json \
  --roster-dir <JMRI user files dir> --consist-log consist.log \
  [--absent-ok "NWR 06"] [--ledger-dir DIR] [--reads reads.json]
```

`--ledger-dir` defaults to `~/speedmatch/ledger`, the Pi's path. When no ledger is found there
it prints a `WARNING`: the Pi has its own ledger, so the Pi's plan may differ. It prints one `PLAN` line per CV (address, long/short, CV, old value and its source, new
value) or `REFUSED <reason>`. It never writes.

## Dry run and apply on the Pi

`speedmatch.py pom` (`jmri/layouts/hart/scripts/speedmatch/speedmatch.py`, or
`make speedmatch ARGS="pom ..."`) builds the drop and sends it through `drop_job.sh`:

```
S=jmri/layouts/hart/scripts/speedmatch/speedmatch.py
python3 $S pom proposal.json --send                      # dry run
python3 $S drop --fetch /tmp/pom_write.log               # repeat until the last line is END
tools/hosts/operating.sh off                             # the run is over
python3 $S pom proposal.json --apply --consists-broken --send   # the write; add --roster-old-ok if needed
```

It checks the proposal with the guard on the Mac first, then writes `/tmp/pom_drop.py` (`--out`
changes it): the settings `pom_write.py` reads, the files it needs (`pom_guard.py`,
`pom_guard_roster.py`, `pom_guard_cli.py`, `cs105_consist.py` and the proposal, unpacked into
`/tmp/speedmatch` on the Pi before the writer starts), then `pom_write.py` itself. Without `--send`
nothing leaves the Mac. The rollback file and the ledger go in `~/speedmatch` beside the Pi's user
files (`HART_PI_USERFILES`, read as `tools/env/load_env.sh` reads it); `--rollback NAME` names the
rollback file, and by default it is `rollback_<loco>_<time>.json`. It prints the ledger folder and
the ledger commands' `--ledger-dir`, the same folder `speedmatch.py ledger-dir` prints.

`--send` goes through `drop_job.sh` and its gates, the same as a speed run: no drop while the owner
is operating, while another command waits for the watcher, while a runner is active
(`/tmp/speedrun.active`) or while a kill flag is left (`/tmp/speedrun.kill`). It never passes
`--force`. The drop sets the operating flag (`--by speedmatch`); clear it once the log shows
`END`. The writer itself holds `/tmp/speedrun.active` from its start to `END`, as the runners do,
so no runner job is sent while it writes, and it refuses to start while a runner holds it. `speedmatch.py drop --kill` stops a runner, not a POM write: the writer stops itself at the
first write that is not OK.

The consist query covers every roster loco, about 1.5 s each. A loco whose train node does not
answer (never driven since the CS-105 last started) refuses the run; pass `--absent-ok "NWR 06"`
only when that loco is not on the layout. The dry run also saves `<ROLLBACK>.dryrun`. An apply
needs `--apply` and `--consists-broken`, plus `--roster-old-ok` if any old value is from the roster,
and a rollback name not used before. The log then shows `ROLLBACK written`, one
`WRITE CVn=v OK|FAILED|TIMEOUT` line per CV, and `DONE` or `STOPPED at ...`. Afterwards make
the consist again with `ops/hart-ops/bin/cs105.sh consist attach`, once per side.
