# HART wiki home

Chat is a scratchpad. Decisions that count live here.

| Area | Path |
|------|------|
| The platform's seven domains and what each publishes (ADR-044) | [`platform.md`](platform.md) |
| Projects | [`projects/`](projects/) |
| Decisions (ADRs) | [`decisions/README.md`](decisions/README.md) |
| Agent / git conventions | [`AGENTS_GIT.md`](AGENTS_GIT.md) |
| Repo layout | [ADR-007](decisions/ADR-007-repository-layout.md) |
| All documents | [`../docs/`](../docs/); `make docs-index` writes the index there (not committed) |
| Website | [`../www/README.md`](../www/README.md) |
| Pipelines | [`pipelines/README.md`](pipelines/README.md) |
| Report cards (project, code, data, website UX, agent experience); the status portal shows them (ADR-040 amendment of 2026-11-30) | [`report-cards.md`](report-cards.md) |
| Pipeline map | `python3 factory/repo/pipeline_query.py`; declarations in [`../factory/pipeline/map/`](../factory/pipeline/map/) |

**Active projects:** [Platform modularity](projects/platform-modularity.md) · [LCOS standard as code](projects/lcos-standard-build.md) · [Housekeeping put to rest](projects/housekeeping-rest.md) · [Report cards only go up](projects/report-card-ratchet.md)  
**Open work** (one line each; history is in `git log` and the PRs; the owner's items first):
- Main and upper station maps (owner): name the stations in PanelPro, add their rows to `stations.csv` and `sheets.csv`, drop the hand-kept sheet lists in `preferences.json`'s `main_upper` section, then a map per control point at minimum. Level unification step 7 ([hand-off](../archive/history/wiki/projects/level-unification-handoff.md)).
- Platform modularity: Phase 1 (W0 snapshot command, W1 domain manifest and platform page, W2 boundary check), then `hartlib` subpackages, then the moves as a dedicated wave ([ADR-044](decisions/ADR-044-platform-domains.md), [project](projects/platform-modularity.md)).
- LCOS standard as code: rulings 15 and 16 as code, staging first against the reviewed plan, then main and upper calls proposed for the owner's review table, then the Switch 1, 33, 227 and 229 swap ([project](projects/lcos-standard-build.md)).
- Backstage agents page ([`behind/agents.html`](../www/behind/agents.html), dated 9 December 2026): refresh it once platform-modularity (W3 to W5), report-card-ratchet and housekeeping-rest have all landed and deployed. Done work stays plain text; only unfinished work carries a tag. Have voice-reviewer read it and site-reviewer scan it before it ships.
- Clean merges (2026-12-08, #1978, #1979, #1981, #1982): 10 of the 12 land conflicts on Dec 5-8 were two lanes editing neighbouring lines of hand-written shared files (a project page's lane table, `wiki/rulings.toml`, `factory/pipeline/map/*.toml`, `wiki/home.md`). Left: lanes stop editing the lane table themselves, and one file per entry for rulings and map nodes. Parallel subagents share their session's scratchpad, so a BODY_FILE there can be overwritten: give each agent its own folder. Guard hint nits left from the #1979 reviews: `switch`/`checkout <branch>`, `rm --cached` and attached `-bfoo` hints, `gh api` comment and review reads (`gh pr view --json`), runner arguments and long options before `python3 -m`.
- `make land` stops a PR when GitHub has not registered its `check` within 600 s, but `check` appears only after the shards finish; on 2026-12-03 four tickets stopped that way with their runs still going. Count a started run (plan or shards) as progress.
- Finalize wiring (owner), after the maps: place the 14 heads the draft board plan has no room for (blocked on hardware until then), map the power districts, then wire, freeze and swap control point by control point with the 35 main-line detectors; CP 123, 211, 217 and 223 can be frozen now ([steps](../docs/wiring/README.md#finalize-wiring-what-is-left)).
- Session #4 punch list (owner): resistor wheels, print and mount the control point signs and crew board ([`session4/`](../docs/ops/session4/README.md)), mark the East End/Princess gap, wire the Barn lead drill signal; no mock signals ([list](../docs/ops/SESSION4_PUNCH_LIST.md)).
- At the next DecoderPro session: does opening a loco without saving change `roster_sha.sh`'s hash? A restart did not ([ADR-039 amendment](decisions/ADR-039-data-masters-in-git.md)).
- Speed matching runner: a block lighting again behind the loco is taken as the next block (2121, step 8) ([project](projects/speedmatching.md), left item 4).
- Speed matching pair stop test (owner): repeat from East Lead at steps 32 and 96 when convenient, with Switch 33 checked first ([project](projects/speedmatching.md), left item 3).
- Future: speed matching, decoder read-back on the programming track, the loop 2 lap survey, then measured profiles for the other 15 roster locos ([project](projects/speedmatching.md)).
- Future: send the CATS items in [`CATS_OVERLAY_REVIEW.md`](../archive/history/docs/ctc/CATS_OVERLAY_REVIEW.md) upstream if they hold; the hosts keep the JMRI MQTT overlay until the 5.20 production release ([ADR-034](decisions/ADR-034-jmri-mqtt-race-overlay.md), [CATS integration](projects/cats-integration.md)).
- Future: Crew Call release 2, once the owner's use of `/sessions/` shows what it needs; candidates are mail from the server, assignments and the after-session record ([project](projects/session-host.md), done).
- Future: AI dispatcher, practice paused 2026-12-08. It answers crews on the desk radio, plans staging routes and grants authority piece by piece; reads MQTT, sends nothing. Left: a run with the layout on, a model to read calls, a ruling before it may throw switches ([project](projects/ai-dispatcher.md)).
- Future: remote dispatcher, a plan (paused 2026-12-08 by the owner). Built: Mumble server and desk bridge on the Mac, guest VPN port, remote JMRI profile, invite portal at `/remote/` with the owner's signing key and test invite. Left: the bridge test from the owner's phone, the radio cable once the hardware is in, the dispatcher instructions, the eCFR Part 95 check, then a first session ([project](projects/remote-dispatch.md)).
- Future: finish the Operations Pro build: the live session test on the Pi, the plugin fixes, real spur lengths ([`OPSPRO_FOLLOWUP.md`](../docs/ops/OPSPRO_FOLLOWUP.md)).
- Future: roster sync generic detection, draft [lnevo/jmri-cs105-roster-sync#1](https://github.com/lnevo/jmri-cs105-roster-sync/pull/1) (1.1.0) waits on the MRC user's plan-only log, then merge, move the submodule and deploy; HART stays on 1.0.0 until then.
- Future: 3D station maps, fascia plates holding Touch Toggles; Barn is the only one modelled, its outline, thickness and pocket depth wait on the Barn frame measurements ([`station_maps_3d/`](../docs/benchwork/station_maps_3d/README.md)).
- Future: site-wide dark mode (owner, 2026-12-02). The LCOS mast sheets page has one (dark by default, a Light button; #1579). For the site: move its dark tokens into `www/css/ops.css` with a switch in `www/js/nav.js`, then fix the hard-coded colours (about 97 in `ops.css`, about 840 across the 61 pages with their own styles), checked page by page in the browser; two or three lanes. It follows the device's light or dark setting by default, chosen 2026-12-06.

**Parked or done:** [AI dispatcher](projects/ai-dispatcher.md) and [remote dispatcher](projects/remote-dispatch.md) (both paused 2026-12-08) · [LCOS mast sheets](../archive/history/wiki/projects/lcos-mast-sheets.md) (done 2026-12-03) · [CATS integration](projects/cats-integration.md), [cleanup and streamlining](projects/cleanup-streamline-handoff.md), [every script in the pipeline](projects/pipeline-coverage-handoff.md), [pipeline follow-up](projects/pipeline-followup.md) and [speed matching](projects/speedmatching.md) (all done 2026-11-30) · [status portal](projects/status-portal.md) (done 2026-11-30) · [slim-down wave](projects/slim-down.md) (done 2026-11-29) · [data review](../archive/history/wiki/projects/data-review-plan.md) (done 2026-11-29) · [data masters](projects/data-masters.md) (phase 1 done 2026-11-28; phase 2, drift reports, done 2026-12-08 in [data-phase2](projects/data-phase2.md)) · [generated, then the owner's](projects/naming-layers-handoff.md) (done 2026-11-25) · finished project pages and superseded ADRs are in [`archive/history/wiki/`](../archive/history/wiki/). Each page in `projects/` opens with a `Status:` line.  
**Where pages live:** `wiki/` holds decisions (ADRs), active project pages, pipelines and agent rules; `docs/` holds reference documents (ADR-010); finished pages and superseded ADRs go to [`archive/history/`](../archive/history/) with `factory/repo/move_path.py`.  
**Public names:** [ADR-002](decisions/ADR-002-naming-contract.md) · [ADR-005](decisions/ADR-005-public-equipment-names.md) · [ADR-011](decisions/ADR-011-basic-signals.md) · [`devices_field.csv`](../jmri/layouts/hart/data/devices_field.csv) and [`devices_generated.csv`](../jmri/layouts/hart/data/devices_generated.csv) (the device master, ADR-029)
**Active layout:** `jmri/layouts/hart/` · `JMRI_LAYOUT=hart`  
**CTC path:** [`cats/`](../cats/) ([CATS](http://cats4ctc.wikidot.com/) Digicon-style; source [Kb0oys/cats](https://bitbucket.org/Kb0oys/cats/src/master/))  
**Digicon system overview (desks + LCOS signals):** [`../docs/ctc/HART_DIGICON_SYSTEM.md`](../docs/ctc/HART_DIGICON_SYSTEM.md)  
**Parked (helix-join release, November 2026):** the USS CTC machine, the Dispatcher System (with its occupancy lamps, stations and yard throats) and Entry/Exit (NX) are not in the active panel; data kept in `jmri/layouts/hart/parked/`. The CATS desks stay live.  
**Dispatcher desks:** [CATS](../docs/ctc/DISPATCHER_GUIDE_CTC.md) · parked: [USS](../jmri/layouts/hart/ctc/DISPATCHER_GUIDE.md), [auto](../jmri/layouts/hart/dispatcher/DISPATCHER_GUIDE.md) · [LE / Dispatcher hoops](../jmri/layouts/hart/parked/DISPATCHER_LAYOUT_HOOPS.md) · [Digicon schematic](../archive/history/docs/ctc/DIGICON_SCHEMATIC.md)   · [Track lengths](../docs/jmri/TRACK_LENGTHS.md)
**Wiring / LCOS inventory:** [`../docs/wiring/README.md`](../docs/wiring/README.md)  
**Not pending (never list these):** [`not-pending.md`](not-pending.md)

## For agents

- **What writes or reads a file:** `python3 factory/repo/pipeline_query.py node <path>` (or `python3 factory/repo/build_pipeline_map.py --json`), the graph, derived from [`../factory/pipeline/map/`](../factory/pipeline/map/) of every source, generator and output. Each node has `id`, `path`, `kind`, `status` and `desc`; each edge runs `from` a node `to` the node it feeds. A file's writers are the nodes with an edge into it; its readers are the nodes its edges lead to.
- **Routes and aspects:** CATS owns routes (`HART_CTC.xml`, `HOLD_ONLY`); JMRI Signal Mast Logic owns aspects (stock Basic appearances, ADR-011). `cats/` is the CTC overlay only.
- **Gitignored data:** `media/`, `ops/car-cards/`, `docs/wiring/bench/`, and the STS database and backups. Git does not protect these.
- **Older context:** linear4 and NextTrain history is in [`../archive/history/docs/AI_CONTEXT_history.md`](../archive/history/docs/AI_CONTEXT_history.md).
