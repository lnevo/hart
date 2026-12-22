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

Single tests while iterating, and the pre-ready checks below before `make ready`; CI runs the static checks; `make static` (about 20 s) is an optional local run, and `make ready` runs only the public-text check ([`merging.md`](merging.md), "No failed PRs"). Never a local full `./factory/check.sh`. Take timings from logs, not re-runs. The static checks enforce: no script outside hartlib reads a layout data file (data-readers); every new script or file in an output folder gets a map box through `make site-data` (pipeline-map-coverage); Python files stay under their size limit (py-sizes); plain writing (ai-speak, public-text).

**Remote run budget.** One full `make remote CMD="./factory/check.sh"` per PR; a second only to confirm a fix or to prove a skip change (the same commit twice). No `FULL=1` unless no other run ran every job. Stop a superseded run instead of letting it finish. Put this budget in every brief that may run `make remote`.

**Keep the whole log.** Save the output of `make remote`, a full `check.sh` and `make panels` to a file (`> <scratchpad>/<lane>-remote.log 2>&1`), then grep it for `--- .* FAILED` and `ALL PASSED`; never keep only the tail. Name the log path in the report. `make remote` also saves its own copy (`docs/pipeline-map/checks-and-remote.md`).

## Run budget

A subagent stops at its turn limit, `maxTurns` in its `.claude/agents/*.md` frontmatter (read it there; it changes). Each brief estimates the lane's tool calls; a lane expected to pass about 70% of its agent's limit is split in two. The lane runs `make ready` at the end of each stage, so a stop loses one stage at most, and reports at about 90% of its limit with what is left, not at the limit.

A data change and the tests it breaks ship as two stages (hart-55's retro, 2026-11-28).

**Every brief carries the Run budget line**, a read-only one too (advisor, repo-auditor, a review): 17 of the 18 turn-limit stops from 2026-12-01 to 12-07 came from briefs with none, five of them read-only surveys. A survey of "every" rule, check or file names how many it reads, or splits by area. A stopped lane is launched again with only what its report says is left, never the same brief: one generator lane stopped twice on one brief (AX-L2). Launch that rest as a new agent, not by messaging the stopped one: a resumed agent re-reads its whole context every turn, and the long runs are where the tokens go (the four building agents' limit went from 300 to 200 on 2026-12-09, after six code-sweep lanes of 140 to 360 turns took about two thirds of schematic-builder's tokens).

A lane that runs `make panels` or SML discovery and also reviews its PR is two lanes: one builds and stops at `make ready`, then a lander runs the remote check and the review. The brief states the lane's estimate.

**Checks the lane cannot reach.** A brief names every step its own `make ready` depends on and either lets the lane run it or names who runs it first. A mast change needs a fresh SML snapshot (`make twin`, then `make sml-snapshot`) before `make static`'s name-copies check and the LCOS tests pass; a brief that rules out the twin says who runs it. A lane that must fix a failure only the lead can reproduce (a `gh api` call, a host or a deploy, which the subagent guard refuses) gets the reproduction in its brief: the command and its exact output. PMR-L7's first pass, without it, fixed the wrong layer (2026-12-11).

**Code and regeneration are two lanes.** A lane that changes builder code and also regenerates what it writes (`make panels`, golden fixtures, a workbook, the device map) splits: the code lane ships its tests, then a second lane regenerates and fixes what the new outputs break. Estimates ran low by about half that night (55 estimated, about 150 used): raise a build lane's estimate by half before the 70% split test.

**Generated files are in scope.** A brief's "Do not touch" list leaves out every file the lane's own builders rewrite (the device map rewrites a column of `masts.csv`); exclude a hand-edited source, not a generated copy.

## Review (code only)

After `make ready` opens the PR, run `/code-review medium` (high for the code `/done` step 3 names) on it, save the findings as a JSON list of `{file, line, summary, failure_scenario, severity}` and run `make triage PR=N FINDINGS=<file>` with `run_in_background`. The list holds correctness findings only: a point `/code-review` gives as a cleanup, style, naming or wording note goes in the report as a note, not in the list; a broken repo rule, quoted with its file, stays in the list. Write each `failure_scenario` with the concrete input from the review and the caller, command or data row it comes from (`file:line`); when the review gave none, write "no input given" and keep the finding, since the verifier decides. Each `failure_scenario` also quotes the line at `file:line` as it reads at the PR's head (`gh api "repos/{owner}/{repo}/contents/<path>?ref=<headRefOid>" -H "Accept: application/vnd.github.raw"`, not an earlier commit's diff) and names where stated intent was looked for (the comments and tests around the line, the PR body, the project page's Lanes table, `wiki/rulings.toml` and the ADRs it touches) and what it found, so the verifier can rule on it. A finding that intent or a later lane may cover stays in the list. Only a finding on a line the PR deletes, with no surviving caller or test that the deletion breaks, goes in the report as a note with the deleted line. A broken repo rule always stays in the list. (Lane AX-4: of 120 WRONG verdicts, 49 were stated intent, a later lane's work or a line not at the head.) Wait for triage to end (a few findings outlast a foreground call; lane agents cannot launch `finding-verifier` themselves; never dismiss a finding by your own reading), fix what `~/.cache/hart/triage/<N>/fix-brief.md` confirms with a test each, and ship every fix in one more `make ready` run; never push to a PR waiting in the queue, since every push restarts its check. List the findings and what you did with each in the report.

