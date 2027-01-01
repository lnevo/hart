# HART Operations Pro: what is outstanding after the build

The one list of what is still outstanding for Operations Pro after the 2026-11-02 build, for the railroad and for the plugin.

Written 2026-11-02 after the owner's review of the build on branch `agent/claude/opspro-build` (PR #120). This is the one list for Operations Pro follow-up; the main wiki carries only a pointer here. It covers what the railroad still needs, what happened to the plugin list, the other open items, and why the audit findings that remain are not a to-do.

## 1. The railroad

| # | Item | Who | When |
|---|---|---|---|
| R1 | **Done 2026-11-02:** merged and deployed. The Pi's previous files are saved in [`archive/data/operations-pi-2026-11-02/`](../../archive/data/operations-pi-2026-11-02/) | owner | next |
| R2 | Run the `Session` automation on the Pi with the plugin's live lane (`ops_install_agent`, then `ops_live_automation`), through one real session. The ordered test on copies proved the order; a live JMRI has not run it | owner with an agent | first session after deploy |
| R3 | Replace the 60 ft per spot (70 at A. Stucki) with measured spur lengths, and the halved South Yard lengths with the real split, when the main level is built | owner | main level |
| R4 | Place the 29 unplaced cars if they should enter service: 10 no-photo freight cars and HART 1776 can go to South Yard as empties; the passenger cars and cabooses need a track that takes their types | owner | any time, `place_car` |
| R5 | Watch the two Steel Plate flatcars that started loaded with no final destination: they went offline once and come back as Steel for A. Stucki. Expected, but check after session 1 | agent | after session 1 |
| R6 | Tune move counts after two or three real sessions: the STG trains' 30 moves, NVL's industry moves (8/3/4/5/5/3) and the random 50 on the IX lines were set by reasoning, not by running | agent | after session 3 |
| R7 | Keep the car repository and the roster in step as mapping section 10 proposes: `bin/cars publish` derives the Operations type from the STS code and the coke-fleet list, adds cars with no location, and `bin/cars compare` reports type, length and weight differences | agent | separate job |

## 2. The plugin

**Done 2026-11-02:** all 19 items closed in plugin 0.2.0 (PR 13, merge 99173a9), 850 tests passing, installed here at local scope. Per-fault results are in [`archive/history/opspro-build/plugin_faults.csv`](../../archive/history/opspro-build/plugin_faults.csv).

Three came out differently from this list's proposal:

- **Held spur (F7):** the refusal stays. JMRI writes `holdCustomLoads` only for a track with a schedule (Track:2935-2943), so allowing it would lose the setting on the next save. `add_industry` sets it, and the refusal now says so.
- **Engine road on a train (F10):** the refusal stays, as Edit Train offers only roster roads. The skill now puts locomotives before trains.
- **Lesson L18 was corrected:** alternates are never direct destinations (`Location.getTracksByMoves` removes them). A default car bound for a full spur overflows onto one. The skill carries that version, with the same fix: a load filter excluding E and L.

Two were not what the fault said. A same-named schedule (F13) was already refused, not shared silently; `schedule` and `share_schedule` now give a way through. `update_car type` (F17) already worked but was unlisted; it is now listed and checked.

`ops_dry_run` with `order` replaced `archive/history/opspro-build/ordered_session.py`, which is retired. On a copy of this folder the same eleven builds took seconds in one JMRI, against about six minutes chained, and nine of eleven car counts matched [`archive/history/opspro-build/ordered_session.csv`](../../archive/history/opspro-build/ordered_session.csv); the other two differed by one car, within the builder's randomness. To repeat it:

`["D749", ["NVL", "CK1"], "STG-DEMMLER", "D749 Return", "STG-SCULLY", "D749", ["NVL", "CK1"], "STG-DEMMLER", "D749 Return"]`

`order` runs each group to terminate before the next, so it does not reproduce the overlap in `Session`, where NVL and CK1 build while D749 is out and terminate after D749 Return builds. The closer test is `Session Replay` set as the startup automation on a copy, which the dry run now traces. Two sessions on 2026-11-02 ran all 13 steps with no JMRI errors: D749 13 and 21 cars, NVL 20 and 17, CK1 3 and 1, STG-DEMMLER 18 and 25, D749 Return 8 and 13, STG-SCULLY 21 and 11. Watch CK1's single car in session 2 under R6.

**Plugin 0.4.0, 2027-01-01** ([#131](https://github.com/lnevo/model-railroad-skills/pull/131)): reads railroads and build reports from JMRI 5.18 as well as 5.16, and takes a track road list that names one load type. `set_option` now turns aggressive on with Build on time, as JMRI's Settings window does; 5.18 fails every build that has one without the other. HART has Build on time off.

## 3. Also open

| # | Item | Who | When |
|---|---|---|---|
| O2 | **Done 2026-11-02:** fresh-session check of plugin 0.2.0 passed. Results are below and in [`archive/history/opspro-build/fresh_session_check.csv`](../../archive/history/opspro-build/fresh_session_check.csv) | agent | before O3 |
| O3 | Mark the plugin production: drop "in development" from its README and any marketplace text, ship it as one PR on the plugin repo, then test a marketplace install | owner decides | when ready |

### O2 result

Plugin 0.2.0 (99173a9) was installed from the GitHub marketplace into an empty scratch project at local scope, then removed. Nine fresh `claude -p` sessions on Opus 5.5 each asked one plain question about their own copy of the showcase railroad. The live tools were left unapproved, so nothing could reach a running JMRI.

- **The plugin engaged on all eight Operations questions.** The skill loaded in seven; the eighth went straight to `ops-diagnoser`. It stayed out of the Layout Editor control question.
- **`ops-diagnoser` ran on both report questions.** It ran in 2 of the 4 questions about reports or failed builds, against 3 of 5 last time. The other two were what-ifs answered in the main session. The sample is too small to call this a change.
- **Tool choice fit each question:** `ops_why_not` for a car, `ops_audit` for a railroad, `ops_plan` before `ops_apply`, `ops_dry_run` with `order` for a hand-off and `ops_backup_now` for a backup. Only two plugin tool calls failed, each on a guessed argument, and both sessions recovered.
- **Answers:** q1 and q5 match the showcase guide, and q3 and q4 name the same two stuck cars. The rest were not checked independently.

Two points for O3, neither fixed here:

- **Choices made without asking:** q6 applied a change with its own choices, including an edit to Grocery Dock's existing schedule, and reported them afterwards. A `-p` session has nobody to show a plan to, so this does not show what an interactive session would do. It is worth watching there.
- **Large results:** several sessions tried to parse saved tool output with `python3`, which needed approval here and would prompt a user on default permissions. Smaller default output would avoid it.

## 4. The audit findings that remain

Nothing here is a defect. They stay because of decisions the owner confirmed.

| Rule | Count | Why it stays | Goes away when |
|---|---|---|---|
| type-no-track | 5 | Baggage, Coach, Combine, Dining and Observation exist for the unplaced passenger cars (D24) | R4 places them on a track that takes the types |
| car-unplaced | 29 | Cars STS does not position start with no location (D24) | R4 |
| route-stop-dead | 1 | CK1's Scale stop weighs the coke pull and does no work (D1) | never; it is the design |
| train-not-on-list | 4 | D749 only sets out and D749 Return only pulls at Demmler; only CK1 pulls K-1 and K-2 (D9) | never; they are the restrictions |

If the passenger cars stay unplaced for good, the five `type-no-track` errors can be silenced by giving S-R those five types, which costs nothing while the cars have no location.
