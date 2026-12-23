# Folder rules: background

The folder `AGENTS.md` files (`tools/`, `jmri/build/schematic/`, `jmri/`, `cats/`, `ops/hart-ops/`) hold what an agent must know before it edits a file there. This page holds the how-to and the background that used to sit in them. The rulings themselves are in [`wiki/rulings.toml`](../../wiki/rulings.toml).

## Machine labels: dev, uat, prod

Internal docs name a machine by its role, not by make or model.

| Label | Role | Today |
|-------|------|-------|
| dev | Holds the main checkout; agents edit here, and PanelPro and screenshot jobs run here | The Mac |
| uat | The test machine: heavy checks (`make remote`, `win_run.sh`), a second ssh client of the Pi | The Windows box and its WSL |
| prod | The layout hosts that run JMRI and CATS on the railroad, and the public website | The Pi, and the web host |

"UAT" is also the stage where the owner accepts an STS change before it goes live (`sts-live` skill); that copy runs on dev. Command names, file names and output strings (`win_run.sh`, `make capacity`'s `windows:` line, `RPi-JMRI.local`) keep their real names, because commands read them. Public pages say "one computer holds the master copy".

## Schematic and panel builders

- **Frozen geometry (R9, ruled 2026-11-16).** Approved track geometry is frozen during label work: grid, rows, cuts and anchors stay put, and a label step must not change a track coordinate (check it). If labels do not fit, change the label approach or ask; never stretch the layout, and do not turn an observation in a hand-off into a layout change unasked. It followed a staging panel that was spread to fit readouts: "an awful regression from the schematic ... The sizing was good, positioning of some labels was bad, but the layout did not need to be reworked this bad and I'm afraid plugin decisions were impacted by those changes."
- **Label placement is free (ruled 2026-11-15).** Labels, readouts and station buttons go anywhere that fits cleanly: take ranked candidate spots with a hard no-overlap check and use the first clean one. Do not ask for a side or spot rule. "the placement doesn't matter so long as everything fits cleanly. sometimes the tracks are too short or are curved for your question to have a straight answer."
- **Main and upper are the agent's to decide (ruled 2026-11-24/25).** Their names and devices are not fixed; only staging must match exactly, with names, outputs and rows byte-identical. On a conflict that touches only main or upper, pick a strategy, record it in the PR and go on ("If a conflict impacts main/upper you should be able to decide a strategy and continue"). A main or upper fingerprint change still needs the owner's approval; list the visible change.
- **Physical distances feed, the approved schematic ends (ruled 2026-11-14).** Measured distances (timed switch positions, block lengths, plan geometry) serve speed profiling, Operations Pro and the to-scale plans, and may influence the schematic, the Layout Editor panel and the CATS panels. The approved sheet stays the end product. Update `cm_from_first` in `jmri/layouts/hart/data/schematic/*.plan_overrides.json` from `block_lengths.csv` only with a regenerate-and-compare; if the look moves, restore it through the layer 3 preferences and leave the distances as they are. Do not commit a redrawn schematic the owner has not seen.
- **DCC name versus address (ruled 2026-11-20).** A DCC twin's name ("DCC Switch 101", `MTTnnn`) follows the switch number; its address is the `dcc` column (staging Switch 1-39 use 100-119, main 120-135, upper 136-158, assigned in order by `build_device_map.py`). So "DCC Switch 101" has address 120 (`MTT120`), and address 101 is staging Switch 3 (`MTT101`). Give both ("main Switch 101's DCC twin, address 120 (MTT120)"); never write "DCC 101" for a switch number. "be careful when using DCC address with the switch name".
- Check facts from the source files (the AnyRail plan, the data CSVs) before a geometry build, and take timings from logs before re-running a slow job.
- Approval fingerprints: the `panel-approval` skill. AnyRail readers and exports: [`jmri/build/anyrail/README.md`](../../jmri/build/anyrail/README.md).

## JMRI

- Scripts with the most need of tests start at `jmri/scripts/signal_coordinator.py` and `jmri/layouts/hart/scripts/panel_status.py`.
- Parked features (Entry/Exit, the Dispatcher System with its occupancy lamps, stations and yard throats, the USS CTC machine) live in `jmri/layouts/hart/parked/`, their scripts in `archive/code/parked/`. Do not list or fix them; their rules for the day they return are in [`docs/parked/UNPARK.md`](../parked/UNPARK.md).
- Launch or "fix paint" scripts never command field turnouts or publish `track/cmd` (R74).
- **LCOS bridge (R12).** `serial_to_mqtt` runs on the Pi as the `lcos-bridge` systemd service (`~/lcos-bridge`, `./bridge start|stop|status|log`). A lab test that needs the Nano's port stops it first and starts it again before the turn ends.
- **Signal Mast Logic (R10, ruled 2026-11-16).** JMRI's own discovery (stock Discover, Stage 1 in a sandbox rehearsal) is the reference. Judge signal logic by what it stores, not by a home-made SML model, and build no SML prediction tool; raise a disagreement only when the owner finds one ("I'd prefer to go with SML discovery if that makes things work more correctly, if I find a disagreement later we can discuss it"). The earlier model disagreed with discovery and failed on the hand-drawn tables, so its red results meant nothing.
- **Staging masts (ruled 2026-11-17).** They are all virtual. Gained or lost SML pairs among them need no review: take stock discovery, mention the pair count in one line at most, and ask nothing.
- **Operations.xml.** `jmri/layouts/hart/operations/Operations.xml` is the master, and the deploy installs it on every host. `mainMenu` and `closeOnSave` on `<settings>` stay true (the owner's "Add Operations to main menu" and "Close window on save"); a false silently reverts the setting on each deploy, as after the 2026-11-02 rebuild. If Operations vanishes from PanelPro's menu bar, check these two first; the entry appears only after a restart.
- New track is Mainline Yes (`mainline="yes"`) at geometry 1:1; Hart has no `export_options.json`.

## CATS

- Upstream source: [Kb0oys/cats](https://bitbucket.org/Kb0oys/cats/src/master/). `./cats/scripts/fetch_cats_src.sh` clones it into `tools/cats/src-repo/` (gitignored); read the Java there (`cats/src/cats/layout/items/TrackGroup.java`, ...).
- Do not `jar xf` or decompile `cats.jar` or `designer.jar` into `cats/` or the repo root: that dumps `.class` files next to the panels and is not source. `javap` on `/Applications/JMRI/cats.jar` is a last resort; its output stays in the scratchpad.
- The runtime is the stock 3.2 zip, with no overlay. Compensate outside CATS rather than patching it (R10).
- The deploy is in `tools/hosts/`; the host scripts under `cats/scripts/` that `tools/hosts/live_paths.txt` lists ship from there.

## Code under tools/

- Name a bigger cleanup in the report instead of starting it.
- Subagent edits use the Edit or Write tool, not a `python3 -` or `-c` script.
- Git in your own worktree (what a subagent may run, `git restore`, the submodule): [`wiki/AGENTS_GIT.md`](../../wiki/AGENTS_GIT.md), "Claude subagents".
- Heavy checks run off dev with `make remote CMD="./factory/check.sh"` (a commit origin lacks goes as a git bundle; never for `panelpro-test`, screenshots or deploys); a local full run takes a slot from `make capacity`. Test folders run with `make test TESTS="<folder or file> ..."`: a heavy slot on dev, or the uat box when dev is busy (its heavy slot is taken, or the load is over its core count) and a slot is free, pushed or not, with nothing uncommitted; one quick test file runs directly.
- **The repo's Python.** `.python-version` names the version; `make venv` builds `~/.cache/hart/venv-<version>` (outside the repo, shared by every worktree; `HART_VENV` overrides) from `requirements.txt` (PyMuPDF is installed with --no-deps). Make recipes run `$(PY)`, which is that venv's python, and scripts start others with `sys.executable`, never a bare `python3`: Homebrew can relink `python3` to another version at any install. `make ready`, `land` and `check` stop with one line naming the fix when the Python or a pin is wrong.
- **Why the repo is not installed.** An editable install, a `.pth` file or a fixed `PYTHONPATH` names one checkout, so a worktree's script would import the main checkout's code; Homebrew's `python3` also refuses installs (PEP 668). A script finds its own checkout with the standard hartlib line, takes the root from `hartlib.root.REPO_ROOT` (never `Path(__file__).parents[N]`) and reaches another folder with `hartlib.root.use("factory/audit")` (never `sys.path.insert`). `check_habits.py` ratchets both (`root-climb`, `path-edit`).
- `check_habits.py` holds the number of comments to the base; a comment that starts `# why:` is not counted. Use it for a reason the code cannot show, such as an import order that matters, never to narrate.
- Habits the 2026-11-26 review found, to avoid (`factory/audit/check_habits.py` ratchets some of them): copying a helper instead of reusing it; `str(exc) from None` (chain `from exc`); `sys.exit` in library code; dates or edit history in comments (decisions go in `wiki/`); tests that search source instead of running it; bare dicts or tuples for records (dataclass, TypedDict, NamedTuple, `Literal`); annotations mypy would reject; `exec` or `globals()` parts instead of real modules.

## Cleanup

- Keep every test that states an owner rule on the built panel; cut only tests that repeat built values.
- Delete a file only when nothing reaches it and no living page explains it; young files tied to live projects wait. Session transcripts and shell history are evidence, never quoted publicly; keep the two-month age test before deleting code.

## hart-ops

- `bin/cars` adds cars and publishes them; the flow is in `wiki/pipelines/car-workflow.md`. `data/car_queue.csv` tracks which new cars still need a card, STS or Operations Pro. `HART_CAR_IMAGES_FINAL` is the local path to `CarImagesFinal/` (not in git).
- The `car-cards` and `operations-pro` plugins are off by default: enable one for the task with `--scope local`, say so, and disable it after.
- Session scripts live in `external/sts-helpers` (a submodule of the hart repo). Its seed is retired here (2026-12-09): nothing in hart reads it, and `make drift` compares the car master with the live STS directly.
- `sts/sts_snapshot.py` reads the live STS (GET only, through the sts-helpers client and readers) into the built folder `data/sts_snapshot/` and compares it with the STS-shaped masters: `make sts-snapshot`, `make sts-review`. It never writes to STS. `sts/sts_push.py` pushes the masters to a stack through the same client: `diff` (read-only, the default), `apply` (one confirmed write at a time; the sts-docker #23 routes use the admin token in `STS_ADMIN_TOKEN_FILE`, the rest the editor token), `review` (`make sts-review`, after a session).
- Created documents live in the hart repo's `docs/` (publications in `docs/ops/`, ADR-010); the scripts in `publications/` generate them. The car-card print archive (`ops/hart-ops/docs/print/`) and the documents about this package's code and data stay in `ops/hart-ops/docs/`.
- Golden car: NW32800, `tests/golden/NW32800.docx`. Do not commit `CarImagesFinal/`, `Images/`, `card_pipeline/output/` (except golden in `tests/golden/`) or `.venv/`.
- ADR-013 (`wiki/decisions/ADR-013-car-repository.md`) holds the car repository decision.
