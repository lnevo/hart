# Brief reference for code agents

Read by a code agent whose brief points here. Not a skill.

## Quality (code only)

1. Clear domain errors, not raw exceptions.
2. No silent fallbacks (guessing, defaulting, skipping).
3. Invariant checks after mutations.
4. Inputs validated up front.
5. No duplicated helpers or per-call rebuilds.

Test the error paths. Check your whole diff against these five before reporting. Reviews here keep finding: paths (symlinked worktree mirrors such as media/ and ops/car-cards/, cwd-relative names, ../ and ./ segments), git or subprocess failures shown as tracebacks, graph or tree walks (shortest level first, cycles), Markdown parsing (wrapped paragraphs, code fences, HTML comments, multi-line list items, lines that start with bold), links copied into another file without rewriting, and checks that compare more than they claim. Test the ones that apply. Also the habits in `tools/AGENTS.md`.

## Checks

Single tests while iterating; `make static` (about 20 s) before `make ready`, which runs the gates ([`merging.md`](merging.md), "No failed PRs"). Never a local full `./tools/check.sh`. Take timings from logs, not re-runs. The static checks enforce: no script outside hartlib reads a layout data file (data-readers); every new script or file in an output folder gets a map box through `make map` (pipeline-map-coverage); Python files stay under their size limit (py-sizes); plain writing (ai-speak, public-text).

**Remote run budget** (owner, 2026-11-25, "Do we need to run so many?" after six runs in one stage). One full `make remote CMD="./tools/check.sh"` per PR; a second only to confirm a fix or to prove a skip change (the same commit twice). No `FULL=1` unless no other run ran every job. Stop a superseded run instead of letting it finish. The box has 2 slots shared by every session, and CI runs `check.sh` anyway. Put this budget in every brief that may run `make remote`.

**Keep the whole log** (owner, 2026-11-25, "let's not have a remote run not leave us details"). Save the output of `make remote`, a full `check.sh` and `make panels` to a file (`> <scratchpad>/<lane>-remote.log 2>&1`), then grep it for `--- .* FAILED` and `ALL PASSED`; never keep only the tail. Name the log path in the report. A run that kept 6 lines left the failing job unknown and the 20-minute run was repeated. `make remote` also saves its own copy (`docs/pipeline-map/checks-and-remote.md`).

## Run budget

A subagent stops at its turn limit, `maxTurns` in its `.claude/agents/*.md` frontmatter (30 to 80); `tools/agent/friction.py` counts the "stopped at its N-turn limit" stops. Each brief estimates the lane's tool calls; a lane expected to pass about 70% of its agent's limit is split in two. The lane runs `make ready` at the end of each stage, so a stop loses one stage at most, and reports at about 90% of its limit with what is left, not at the limit.

A data change and the tests or expected files it breaks ship as two stages (hart-55's retro, 2026-11-28: a lane that did both used 83 of its 80 calls, and 26 of its 27 failed remote jobs were tests still pinned to the old counts). Before a remote run, run locally the tests that read the changed data files (`python3 tools/ops/pipeline_query.py node <path>` names them). Never push to a PR while it waits in the merge queue: each push restarts its check.

## Review (code only)

After `make ready` opens the PR, run `/code-review medium` (high for the code `/done` step 3 names) on it, send each finding through `finding-verifier`, fix what it confirms with a test each, and ship every fix in one more `make ready` run, since every push restarts the ~7-minute GitHub check. List the findings and what you did with each in the report.

## Traps every code brief names

- A dataclass in a module loaded by path without `sys.modules` fails: use a NamedTuple or TypedDict, or register the module.
- Tests name layout data files through the hartlib constants, never literally.
- When code changes from SystemExit to a named error, update every test that asserts SystemExit (grep every test folder).
- A `checks.toml` `quiet_inputs` list keeps the order `test_manifest_scans` expects.
- The Windows box's venv does not follow `requirements.txt` by itself; a new package is installed there by hand.
- A worktree-isolated subagent gets no submodules (init is blocked for it, and copying the plugin in or aiming git at another worktree is refused), so a change that needs `external/model-railroad-skills` (Layout Editor label options, `le_labels.py`) is made in the coordinator's own `make wt` worktree (which may need `git submodule update --init`), or the brief must not need the plugin.
- A cleanup or fix lane checks its changed files against the grade habits in `AGENTS.md` (Scripts) before `make ready`; a lane that lowers the report card is not done. Parked code is not graded (`wiki/report-cards.md`, Code quality).
- Run a test that reads the private AnyRail plan once with `ANYRAIL_PLAN` set to a missing path before the push; it must skip, not fail.
- Review agents report to their coordinator, not to `main`.

## Brief template

Write the attribution file first ([`handoff-notes.md`](handoff-notes.md), Ship).

```
Repo: <path>. Read AGENTS.md first and follow it.
Worktree: your isolation worktree; its branch becomes agent/claude/<topic>
  when make ready gets BRANCH=agent/claude/<topic>.
Claim: <page in wiki/projects/, or none>. First, in your worktree:
  python3 tools/ops/orient.py claim <page>; in your last commit, orient.py unclaim <page>.
Goal: <one or two sentences>. Already ruled out: <...>.
Run budget: about <N> tool calls of this agent's <maxTurns>-turn limit (split the lane
  if N passes 70% of it). make ready after each stage; at about 90% of the limit, stop
  at a clean point and report what is left.
Scope: <paths you may change>. Do not touch: <paths other agents own>.
Scratch: put your files (PR body, logs, scripts) only in <scratchpad>/<topic>/;
  the scratchpad is shared by every agent of this session.
Code only: read .claude/skills/coordinate/brief-reference.md and check your whole
  diff against it before reporting.
Gates and close: finish with, in your worktree,
  make ready FILES="<files, by name>" MSG="<conventional message>" TITLE="<PR title>"
    BODY_FILE=<scratchpad>/<topic>/body.md BRANCH=agent/claude/<topic>
  It runs the gates, pushes and opens the PR. If it stops, fix what it names and
  run it again. Never a local full ./tools/check.sh. Do NOT merge.
Review fixes: ship them all in ONE make ready run.
Progress (required): append one line per milestone, blocker or failed check to
  <scratchpad>/progress/<topic>.log, format "HH:MM <topic> step done/total ETA note"
  (time from date +%H:%M). Interval: <start and end only | every 3 min | every 5 min>;
  with no milestone, write "still on step X, why, new ETA". Log before and after a
  long command (check.sh, make remote, a build) with its expected duration.
Report: PR number, full head SHA, remote log path, files changed, checks and where
  they ran, what was skipped, failed, left or not checked.
```
