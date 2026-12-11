# Process follow-ups (2026-12-11)

Status: active
Lead: Coordinator agent model across projects, since 2026-12-11 07:45

Goal: Four gaps found on the night of 2026-12-10 to 11 are closed, each with a test: heavy checks go to Windows when the Mac is loaded, remote UX results reach the shared cache, `make takeover` is safe to run twice, and a lane with no PR can be ended.

## Why

- Mac load reached 91 on 8 cores while the Windows box sat at 0 of 2 slots: `make ready`'s check runs stayed on the Mac.
- A `make ux-measure` run on Windows never reached the cache the rescore reads, so the rescore scored the 9 December run.
- Running `make takeover` twice opened #2182 and #2183 for one Lead line, and the tool closed the wrong one.
- T0a of repo-trim measured only and had no PR, and no command ended it, so `make orient` kept showing its ETA as stale.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| F1 | Windows by default: `make ready` runs its checks on Windows when the Mac's load is over the limit and a remote slot is free, and on the Mac when Windows cannot be reached ([detail](#f1)) | process-engineer, high review | RP-L1 (Makefile), PMR-L7 | | |
| F2 | Remote results reach the shared cache: a `ux-measure` run on Windows writes where the rescore reads ([detail](#f2)) | process-engineer | | | |
| F3 | `make takeover` twice gives one PR: a second run finds the open takeover PR and updates or leaves it ([detail](#f3)) | process-engineer | | | |
| F4 | End a lane that has no PR: `make lane-end PROJECT= LANE=` closes its ETA in orient and on the portal ([detail](#f4)) | process-engineer | | | |

## Lane detail

### F1

`factory/agent/ready.py` and `make capacity` (`factory/agent/capacity.py`): when the Mac's load is over the busy limit and `capacity` reports a free Windows slot, the gate's check run goes through `make remote`. If Windows does not answer ssh, the run falls back to the Mac with one line saying so. Never send uncommitted files: `make remote` already refuses them. Tests: Mac busy with a free slot goes remote; Mac busy with Windows down falls back; Mac idle stays local.

### F2

`factory/agent/ux_remote.py` writes the remote result JSON into the Mac's cache "under the same name". Find why the 2026-12-11 run did not reach the file the rescore (`report_cards_measure.py` or the `rescore` workflow) read, and fix the path or the name. Tests with a fake remote run: the rescore reads the newest result, local or remote.

### F3

`make takeover` (`factory/agent/takeover_ship.py`, `takeover_resync.py`): a second run while a takeover PR for the same page is open must not open another. It updates that PR, or says it is already open. A closed or merged one does not count. Tests: two runs give one PR; a run after a merge opens a new one only when the line differs.

### F4

A lane with no PR (measure only, a decision, a host job) can be ended: `make lane-end PROJECT=<slug> LANE=<id> [NOTE=...]` writes the end event `make land` writes after a merge, so `make orient` and the status portal stop showing its ETA. Tests: an ended lane's ETA is gone; ending an unknown lane fails and names the lanes it knows.

## Next

- F2, F3 and F4 start on Dispatch's go; F1 after RP-L1 and PMR-L7 land.
