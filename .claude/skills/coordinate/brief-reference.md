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

**Remote run budget** (owner, 2026-11-25, "Do we need to run so many?" after six runs in one stage). One full `make remote CMD="./tools/check.sh"` per PR; a second only to confirm a fix or to prove a skip change (the same commit twice). No `FULL=1` unless no other run ran every job. Stop a superseded run instead of letting it finish. Put this budget in every brief that may run `make remote`.

**Keep the whole log** (owner, 2026-11-25, "let's not have a remote run not leave us details"). Save the output of `make remote`, a full `check.sh` and `make panels` to a file (`> <scratchpad>/<lane>-remote.log 2>&1`), then grep it for `--- .* FAILED` and `ALL PASSED`; never keep only the tail. Name the log path in the report. `make remote` also saves its own copy (`docs/pipeline-map/checks-and-remote.md`).

## Run budget

A subagent stops at its turn limit, `maxTurns` in its `.claude/agents/*.md` frontmatter (30 to 80); Each brief estimates the lane's tool calls; a lane expected to pass about 70% of its agent's limit is split in two. The lane runs `make ready` at the end of each stage, so a stop loses one stage at most, and reports at about 90% of its limit with what is left, not at the limit.

A data change and the tests it breaks ship as two stages (hart-55's retro, 2026-11-28).

A lane that runs `make panels` or SML discovery and also reviews its PR is two lanes: one builds and stops at `make ready`, then a lander runs the remote check and the review (owner, 2026-12-01, after the 2R/6R lane hit its 80-turn limit before reporting). The brief states the lane's estimate.

**Checks the lane cannot reach.** A brief names every step its own `make ready` depends on and either lets the lane run it or names who runs it first. A mast change needs a fresh SML snapshot (`make twin`, then `make sml-snapshot`) before `make static`'s name-copies check and the LCOS tests pass; a brief that rules out the twin says who runs it (owner, 2026-12-01).

**Code and regeneration are two lanes** (owner, 2026-12-02, after both pin-cleanup build lanes ran out at 80 turns even in two stages). A lane that changes builder code and also regenerates what it writes (`make panels`, golden fixtures, a workbook, the device map) splits: the code lane ships its tests, then a second lane regenerates and fixes what the new outputs break. Estimates ran low by about half that night (55 estimated, about 150 used): raise a build lane's estimate by half before the 70% split test.

**Generated files are in scope.** A brief's "Do not touch" list leaves out every file the lane's own builders rewrite (the device map rewrites a column of `masts.csv`); exclude a hand-edited source, not a generated copy.

## Review (code only)

After `make ready` opens the PR, run `/code-review medium` (high for the code `/done` step 3 names) on it, send each finding through `finding-verifier`, fix what it confirms with a test each, and ship every fix in one more `make ready` run; never push to a PR waiting in the queue, since every push restarts its check. List the findings and what you did with each in the report.

## Traps every code brief names

- A dataclass in a module loaded by path without `sys.modules` fails: use a NamedTuple or TypedDict, or register the module.
- Tests name layout data files through the hartlib constants, never literally.
- When code changes from SystemExit to a named error, update every test that asserts SystemExit (grep every test folder).
- A `checks.toml` `quiet_inputs` list keeps the order `test_manifest_scans` expects.
- The Windows box's venv does not follow `requirements.txt` by itself; a new package is installed there by hand.
- A worktree-isolated subagent gets no submodules (the guard blocks init and copies), so a change that needs `external/model-railroad-skills` is made in the coordinator's own `make wt` worktree (which may need `git submodule update --init`), or the brief must not need the plugin.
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
Scope: <paths you may change>. Do not touch: <paths other agents own; not files your own builders regenerate>.
Checks this lane's make ready needs that it may not run itself: <steps, or none>
  (<who runs them, and when>).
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
Shell: write paths out; set variables at a line's start or after `;` (not `&&`, not `$(...)`).
Progress (required): append one line per milestone, blocker or failed check to
  <scratchpad>/progress/<topic>.log, format "HH:MM <topic> step done/total ETA note"
  (time from date +%H:%M). Interval: <start and end only | every 3 min | every 5 min>;
  with no milestone, write "still on step X, why, new ETA". Log before and after a
  long command (check.sh, make remote, a build) with its expected duration.
Report: PR number, full head SHA, remote log path, files changed, checks and where
  they ran, what was skipped, failed, left or not checked. At most 12 lines; review
  findings as counts ("N findings, M confirmed, fixed: ..."), never their text; long
  output goes in a file named in the report.
```