## Every agent (the agent files link here)

**Editing agents** (process-engineer, tool-fixer, data-lane, schematic-builder, site-builder, docs-keeper):
- Edit files with the Edit or Write tool, never a `python3 -` or `-c` script (`tools/AGENTS.md`).
- Ship with `make ready TITLE="<title>" BODY_FILE=<PR body file>` in your worktree (no `NAME=value` in front, no `make -C`). It stages every changed file by name, names the branch `agent/claude/<worktree folder>` (FILES=, MSG= and TOPIC= override), commits, merges `origin/main` only when needed, checks, pushes, runs the plan checks on dev when a change feeds a check that reads private files and `make remote` only with REMOTE=1 (a full change opens as a draft and GitHub's check is the gate) and opens the PR. Report the PR number, the full head SHA and the remote log path. Never merge, deploy or act on a host: `subagent_guard.py` blocks those and a gh write. Only the lead lands ([`merging.md`](merging.md)).
- The close-out (`/done`) belongs to the main session.
- Before `make ready`, run the existing unit tests of every module you touched; CI runs them later and a red costs a re-push. The guards run in CI and at `make land` only. Report "pre-ready checks run: yes/no and what they caught" in your hand-back, so the desk can count it.
- Site code names no factory or wiki path and no data file, and no table grows in code (use a CSV); the boundaries, hand-tables and data-readers guards stop it.
- When the brief asks for a review, follow "Review (code only)" below, then stop at `make ready` and report `ready #N <head>`.
- Keep `.claude/progress/<agent>-<topic>.md` in your worktree: each stage with the time (`date +%H:%M`), what is left, and your report at the end, so a stop loses nothing (a stop hook asks for it). The sweep and make land keep it; before you remove your own worktree, copy it to the main checkout. If the job is bigger than the brief, stop at a clean point and say what is left.
- When a guard refuses a command, stop and report the guard, the command and the reason; never wrap it or loosen the guard.

**Read-only agents** (advisor, archive-researcher, finding-verifier, panel-tracer, repo-auditor, site-reviewer, voice-reviewer): change no tracked file, leave no scratch output in the repo, never commit, push or deploy, and act on no host (the guard allows only the read-only `ssh` commands it lists). Keep no progress file (you have no Edit or Write tool, and the stop hook asks a read-only agent for none): your final report is the note, with what you did, what you found and what is left; the launching session writes `.claude/progress/<agent>-<topic>.md` when it must outlive that session. If the job is bigger than the brief, stop at a clean point and say what is left.

## Traps every code brief names

- A dataclass in a module loaded by path without `sys.modules` fails: use a NamedTuple or TypedDict, or register the module.
- Tests name layout data files through the hartlib constants, never literally.
- When code changes from SystemExit to a named error, update every test that asserts SystemExit (grep every test folder).
- A `checks.toml` `quiet_inputs` list keeps the order `test_manifest_scans` expects.
- The Windows box's venv does not follow `requirements.txt` by itself; a new package is installed there by hand.
- A worktree-isolated subagent gets no submodules, so a change that needs `external/model-railroad-skills` is made in the lead's own `make wt` worktree (run `make wt-submodules` there first), or the brief must not need the plugin.
- A cleanup or fix lane checks its changed files against the grade habits in `AGENTS.md` (Scripts) before `make ready`; a lane that lowers the report card is not done. Parked code is not graded (`wiki/report-cards.md`, Code quality).
- Run a test that reads the private AnyRail plan once with `ANYRAIL_PLAN` set to a missing path before the push; it must skip, not fail.
- Review agents report to the lead that launched them, not to `main`.
- When a hook or harness check refuses a command, stop and report it; never wrap it in a script.

## Brief template

Write the attribution file first ([`handoff-notes.md`](handoff-notes.md), Ship).

```
Repo: <path>. Read AGENTS.md first and follow it.
Worktree: your isolation worktree; its branch becomes agent/claude/<topic>
  when make ready gets BRANCH=agent/claude/<topic>.
Claim: <page in wiki/projects/, or none>. First, in your worktree:
  python3 factory/repo/orient.py claim <page>; in your last commit, orient.py unclaim <page>.
Goal: <one or two sentences>. Already ruled out: <...>.
Practices: follow the brief practices in .claude/skills/coordinate/lead-and-workers.md.
Run budget: about <N> tool calls of this agent's <maxTurns>-turn limit (split the lane
  if N passes 70% of it). make ready after each stage; at about 90% of the limit, stop
  at a clean point and report what is left.
Scope: <paths you may change>. Do not touch: <paths other agents own; not files your own builders regenerate>.
In flight (R54): before the first edit run make inflight: it lists the files other open PRs
  and live worktrees change, with their owners. Leave those files alone unless this brief
  names them; if you change one, name its owner and say why in your report.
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
  run it again. Nothing goes in front of make ready (no NAME=value, no env): the
  subagent guard refuses it, and the attribution comes from the file the lead
  wrote. A run past 600 s: make ready BG=1 ..., then make ready-wait (make panels
  BG=1, then make panels-wait, the same). Never a local full ./factory/check.sh. Do NOT merge.
  Each further PR from this worktree: make ready ... NEW_PR=1 TOPIC=<next topic>
  (a new branch, its PR stacked on the open one); if the first PR lands with SQUASH=1,
  the stacked lane runs make sync-main before its next make ready.
Review fixes: ship them all in ONE make ready run.
Full test run while the Mac heavy slot is busy: ship a checkpoint with make ready (it
  commits and pushes), then run make remote; do not run make test on the Mac.
Shell: write paths out; set variables at a line's start or after `;` (not `&&`, not `$(...)`),
  never in front of make ready, make sync-main, git or gh.
Progress (required): append one line per milestone, blocker or failed check to
  <scratchpad>/progress/<topic>.log, format "HH:MM <topic> step done/total ETA note"
  (time from date +%H:%M). Interval: <start and end only | every 3 min | every 5 min>;
  with no milestone, write "still on step X, why, new ETA". Log before and after a
  long command (check.sh, make remote, a build) with its expected duration.
Report: PR number, full head SHA, remote log path, files changed, pre-ready checks (yes/no, what they caught), checks and where
  they ran, what was skipped, failed, left or not checked. At most 12 lines; review
  findings as counts ("N findings, M confirmed, fixed: ..."), never their text; long
  output goes in a file named in the report.
```

## In flight

The `lane` workflow adds the brief's "In flight" line itself. The edit guard warns once per file an agent edits there.

## Outside crew

Outside crew (Grok, Codex, Neon) run one-shot jobs from a job folder: `brief.txt` in, then the result and `run.log`. The launching lead checks the result. Crew never read hand-offs and never touch `~/hart`, git, hosts or MQTT. Every brief keeps the first-line fence. Every brief also carries the sender's context percent.
