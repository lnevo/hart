# Future directions: six plans to choose from (2026-11-28)

Status: done (2026-11-28)
Dashboard: https://claude.ai/artifact/1YpHjzUDDtPsAfkCMkZiky

Lanes and the merge queue were run by hart-04 and hart-18, then by hart-55 from 21:55 until the wave closed.

## Owner's choices (2026-11-28)

- Start the process budget (A) and the prototype track map (D) now.
- The signal twin (B) and the AnyRail tool (C) wait.
- The template (E) follows the process budget.
- Add an AI dispatcher on the FRS radios (F) to the ideas.
- Drop the then-and-now page (plan D step 3) after seeing a draft (14:55); keep the prototype track data.
- Drop plan D altogether (15:20).
- Add plan G, fleet performance cards, tied to speed-matching the rest of the fleet (15:25). Session replay is not needed.
- Process budget caps: start at today's counts and lower them 10% each quarter; one in, one out for skills, hooks, checks and ADRs.
- Process-lines start count raised from 21,061 to 21,173 for the subagent guard's loop and `&&` fix (owner, 2026-11-29); the quarterly 10% cuts still apply from the 2026-11-28 start date.
- Process-lines start count raised by 200, from 21,173 to 21,373, for the hand_tables.csv merge driver (owner, 2026-11-29).
- Keep all five report cards.
- The deletion wave makes all four removals: one dashboard skill and page (dashboard, report-cards and the wave dashboards), `handoff` folded into `coordinate`, superseded ADRs archived, status entries older than a month moved to `STATUS_LOG.md`.

The owner asked for an independent look at where the project could grow, then for a plan and an effort estimate for five of the ideas: a signal twin, the AnyRail-to-panel tool, the prototype track map, the agent-workflow template and clinic, and a process budget. The owner added a sixth: an AI dispatcher on the FRS radios. Effort is given as agent work (lanes of about half a day each) and owner time, which is the scarcer of the two.

## Summary

| Plan | Agent effort | Owner time | Recommendation |
|---|---|---|---|
| A. Process budget | 2–3 days | 1 h of decisions | Start now: it fixes the AX friction and makes every later plan cheaper |
| B. Signal twin | 1-day spike, then 4–5 days | 2 decisions, 1 h review | Start the spike now |
| C. AnyRail to working panel | 3–4 weeks in stages | Recruit 2–3 outside testers | Docs stage now, the tables generator next |
| ~~D. Prototype track map~~ | | | Dropped (owner, 2026-11-28); the track data from #1431 stays |
| E. Template and clinic | 1 week for the template, 2–3 days for the clinic | Rehearsal, booking a venue | Later, after A (the template should carry the slimmer process) |
| F. AI dispatcher on the radios | 2–3 weeks in four stages | Radio hardware, test sessions, 3 decisions | Later; the listen-only first stage could start any time |
| G. Fleet performance cards | About a week for the cards and page; each loco's run then mostly unattended | Placing each loco; the runs | With the rest of the fleet's speed matching |

## A. Process budget

**What we have.** The process tooling is about 49,000 lines of the repo's 214,000 lines of Python (`tools/audit` 36,600 with its tests, `tools/ops` 6,000, `tools/agent` 4,600, hooks 2,200), about 23%. Without tests the process code is about 20,000 lines. There are 12 skills holding about 12,400 words with their references, 43 ADRs, 99 status files and 10 named agents. The agent experience card is 8.3, and the four items it names are all friction, not missing rules: the worktree sweep removed a worktree two land jobs ran from, the coordinator resolved merge conflicts by hand, three agents hit their turn limit, and 19 worktrees were open.

