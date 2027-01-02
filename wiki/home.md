# HART wiki home

Chat is a scratchpad. Decisions that count live here.

| Area | Path |
|------|------|
| The platform's seven domains and what each publishes (ADR-044) | [`platform.md`](platform.md) |
| Projects | [`projects/`](projects/) |
| Decisions (ADRs) | [`decisions/README.md`](decisions/README.md) |
| Agent / git conventions | [`AGENTS_GIT.md`](AGENTS_GIT.md) |
| Repo layout | [ADR-007](decisions/ADR-007-repository-layout.md) |
| All documents | [`../docs/`](../docs/) |
| Website | [`../www/README.md`](../www/README.md) |
| Pipelines | [`pipelines/README.md`](pipelines/README.md) |
| Report cards (project, code, data, website UX, Agent experience) and the Lean factory counts, scored by script; the status portal shows them | [`report-cards.md`](report-cards.md) |

**Active projects:** [one foundation for the site](projects/site-foundation.md)
**Open work** (one line each; history is in `git log` and the PRs; the owner's items first):
- New site look (owner): look over the 49 pages that went live unseen on 2026-12-31. The Backshop banner stays the wiring diagram (owner, 2027-01-01) ([project](../archive/history/wiki/projects/benchwork-site.md), done).
- Waybills under the new customer names (owner): print each when it has a shipment ready; the inventory lists them as not printed ([project](../archive/history/wiki/projects/benchwork-site.md)).
- Cutting plywood (owner): cut N1 and L2 only from plan 5.6M's Sheets A and E; the 5.6L sheets lack the 10 in northwest corner. The installed helix plywood is not measured ([project](../archive/history/wiki/projects/benchwork-site.md)).
- Main level station maps (owner): a map per control point at minimum. Level unification step 7 ([hand-off](../archive/history/wiki/projects/level-unification-handoff.md)).
- LCOS standard as code: rulings 15 and 16 as code, the lower level first against the reviewed plan, then main and upper calls proposed for the owner's review table, then the Switch 1 and 33 swap ([project](projects/lcos-standard-build.md)).
- Finalize wiring (owner), after the maps: map the power districts, then wire, freeze and swap control point by control point with the planned main-line detectors ([steps](../docs/wiring/README.md#finalize-wiring-what-is-left)).
- Session #4 punch list (owner): resistor wheels, print and mount the control point signs and crew board ([`session4/`](../docs/ops/session4/README.md)), mark the East End/Princess gap, wire the Barn lead drill signal; no mock signals ([list](../docs/ops/SESSION4_PUNCH_LIST.md)).
- At the next DecoderPro session: does opening a loco without saving change `roster_sha.sh`'s hash? A restart did not ([ADR-039 amendment](decisions/ADR-039-data-masters-in-git.md)).
- Speed matching runner: a block lighting again behind the loco is taken as the next block (2121, step 8) ([project](../archive/history/wiki/projects/speedmatching.md), left item 4).
- Speed matching pair stop test (owner): repeat from East Lead at steps 32 and 96 when convenient, with Switch 33 checked first ([project](../archive/history/wiki/projects/speedmatching.md), left item 3).
- Lighter factory, to measure: whether the cuts of 2026-12-30 moved the report cards; merge failures per day from 2027-01-03, before deciding on a wait between lanes; guard refusals over 7 days from 2027-01-06 (332 at the start) ([project](../archive/history/wiki/projects/lighter-factory.md), done).
- Lighter factory, not checked: a real publish against an STS since the `sts-helpers` changes; the `/admin/super/` context panel, the live admin pages and the Build Times chart at a phone width in a browser; the stale-copy edit guard in a cloud session; a no-cache `make panels` run with the CPU times of #3778 ([project](../archive/history/wiki/projects/lighter-factory.md)).
- Lighter factory, small fixes: decision ids left in 31 places, two comments that say the report cards are not scored, the faint "Each run" and "Longest first" buttons in the dark theme, waiting time and the missing security scan on the Build Times page, the clear-self waiter that gives up, and one `git commit` timeout not fully traced ([list](../archive/history/wiki/projects/lighter-factory.md)).
- The live STS keeps West Lead on the SOUTH-SCALE track and in the CK1 job text; it means Barn and Scale together, and the crew knows it (owner, 2026-12-30). The repo's lists say Scale (#3694): do not send that wording to the live STS ([project](../archive/history/wiki/projects/lighter-factory.md), sub-project 5).
- After the new track plan is in (owner): count again and review the signals where LCOS alone would be less restrictive than JMRI, 21 when last counted ([project](../archive/history/wiki/projects/lighter-factory.md), sub-project 5).
- Future: railroad data still typed in the tools, each needing a redesign: the plan graph of each sheet and the views in `render_le_layout.py`. Not tested: a real switch renumbering through PanelPro, and a speed-matching run with the tools that read their facts from data ([project](../archive/history/wiki/projects/lighter-factory.md)).
- Future: a small cleanup (owner, 2027-01-01: later). In the schematic plugin, nothing uses `BAND_PREFS`. Keep `layout_paths`, `without_track_word` and `with_parked_file` (`tools/hartlib/`), which parked code calls.
- Future: read the blocks from the AnyRail file, if it can mark them ([project](../archive/history/wiki/projects/plan-to-panel.md#later-blocks-defined-in-the-anyrail-file)).
- Plan to panel, left over: five lead's choices the owner can change ([list](../archive/history/wiki/projects/plan-to-panel.md#left-over)); not checked, another railroad's plan through the reader and drawing, and how much of each file moves ([list](../archive/history/wiki/projects/plan-to-panel.md#not-checked-yet)); open, the second-head walk ignores `no_train`, and HART has no such row ([signal rules](../archive/history/wiki/projects/plan-to-panel.md#signal-placement)).
- Shenango cards 89 to 95 are not in the seed's copy of `HART_Spot_Waybills.csv` (`external/sts-helpers`); check first that the seed would not then make each shipment twice ([project](../archive/history/wiki/projects/data-phase3.md#left-for-later)).
- Future: speed matching. Decoder read-back on the programming track, the loop 2 lap survey and measured profiles for the other 15 roster locos ([project](../archive/history/wiki/projects/speedmatching.md)).
- Future: send the CATS items in [`CATS_OVERLAY_REVIEW.md`](../archive/history/docs/ctc/CATS_OVERLAY_REVIEW.md) upstream if they hold; the hosts keep the JMRI MQTT overlay until the 5.20 production release ([ADR-034](decisions/ADR-034-jmri-mqtt-race-overlay.md), [CATS integration](../archive/history/wiki/projects/cats-integration.md)).
- Future: Crew Call release 2, once the owner's use of `/sessions/` shows what it needs; candidates are mail from the server, assignments and the after-session record ([project](projects/session-host.md), done).
- Future: AI dispatcher, practice paused 2026-12-08. It answers crews on the desk radio, plans lower level routes and grants authority piece by piece; reads MQTT, sends nothing. Left: a run with the layout on, a model to read calls, a ruling before it may throw switches ([project](projects/ai-dispatcher.md)).
- Future: remote dispatcher, a plan (paused 2026-12-08 by the owner). Built: Mumble server on the Pi, desk bridge on the Mac, guest VPN port, remote JMRI profile, invite portal at `/remote/` with the owner's signing key and test invite. Left: the bridge test from the owner's phone, the radio cable once the hardware is in, the dispatcher instructions, the eCFR Part 95 check, then a first session ([project](projects/remote-dispatch.md)).
- Future: finish the Operations Pro build: the live session test on the Pi, the plugin fixes, real spur lengths ([`OPSPRO_FOLLOWUP.md`](../docs/ops/OPSPRO_FOLLOWUP.md)).
- Future: roster sync generic detection, draft [lnevo/jmri-cs105-roster-sync#1](https://github.com/lnevo/jmri-cs105-roster-sync/pull/1) (1.1.0) waits on the MRC user's plan-only log, then merge, move the submodule and deploy; HART stays on 1.0.0 until then.
- Future: 3D station maps, fascia plates holding Touch Toggles; Barn is the only one modelled, its outline, thickness and pocket depth wait on the Barn frame measurements ([`station_maps_3d/`](../docs/benchwork/station_maps_3d/README.md)).
- Coke guide car and pushing hood for the Shenango battery, HO, filament, rolling on N-gauge track: first CAD draft in [`docs/benchwork/coke_guide_car/`](../docs/benchwork/coke_guide_car/README.md); waits on the owner's look at the previews, then a test print. Battery dates research: slot ovens fit from 1930 ([project](../archive/history/wiki/projects/coke-guide-car.md)).

**Paused** (current code on the back burner): [AI dispatcher](projects/ai-dispatcher.md) and [remote dispatcher](projects/remote-dispatch.md) (both paused 2026-12-08).  
**Parked or done:** [benchwork and the new site look](../archive/history/wiki/projects/benchwork-site.md) (done 2027-01-01) · [from a track plan to JMRI and CATS](../archive/history/wiki/projects/plan-to-panel.md) (done 2027-01-01) · [lighter factory](../archive/history/wiki/projects/lighter-factory.md) (done 2026-12-31) · [plan 5.6I](projects/plan-56e.md) (done 2026-12-29) · [timings](projects/timings.md) (done 2026-12-22; Windows points left) · [LCOS mast sheets](../archive/history/wiki/projects/lcos-mast-sheets.md) (done 2026-12-03) · [CATS integration](../archive/history/wiki/projects/cats-integration.md), [cleanup and streamlining](../archive/history/wiki/projects/cleanup-streamline-handoff.md), [every script in the pipeline](../archive/history/wiki/projects/pipeline-coverage-handoff.md), [pipeline follow-up](../archive/history/wiki/projects/pipeline-followup.md) and [speed matching](../archive/history/wiki/projects/speedmatching.md) (all done 2026-11-30) · [status portal](../archive/history/wiki/projects/status-portal.md) (done 2026-11-30) · [slim-down wave](../archive/history/wiki/projects/slim-down.md) (done 2026-11-29) · [data review](../archive/history/wiki/projects/data-review-plan.md) (done 2026-11-29) · [data masters](../archive/history/wiki/projects/data-masters.md) (phase 1 done 2026-11-28; phase 2, drift reports, done 2026-12-08 in [data-phase2](../archive/history/wiki/projects/data-phase2.md); `make drift` retired by the owner 2026-12-30, #3708) · [generated, then the owner's](../archive/history/wiki/projects/naming-layers-handoff.md) (done 2026-11-25) · [repo trim](projects/repo-trim.md) (done 2026-12-14; phase 2 parked) · older finished project pages and superseded ADRs are in [`archive/history/wiki/`](../archive/history/wiki/). Each page in `projects/` opens with a `Status:` line.  
**Where pages live:** `wiki/` holds decisions (ADRs), active project pages, pipelines and agent rules; `docs/` holds reference documents (ADR-010); finished pages and superseded ADRs go to [`archive/history/`](../archive/history/) with `factory/repo/move_path.py`.  
**Public names:** [ADR-002](decisions/ADR-002-naming-contract.md) · [ADR-005](decisions/ADR-005-public-equipment-names.md) · [ADR-011](decisions/ADR-011-basic-signals.md) · [`devices_field.csv`](../jmri/layouts/hart/data/devices_field.csv) and [`devices_generated.csv`](../jmri/layouts/hart/data/devices_generated.csv) (the device master, ADR-029)
**Active layout:** `jmri/layouts/hart/` · `JMRI_LAYOUT=hart`  
**CTC path:** [`cats/`](../cats/) ([CATS](http://cats4ctc.wikidot.com/) Digicon-style; source [Kb0oys/cats](https://bitbucket.org/Kb0oys/cats/src/master/))  
**Digicon system overview (desks + LCOS signals):** [`../docs/ctc/HART_DIGICON_SYSTEM.md`](../docs/ctc/HART_DIGICON_SYSTEM.md)  
**Parked (helix-join release, November 2026):** the USS CTC machine, the Dispatcher System (with its occupancy lamps, stations and yard throats) and Entry/Exit (NX) are not in the active panel; data kept in `jmri/layouts/hart/parked/`. The CATS desks stay live.  
**Dispatcher desks:** [CATS](../docs/ctc/DISPATCHER_GUIDE_CTC.md) · parked: [USS](../jmri/layouts/hart/parked/ctc/DISPATCHER_GUIDE.md), [auto](../jmri/layouts/hart/parked/dispatcher/DISPATCHER_GUIDE.md) · [LE / Dispatcher hoops](../archive/code/parked/DISPATCHER_LAYOUT_HOOPS.md) · [Digicon schematic](../archive/history/docs/ctc/DIGICON_SCHEMATIC.md)   · [Track lengths](../docs/jmri/TRACK_LENGTHS.md)
**Wiring / LCOS inventory:** [`../docs/wiring/README.md`](../docs/wiring/README.md)  
**Not pending (never list these):** [`not-pending.md`](not-pending.md)

## For agents

- **What writes or reads a file:** `git grep -n <name>`.
- **Routes and aspects:** CATS owns routes (`HART_CTC.xml`, `HOLD_ONLY`); JMRI Signal Mast Logic owns aspects (stock Basic appearances, ADR-011). `cats/` is the CTC overlay only.
- **Gitignored data:** `media/`, `ops/car-cards/`, `docs/wiring/bench/`, and the STS database and backups. Git does not protect these.
- **Older context:** linear4 and NextTrain history is in [`../archive/history/docs/AI_CONTEXT_history.md`](../archive/history/docs/AI_CONTEXT_history.md).