**Plan.**
1. Fix the four AX items first (the sweep skips a worktree a land job or coordinator runs from; subagents can merge `origin/main` into their own branch; lane briefs sized under the turn limit; `dashboard` under 1,300 words). About 1 day.
2. One in, one out: a new skill, hook, check or ADR retires or merges one. A check counts skills, hooks and agents and fails when the count grows without a matching removal in the same PR. Half a day.
3. Caps that ratchet down: total skill words (start at today's count, 10% lower each quarter) and process Python lines (`tools/ops`, `tools/agent`, `.claude/hooks`, the audit scripts without their tests). Half a day.
4. One deletion wave, graded on what it removes. Candidates: merge `dashboard`, `report-cards` and the wave dashboards into one page and one skill; fold `handoff` into `coordinate`; mark the ADRs that later ones replaced as superseded and move them to `archive/`; prune status entries older than a month into `STATUS_LOG.md`. 1–2 days.
5. Measure AX by friction, not size: hook blocks, failed land jobs, turn-limit stops and hand-resolved conflicts per day, counted from the logs the hooks and land jobs already write. Half a day.

**Owner decisions:** the caps, and whether the report cards stay at five categories or drop to three (project, code, AX).

## B. Signal twin: virtual trains through the real tables

**What we have.** `tools/mqtt-mimic/qa/run_native_sml_qa.py` drives retained MQTT states on the live broker from the 92 steps in `native_sml_qa.csv` and reads the aspects back over JMRI JSON. It needs the Pi and the broker, it publishes, so only the owner runs it, and it covers the staging masts only. `check_sml_invariants.py` checks the SML structure statically, and `make panelpro-test` loads the tables in real PanelPro on the Mac. There are 69 signal mast logics. Most devices are already internal: about 22 `MT`, 3 `MS` and 1 `MH` names against hundreds of `IS`, `IT` and `IH` names, and the main and upper levels are virtual.

**What is missing:** a run that needs no layout, no broker and no person, so it can sit in CI and guard every tables or signals PR.

**Plan.**
1. Spike (1 day): start JMRI headless with `JmriFaceless` (in `/Applications/JMRI`) on a twin profile that loads a twin copy of `tables.xml`, with the JSON server on a loopback port. Set one block's sensor, read one mast's aspect. Time the start.
2. Twin copy (half a day): a script writes the twin copy with the few MQTT devices renamed to internal ones (`MT…` to `IT…`, and the masts and SML that name them), so nothing can reach MQTT. A generated copy; JMRI is not patched.
3. Scenarios from the SML (1–2 days): for each SML pair, set its turnouts, clear its blocks and expect a mast that is not Stop; occupy each protected block and expect Stop; set a conflicting route and expect Stop. Bring in the 92 native QA steps as fixed cases. Expected aspects come from the stock Basic appearances (ADR-011).
4. A train mover (1 day): a virtual train walks a route block by block, occupying ahead and clearing behind, and checks each mast as it passes. Its event log is the format a future session replay on the website would read.
5. CI (1 day): run on the WSL box through `make remote` for PRs that touch tables or signals, and nightly. Failures print the pair, the blocks and the aspect seen.
6. CATS cross-check, later: compare the CATS route ends in `HART_CTC.xml` with the SML pairs statically, since CATS needs a desktop to run.

**Owner decisions (2026-11-28):** (1) the twin renames the MQTT devices to internal ones in a generated copy; no broker, so no exception to the no-MQTT-publish rule; (2) a twin failure only warns at first, and blocking merges is a later call; (3) the scenarios run on GUI JMRI (the PanelPro app on the twin's own profile, `run_twin.py --jmri gui`, the default), because `JmriFaceless` loads no Layout Editor panel and so no SML pair resolves its blocks; Xvfb on the WSL box for CI comes later; (4) the twin is a manual validation tool (`make twin`), never run in CI or `make ready`, and a change that touches what it validates prints a warning to run it ([signal-twin.md](../../../../wiki/pipelines/signal-twin.md)). **Started 2026-11-28 18:00 (owner: "knock out signal twin tonight").**

**Risks:** JMRI start time in CI (likely 30–90 s), and SML that is discovered at load rather than stored (`discovered_sml.xml` is stored, so it should load as is).

**Result (2026-11-28, `make twin` on main `b7ebadfb`, 35 min):** SML pairs 168 in the tables, in `discovered_sml.xml` and in JMRI. Clear 165 pass, 2 fail; occupied 1,069 pass, 12 fail; conflict 110 pass, 57 skipped. The earlier run's 38 crossover failures and 10 shared-feedback failures are gone (#1457 two OS blocks per crossover, B2c). Merged: B2 #1451, B3 #1450, B4 #1456, crossover blocks #1457.

**Left (follow-ups, not started):**
- All 14 remaining failures are two pairs into Mast 224LA through double crossover 225: 228RA→224LA and 230LA→224LA stay at Stop on a clear route. A trace ruled out the SML entries, the twin's turnout states and #1457; the B-mast pairs over the same blocks pass. Lead: the facing blocks of the two A masts share another block's sensor (Track 227-231 uses BS Switch 231, Track 229-233 uses BS Switch 233). Next step: a read-only probe in the twin logging `isActive`, the SML check state, 224LA's aspect and the minimum path speed for both pairs and their B twins.
- Small layouts with known answers for the twin: [layout fixtures](../../../../wiki/projects/layout-fixtures.md), Phase 2 (proposed).
- Done: the sensor reply check in `DeviceSetter.sensor`, and `all_block_sensors` in `run_twin.py` for both `scenarios.py` and `train.py` (named in #1450). Not yet checked on a GUI twin run.

## C. AnyRail plan to a working JMRI panel, for any modeler

**Where the plugin stands.** `schematic-maps` 0.1.55 draws 37 of AnyRail's 38 example plans with no hints, and writes a Layout Editor panel and a CATS desk from the same solve. HART as one band draws in 57 s.

**Do we need to fix the last example?** Not first. D6 (Jeff Partridge's "Heavy Rail") has 1,105 switches, about seven times the next largest sample, and timed out at 900 s. Few home layouts come near that. Give it a clean message and a split by section or level (the reader already takes a section filter and height ranges), so it draws as several sheets. Making the solver itself scale to 1,000 switches is open-ended research; park it. Benchmarks cut from the existing exports, and twin fixtures after the tables stage: [layout fixtures](../../../../wiki/projects/layout-fixtures.md) (proposed, 2026-11-29).

**What is missing for "any modeler gets a working panel":**
1. **The tables.** The plugin writes the panel but not the tables a panel needs to run: turnouts, blocks, occupancy sensors and masts. HART gets these from its own pipeline. A generic `schematic tables` command would write internal turnouts and sensors, one block per track section, and optional masts at the ends of each control point, then leave SML to JMRI's discovery. 1–2 weeks with tests against HART's own output.
2. **Crossings, slips and turntables.** These are still cut, so plans with them draw as many small bands with open ends. 1–2 weeks, the hardest stage.
3. **Reading the plan file.** `schematic anyplan` reads only 2 of the 38 `.any` files directly, so users need AnyRail's JMRI export. Say so plainly in the quick start; widen the reader later.
4. **Docs.** The README is mostly a changelog ("Since 0.1.5x…"). Move that to `CHANGELOG.md`, and write a five-minute quick start: one sample plan, three commands, a picture of the sheet, the panel and the desk. 1 day. Start here.
5. **A way in without Claude Code.** The command is standard-library Python, so publish it as a plain CLI too (`pipx install`). Half a day.
6. **Outside users.** Nobody outside the project has run it. Find two or three modelers (JMRI groups.io list, OPSIG) to try it on their own plans before calling it 1.0. Owner time.
7. **Faults on the larger samples.** Seven plans still show crossing faults (up to 24 on D17). Polish after the tables stage.

**Order:** docs and CLI (2 days), tables generator (1–2 weeks), outside testers, then crossings and slips.

## D. The prototype track map

**Dropped (owner, 2026-11-28).** The data file from #1431 (`docs/data/prototype_tracks.csv`) stays as written; nothing more is planned here.

The owner's photo of the railroad's own Neville Island track diagram (CSX, formerly the P&OV; archive item `restored-img-5437`, `media/hart-research/prototype/Neville Trackplan Clean.png`) names the island's tracks and the industries they serve. The owner's collage (`media/hart-research/desktop/track-plan-2025-07-06-maps.png`) already places pieces of it on the benchwork plan. Read from the photo at full size:

| Area | Tracks | Serves |
|---|---|---|
| North Yard | N-1, K-4 | Coke storage, barge unloading by conveyor |
| Coke batteries | K-6, K-7, K-8, K-R (runner), K-9 | The loader over K-6 to K-R |
| Coke plant | K-11, K-12, K-14, K-17, K-21, K-22, two OUT leads | Shenango coke plant; K-13 is too faint to read |
| Aristech | K-20, C-8, C-9, C-10, C-11, C-12, C-13 | Derails on the C-10 lead and near C-8 |
| Furnace and East Yard | FR (Furnace Runner), P-3, P-4, E-1, and four unnamed stubs | Furnace area, water treatment plant (Borough of West View) |
| Kosmos Cement | C-3, C-4, C-5 | Gantry crane, river barge unloading |
| Wye | Y-1 (OUT), Y-2 (out of service) | Joins South Yard to the coke plant lead |
| South Yard | SR (runner), S-1 to S-5, S-9, S-10 | Yard office; a faint track crosses Plant Road at the east end |
| West Yard | WR, W-1 to W-5, W-10 (west lead) | "Caution: West Yard slopes to the east" |
| West end | P.I.R. main, B-1, a spur, "Pocket" (written in by hand) | A. Stucki Co. (B-1), Ferrel Gas |
| Off the island | No. 1 and No. 2 Main (PLE), the McKees Rocks middle lead, tracks 11, 15 and 16, the P.I.R. | Flemington Park Bridge over the back channel, milepost PLE 6.0, sign PLE S.7 |

Calgon Carbon is drawn with no named track. The sheet also names the crew; those names stay out of every page and data file.

**Plan.**
1. The owner checks the table above against the photo (30 min).
2. Put it in a data file (`docs/data/`, one row per prototype track: area, industry, what it connects to, and the layout track it became or "not modeled"). The layout already uses some of the names (W-1, W-2, K-1, K-2, South Yard, East End), and Extra East uses others. Half a day with the owner's answers.
3. ~~On the site: a then-and-now page.~~ Dropped (owner, 2026-11-28) after a draft preview; the data file (#1431) stays.
4. For plan C: draw the prototype track as a graph by hand from this table and run it through `schematic plan` and `draw`. It tests the plugin on a plan that did not come from AnyRail, and it gives modelers a route from a railroad's own track chart to a schematic. 1 day.

## E. The agent-workflow template and a clinic

**Where it stands.** `~/dev/claude_env` holds only `HANDOFF.md` (v2, 645 lines, 2026-11-26) and `HANDOFF.v1.md`: a full spec of the template, which has not been built. It is not a git repository yet.

**Plan.**
1. Do plan A first, so the template carries the slimmer process, not today's.
2. Build the template to the v2 spec in stages: hooks and the shared shell parser with their tests; `AGENTS.md`, `/done` and the wiki skeleton; the checks and ratchets; the agents and skills; CI. Port from this repo and remove every HART value; `check_public_text.py` runs on the template itself. About a week of agent lanes, by `tool-fixer` with `model: "opus"`.
3. Try it on one fresh small project, such as the `model-railroad-skills` repo, and fix what fails in the first week.
4. The clinic (45 minutes and a handout): what goes wrong when agents work unsupervised and the mechanism that caught each case, with real numbers from here (report-card history, findings that `finding-verifier` judged WRONG, the share of `general-purpose` launches falling from 68% to 27%, CI outcomes). Venues: an NMRA division meet, an OPSIG meeting, or a virtual clinic. 2–3 days to write, plus the owner's rehearsal.

**Started 2026-11-28 15:30 (owner).** Home: a private GitHub repo, `lnevo/claude_env`, until a real project has used it. Core adds what landed since the v2 spec: `make ready` and the land queue, the process budget and friction metrics; the report-cards page is a later option in the README. The spec's v3 section (`HANDOFF.md` §0a, commit `a2e7c74`) lists each with its source in this repo. Lanes E1 to E7 are on the dashboard. **2026-11-28 17:05:** E1 to E6 merged on claude_env main (`d29d8c2`, CI green; E4 landed through the template's own `make land`). Lane worktrees must sit under `<clone>/.claude/worktrees/`, or `make ready` refuses them. E7 (acceptance in a private scratch repo) is running. `HANDOFF.md` leaves claude_env after E7. The clinic deck is drafted: 20 slides with speaker notes, in the Slides artifact. Stories S1 and S7, and the operating-flag rule, are marked in the notes for the owner to confirm.

**Owner, 2026-11-28 evening:** template and clinic are done enough for now. The clinic is a first-person journey for software people ("From One Chat to a Crew"), light on numbers, not an incident log. The scratch repo `lnevo/claude-env-scratch` is public with `main` protected.

## F. An AI dispatcher on the FRS radios

**Owner, 2026-11-28:** waits on the radio hardware; the plan is enough for now and may start soon.

**The idea (owner, 2026-11-28).** Claude works as the dispatcher during an operating session. Crews call on the FRS radios they already carry, and the dispatcher hears them, answers by voice and keeps the train sheet.

**What we have.** The CATS desks and JMRI show the state of every block, mast and switch. The read-only `jmri-json` and `mqtt-layout` tools in the `model-railroad-skills` plugin can already read that state. Operations Pro and STS know every train and car, the crew sheets name the jobs (the ore job, the furnace job), and `docs/ap/operations.log` counts sessions.

**How it would hear and talk.**
- **Radio to computer.** One FRS radio at the desk plugs into a USB sound card through its headset jack: the speaker goes to the card's input, and the card's output goes to the mic. The Mac or the Pi then hears the channel and can talk on it.
- **Push to talk.** The radio's VOX keys it from the audio alone, which is simple but clips the first word. Better is a small USB relay or opto-isolator wired to the headset's PTT line.
- **Speech to text.** A local Whisper model on the Mac takes each call as it ends.
- **The dispatcher.** A Claude model through the API gets the call, the layout state from the read-only tools, the train list and the operating rules. It answers in standard radio form ("Ore job, dispatcher, you have the main from West Yard to East End, over").
- **Text to speech.** The answer goes out over the radio, then the dispatcher listens again.
- **The train sheet.** Every call and answer is logged with the time.

**Stages.**
1. **Listen and log** (3–4 days, and the radio hardware). The dispatcher only listens. It writes the train sheet from what crews say (OS reports, "in the clear at Barn"), and a check compares it with block occupancy. This proves the audio, the call recognition and the radio vocabulary without any risk.
2. **Answer questions** (3–4 days). It answers questions it can read the answer to: "Dispatcher, where's the furnace job?", "Is the main clear to Princess?", "What's my next move?" from the switch list. It never gives authority.
3. **Give authority, with a human at the desk** (1 week). It issues verbal authority the way a dispatcher does: it asks for the route, the person at the CATS desk lines it, and it confirms when the signals clear. The person at the desk can override anything.
4. **Line its own routes** (later, an owner ruling). Today agents may not command field turnouts or publish to MQTT (`AGENTS.md`), so the dispatcher setting CATS routes itself needs a written exception. It would also need its own safety rules: it never lines a route into an occupied block, and every route it sets is logged.

**Hardware (owner, 2026-11-28):** a Baofeng BF-88ST (FRS, Kenwood-style 2-pin jack) at the desk, connected by a BTECH APRS-K1 PRO cable: USB-C audio to the computer, and the cable keys the radio itself whenever the computer plays sound (auto PTT), so the software needs no PTT line. The radio's own VOX stays off; replies start with a short lead-in so the first word is not clipped, and the service does not listen while it transmits. First-day test: the Mac lists the cable as a sound device, a call from a second radio records cleanly, and a played phrase keys the radio.

**Transmit rule (owner, 2026-11-28):** transmissions stay brief and are never started by the dispatcher. It replies by voice only to a call it has just heard addressed to it (a human request, which the owner does not count as an automated transmission); it never broadcasts or calls first. One short reply per call, anything longer goes to the screen at the desk; a mute key at the desk stops all transmitting; every reply is logged with the call it answered. 95.587(c) allows automatic FRS replies to a request for location data; the rule text for voice was not confirmed (the other sections could not be read). Stage 4 (lining routes) still needs the owner's exception.

**Owner decisions:**
- ~~the radio and push to talk~~ settled above; the channel and privacy code for the railroad;
- whether it runs on the Mac or the Pi;
- which operating rules it follows (CTC with verbal authority, or track warrants on the parts of the layout without signals).

Before buying hardware, check the FCC Part 95 rules for connecting a computer to an FRS radio and for automated voice on FRS.

**Risks:** speech recognition on a noisy channel with railroad words, delay between the call and the answer (aim for under 3 seconds), the API cost of each session, and how crews feel talking to a machine. Stage 1 measures all of these before anything depends on them.

**Links:** the dispatcher's clerk idea from the first list (a read-only train sheet); with the signal twin (B), stages 1 and 2 could be tested on virtual trains first.

## G. Fleet performance cards

**Owner, 2026-11-28:** parked until there is more speed-matching data; revived with that effort.

**The idea (owner, 2026-11-28):** speed-match the rest of the fleet, and give every locomotive a card on the website: its speed curve by throttle step, the decoder CVs changed, which units it can run with as a pair (MU), and when it was last matched. The roster then shows which locos need attention.

**What we have:** the speed-matching tools and runbook ([speed matching](../../../../wiki/projects/speedmatching.md)), the 2121 and 2738 profiles, and their page [`www/ai/speed-runs.html`](../../../../www/ai/speed-runs.html), which is the model for each card. Since the ADR-025 amendment (2026-11-28) a run may line its own route through JMRI once its tools are built, so the owner only places the loco.

**Steps:**
1. Teach the speed-matching jobs to line their own route under the ADR-025 conditions, with a test for each.
2. A card per loco built from its run's profile and CVs, and a fleet page beside the roster.
3. Run the fleet one loco at a time; each run publishes its card.

