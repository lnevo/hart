# Process reset (2026-12-04)

Status: done (2026-12-07)

Goal: Cuts the agent rules to a few that checks and hooks enforce, with code quality measured and only allowed to improve. Lanes ship through workflows, and the dashboard shows the owner the work and the decisions waiting.

The owner, 2026-12-04: rules keep going unfollowed, there are too many of them, many are old or irrelevant, and the code base keeps growing. Goals: add a skill without a word budget, excellent code quality, the best agent experience, and a fast, efficient software factory. This page replaces the hand-off `.claude/progress/process-turns-rules-handoff.md` (from hart-1e) and takes a fresh look at it. The LCOS node re-plan waits on lanes P-L1 to P-L3.

## Owner's choices (2026-12-04)

- **The agent decides the process.** The owner judges results and is asked only about safety, live writes and new looks.
- **Prune `tools/audit/` by evidence:** delete a check that caught nothing real in about 60 days and guards no safety rule. Every deletion is listed in its PR with its catch count. This reverses the 2026-11-29 "not chosen" in [slim-down](slim-down.md).
- **GitHub enforces the merge order**, not our own queue. The repo is owned by a user, which GitHub's merge queue does not support, so the fallback is a branch rule that requires branches to be up to date, plus auto-merge.

## Principles

1. A rule a machine can check becomes a check or hook, and its prose is deleted. Prose stays only for judgment calls.
2. Context loads only when needed: `AGENTS.md` is a short index; detail lives in skills and folder `AGENTS.md` files, which load when their work starts. No word budget.
3. Every check has to justify itself with what it catches. A check that never fails is removed.
4. Agents run to completion and their work survives a stop.
6. A correction fixes the work, not the rules (owner, 2026-12-04: "a lot of times I'll tell you something or make a correction and those become rules. We need to prevent that"). A rule is written only when the owner says it stands ("always", "from now on", "never"), and then it is a row in `wiki/rulings.toml` with an enforcer. The `rulings` check fails any new `(owner, date)` mark outside the registry. Today there are 255 such marks in markdown and 41 code files; lane P-L8 sorts and prunes them.
5. Concurrency follows capacity, not a number in prose (owner, 2026-12-04: "the process needs to be flexible"). The cap of 3 was about load; light work can run 8 agents, and more compute may come. A capacity tool reports free slots from the cores, the load and the remote workers, and heavy jobs take a slot from it. Adding a machine raises the limit with no rule edit.

## Design (advisor on Fable, 2026-12-04; `.claude/progress/advisor-*.md`)

- **One home per rule, at the lowest layer that can hold it:** a hook, check, lock or tool default; then the tool's own error text; then the skill, agent or folder `AGENTS.md` of that work; then the root `AGENTS.md`.
- **Root `AGENTS.md`:** about 450 words, with no cap. A line is there to orient or route, or it cites a ruling id of kind safety or owner judgment.
- **`wiki/rulings.toml`:** owner rulings and safety rules only, 30 to 50 rows. Each row has id, date, kind, text, scope, enforcer (hook, check, test, tool or judgment) and motive. The `rulings` check (diff-scoped) requires that:
  - every enforcer named exists;
  - a new `(owner, date)` mark cites a live id;
  - a removed row or a lost enforcer goes to `[[withdrawn]]` with a date;
  - a ruling with a number has a check or test.
  `ready.py` requires a `Rulings:` line in the PR body.
- **A check fails a PR only for what that PR did.** Totals, rollover dates and usage go to a report, never a gate. Each skill description is held to 60 words, with no shared total.
- **Hooks:**
  - Every block rule has an id and a "Do instead" command, which a test enforces.
  - A repeat block within 10 minutes says to stop.
  - The log keeps the first 300 characters of the blocked command.
  - `subagent_guard` drops its variable resolution: an expansion blocks only in the program or subcommand word.
  - SessionStart says "the main checkout is read-only; `make wt TOPIC=`".
- **Skills:** `whats-left`, `session-lifecycle` and `owner-preview` stay. They are short runbooks for rare events, and with no budget an unused skill costs only its description; folding them would load their text into larger skills every time (agent's call, P-L3b). `coordinate` keeps lanes; `dashboard` keeps the portal and report cards. Agent boilerplate moves into `ready.py`'s usage text and the brief template.
- **Cursor:** `.cursor/` is generated from the Claude hooks, commands and skills, and Cursor runs the Claude hooks through an adapter (ruling R53, 2026-12-05, confirming 2026-11-10; [ADR-043](../../../../wiki/decisions/ADR-043-cursor-mirror.md), lane P-L15).

## Evidence (2026-12-04)

Five read-only audits; full notes in `.claude/progress/repo-auditor-*.md` (local).

- **Code:** 231k lines of Python; 69% product, 25% process. `tools/audit` holds 7.5k lines of checks and 33.9k of tests, about half of which test other folders. 298 files compute their own repo root and 614 edit `sys.path`. There are 40 git or shell helper copies. ruff runs `F` only, and mypy is strict in three folders.
- **CI:** about 10% of PR runs fail. 8 of 11 sampled failures were static guards that fail in seconds but report after 3 to 4 minutes. Main went red on 1 of 146 pushes. The median PR merges 5.4 minutes after opening.
- **Git:** 3,566 commits in 14 days, 42% of them merges (about 674 merging main into a branch). The ledger files behind the merge drivers changed 70 to 115 times each. Local prune: `fetch.prune` is on, and 194 stale `origin/*` refs are gone.
- **Checks:** with no catches and no safety role: py-sizes, habits, pipeline-map-coverage and process-budget (about 3.2k lines). About 11 generated-page checks fold into one step. The stamp machinery (about 4.7k lines) only buys speed.
- **Agents:** turn limits stopped 2 of today's 5 audits; 12 such stops on 2026-11-28 alone. In 6 days there were 283 hook blocks: 38% were "unresolved expansion" and a quarter were repeats within 2 minutes. Subagents cannot run the read-only `gh run`. The process budget stopped `make ready` 5 times. 9 of 12 project pages are done. About half the always-loaded context comes from user-level skills HART never uses.

## Lanes

| Lane | What | Who |
|------|------|-----|
| P-L0 | This page; diagnosis (rule inventory, check evidence); target design with the advisor | hart-f9 |
| P-L1 | Hand-off items 1 to 3: turn limits, progress files that survive a stop, subagents commit their own work, `make land` waits out queued runners | tool-fixer (opus) |
| P-L2 | GitHub branch rule (up to date) and auto-merge; `make land` and the `coordinate` skill shrink to match | hart-f9 |
| P-L3 | Rules to code: each checkable rule in `AGENTS.md`, folder `AGENTS.md` files and skills becomes a check or hook; prose deleted; process budget removed | hart-f9 + tool-fixer |
| P-L4 | Audit prune by evidence | tool-fixer (opus) |
| P-L6 | Capacity tool: free agent and heavy-job slots from cores, load and remote workers; replaces the fixed session cap in `AGENTS.md`, `coordinate` and `triage.py` | tool-fixer (opus) |
| P-L7 | One repo root and real packaging. #1203 (2026-11-25) moved 36 scripts to `hartlib.paths`, its review moved about 20 back, and with no check the count grew to 298 own roots and 614 `sys.path` edits. Fix: a side-effect-free root module, a root `pyproject.toml` installed with `pip install -e .`, a ratchet check that fails on a new `parents[N]` root or `sys.path` edit, then a scripted sweep to zero (tests that fake a repo pass the root in) | tool-fixer (opus) |
| P-L8 | Owner marks: sort the 255 dated marks and 22 memory files into decision, correction, process, superseded and history. Decisions become registry rows with enforcers; corrections and process rules are deleted | hart-f9 + repo-auditor |
| P-L9 | Use the Windows box fully. Every full `check.sh` already runs there (19 runs on 2026-12-04); `make static`, whole test suites and the capacity tool stayed on the Mac. `make capacity` shows the box's slots, `capacity.py heavy --remote-ok` sends a heavy job there when the Mac is full, and `make static TESTS=changed` runs only the tests a change touches (#1637) | tool-fixer (opus) |
| P-L10 | Keep the main checkout current. Hooks run from it, and nothing fast-forwarded it after a merge: on 2026-12-04 it fell 17 commits behind, so agents ran the old guard after #1634 merged. `make land` fast-forwards a clean main checkout after each merge, and `make orient` warns when it is behind | tool-fixer (opus) |
| P-L5 | One quality bar enforced in CI on changed code (lint, types, tests) | tool-fixer (opus) |
| P-L11 | Progress files: worktree isolation, not the edit guard, refused writes to the main checkout | tool-fixer (opus) |
| P-L12 | `progress_keep.py`: progress files are copied out before the sweep removes a worktree. The file is gone: rerail W10c-6 (#3346) folded it into `orient.py` | tool-fixer (opus) |
| P-L13 | `make ready NEW_PR=1 TOPIC=` opens a stacked PR | tool-fixer (opus) |
| P-L5a | `ruff format` and the safe autofixes repo-wide; Jython excluded by its imports; size limits measured against the formatted base; `.git-blame-ignore-revs`; `make ready` merges older branches across the format commit | tool-fixer (opus) |
| P-L5b | Bug-candidate rules (B, SIM, PLW, RUF, PERF, C4, UP): each hit fixed or marked deliberate, one folder per PR; a family is turned on once the repo is clean | tool-fixer (opus) |
| P-L14 | Merges up to date with main: `make land` updates a behind PR and waits for its check; then GitHub's strict rule goes on | tool-fixer (opus) |
| P-L15 | `.cursor/` generated from the Claude files (`tools/agent/cursor_mirror.py`, check `cursor-mirror`); `.cursor/hooks.json` runs the Claude hooks through `.claude/hooks/cursor_adapter.py`. Cursor cannot run the SubagentStop progress check or the named agents' frontmatter hooks ([ADR-043](../../../../wiki/decisions/ADR-043-cursor-mirror.md)) | tool-fixer (opus) |
| P-L16 | Review where risk is (a warning since P-L35): `make land` refuses a PR touching hooks, guards, `tools/agent`, `tools/ci`, `tools/hosts`, deploy, hartlib or `tools/schematic` without a `Reviewed:` line naming the review and its verified findings | tool-fixer (opus) |
| P-L17 | Skill trigger tests. Built 2026-12-06 (#1780): sample prompts per skill and agent, a model-free check on PRs that touch a description, and a hand-run real eval | tool-fixer (opus) |
| P-L18 | Agent outcomes on the report card. Built 2026-12-06 (#1787): land success, guard blocks (real and false), review findings and the share confirmed, turn-limit hits; weekly | tool-fixer (opus) |
| P-L19 | Model per task. Built 2026-12-06 (#1777): read-only checkers on a smaller model, builders and the advisor on the largest; the PR has the table | tool-fixer (opus) |
| P-L20 | Supply chain: Dependabot alerts and security updates on; `.github/dependabot.yml` for pip and Actions; Actions pinned to commit hashes | tool-fixer (opus) |
| P-L21 | Tests: each suite also runs in one process in random order in CI; changed-line coverage reported on the PR (information, not a gate) | tool-fixer (opus) |
| P-L22 | Repo weight. Built 2026-12-06 (#1779): a check refuses new binaries over the limit outside the allowed folders; no LFS move or history rewrite | tool-fixer (opus) |
| P-L23 | Agent friction: `make wt` checks out submodules; guard false positives seen on 2026-12-04 (`git restore`, a heredoc naming `import subprocess`, `git submodule update`); the comment ratchet allows a comment that says why | tool-fixer (opus) |
| P-L24 | Debt that only stops growing: fix on touch for the files over their size limit, import-exit and exec-parts; the 56 dated owner notes in code move out in one pass; a per-worktree venv with hartlib installed from the worktree retires the bootstrap line. Built 2026-12-06 (#1791): fix on touch and the owner notes; the venv was dropped (owner, decision 2026-12-07: it conflicts with the no-editable-install rule in tools/AGENTS.md) | tool-fixer (opus) |
| P-L25 | Two named agents where `general-purpose` did the work (547 of 1,741 chosen launches, 2026-11-05 to 2026-12-05): `process-engineer` (tools/agent, tools/ci, hooks, .github, Makefile; guard changes take a test and a high review) and `docs-keeper` (wiki, docs, ADRs, project pages, archiving); `schematic-builder` names the plugin; low-use agents (`data-lane` 16, `archive-researcher` 11, `voice-reviewer` 7) reviewed against P-L18's numbers | tool-fixer (opus) |
| P-L26 | `make whois <path>`: the lane or session that claims it, open PRs touching it, the check steps that read it, and where a new check on it goes; answers what sessions asked each other for on 2026-12-05 | tool-fixer (opus) |
| P-L27 | Owner decisions waiting, from every session, on the status dashboard as multiple choice; the owner picks and copies one answer block, pastes it into any session, and that session records it in one local file and tells each owning session. Question text passes the public-text checks; answers stay local. A link that opens a session with the answers filled in, only if claude.ai supports it | tool-fixer (opus) |
| P-L28 | One hand-off: the project page holds what only a person can write (goal, design, lanes, decisions, owner allows, learned, next); lane status is computed from the PRs that name the lane and shown by `make orient`, the dashboard and the session-start hook (also after a compaction); progress files are archived when their PR merges; no separate hand-off files | tool-fixer (opus) |
| P-L29 | Notify the owner only when they must act: a decision waiting (P-L27), main red with no obvious fix, a guard blocking legitimate work twice, a lane stuck past its ETA, a coordinator near compaction mid-task | tool-fixer (opus) |
| P-L30 | `make report-cards`. Built 2026-12-06 (#1782): measured cards from existing tools, cached by git hash, a committed rubric calibrated on the last hand scores; it proposes, the rescore workflow decides | tool-fixer (opus) |
| P-L31 | Saved workflows in `.claude/workflows/`: `lane` (build, review by the paths touched, verify each finding, fix on the same PR with `make sync-main PR=N` and `make ready PR=N`; returns the PRs for the coordinator to land, since subagents may not run `make land`) and `rescore` (measure each card from origin/main, then one PR; runs P-L30's numbers once they exist); `make status-preview BRANCHES=`; tests in `test_workflows.py` | Done 2026-12-05 (#1711) |
| P-L32 | Status portal (`/status/work/`, `tools/status/site/`): an executive summary on top (main green, card grades with trend, active projects with lanes running, in review and merged today, decisions waiting, items needing the owner) and one line per project in progress; numbers generated, the narrative written by the `rescore` workflow. Lanes started in Agent-tool worktrees carry no lane tag today and are missing from the portal; P-L28 takes lane status from the PRs' "Lane P-Lx" line instead | tool-fixer (opus) |
| P-L33 | Every project page carries a `Goal:` line in the length the owner approved on 2026-12-05: two short sentences, about 30 to 45 words, saying what the project does and where it stands (the portal shows it as the project's summary). `make wt PROJECT=` on a page without one prints the form; a check in `tools/audit/` warns on a missing or over-long Goal line instead of failing the build. Done 2026-12-05. | tool-fixer (sonnet) |
| P-L34 | Dependabot without a pile-up: group updates weekly per ecosystem; minor and patch updates merge themselves once `check` passes; major updates wait for one reviewed PR each; close the duplicates and stale ones already open (16 on 2026-12-05). | Done 2026-12-05 (#1712) |
| P-L35 | Work cannot mix between PRs (#1723 took P-L21's unreviewed commits to main; #1630, #1731 and #1741 were mixed). `make sync-main PR=N` and `make ready PR=N` refuse a branch holding another PR's commits; a synced folder then ships only to PR N until N lands; `make land` refuses a PR sharing a commit with another open PR. The `Reviewed:` rule (P-L16) becomes a warning (a `note` event). No guard rule: lane prompts use a topic worktree, not the harness one | process-engineer |
| P-L36 | A lane agent that returns no result no longer stops the lane. Built 2026-12-06 (#1776): the workflow finds the lane's PR and goes on | process-engineer |
| P-L37 | Replaced by P-L35 (#1754 closed): the `Reviewed:` line is a warning, so no tool writes it | process-engineer |
| P-L38 | Merge churn under load. Built 2026-12-06: random-order tests run nightly (#1765), and `make land` takes turns, so one PR at a time updates from main (#1773) | process-engineer |
| P-L39 | `test_wiring_json_check` fails when a run crosses midnight: it reads today's date twice; pin it once. Built 2026-12-06: `build_wiring_json.today()` is the one clock read, the write test pins it once for both builds, and a test fakes a midnight crossing | tool-fixer |
| P-L40 | Worktrees clean up at the end of a task: the landed sweep also removes a clean, merged worktree that is the landing session's own folder, once `make land-wait` has left it; a worktree whose PR closed unmerged, clean, with its remote branch gone, is removed and reported, else listed under "need a look" (hart-e4, 2026-12-06). Built: `make land-wait` ending 0 runs `housekeeping.py landed N`, keeping only the caller's folder; `worktree_closed.py` adds the closed-unmerged rule | process-engineer |
| P-L41 | A fresh agent knows what is in flight (ruling R54). Built 2026-12-06 (#1774): the edit guard warns once per file on another live task's file; `make wt PATHS=` and `make inflight` list live work; lane briefs carry it | process-engineer |
| P-L42 | ETAs keep themselves current (R56, tools/agent/eta.py): the lane workflow posts each round's ETA (`ETA=+Nm`); `make ready` and `make land` take `ETA=` and refuse while the lane or project ETA has passed; a merge ends the lane's ETA; the portal shows the project's own ETA while ahead, else its latest lane ETA; a hook reminds the coordinator at most every 30 minutes; `orient` warns. On 2026-12-06 the portal showed an ETA nine hours old | process-engineer |
| P-L43 | Fewer re-merges and GitHub-only failures (2026-12-06's delay was mostly re-merging and re-running `check`). Lanes stop editing project pages: the edit guard refuses a subagent's edit of `wiki/projects/*.md`, the lane briefs say so, and `make land` prints the page and lane row to update after a merge. `make ready` runs the hooks' Python 3.9 test (#1762, #1767) and the changed test modules under `TZ=UTC` (#1737) (`github_parity.py`). The last lane to edit this page | process-engineer |
| P-L44 | The main checkout stays on main. Built 2026-12-06 (#1781): the main guard refuses any checkout or switch off main there, including `gh pr checkout` and nested forms; review prompts read PRs with `gh pr diff` (review agents left it detached twice that day) | process-engineer |
| P-L45 | `make ready BG=1 ETA=...` failed ("bgjob.py: ready does not take --eta"); three lane agents hit it on 2026-12-06. Built 2026-12-06 (#1788): BG=1 takes the flags ready.py takes | process-engineer |
| P-L46 | Takeover records itself: `make takeover` run in the main checkout cannot write the Coordinator line, so the page named the old coordinator until a hand-made PR (#1790); takeover opens that page PR itself. Built 2026-12-06 (#1796): from the main checkout takeover ships its page PR in the background and arms auto-merge; not fixed: an earlier takeover PR merging mid-job conflicts on the line | process-engineer |
| P-L47 | A merged lane drops its ETA: P-L44 merged (#1781) but stayed "ETA passed", and the warning's fix posted a new ETA instead; a lane whose PR merged is ended without a note, and the warning never suggests a new ETA for a merged lane. Built 2026-12-06 (#1794) | process-engineer |
| P-L48 | `make capacity WAIT=1` (or a timeout) waits for a free slot and prints it; on 2026-12-06 P-L24 waited about 20 minutes on a hand-written polling loop. Built 2026-12-06 (#1792) | process-engineer |
| P-L49 | Workflow agents and `make wt`: a lane agent sits in the workflow's own worktree, so `make wt TOPIC=` is refused, branch and folder names differ, its progress note cannot reach the main checkout, the isolation guard stops it reading another worktree that changes the same file, and `make ready` warns of a stale `.claude/ready-attribution.json`; make the tools treat the workflow worktree as the lane's. Built 2026-12-06 (#1793) | process-engineer |
| P-L50 | The debt checks are strict per file (owner, decision 2026-12-07, on P-L24): each file keeps its own baseline, and a file new to the list fails, including one a split creates. Built 2026-12-07 (#1802) | process-engineer |
| P-L51 | Dependabot PR #1672 (torch 2.13) failed GitHub's random-order and coverage job for two days, past P-L34's automatic merge; find the cause and fix it or close the PR (owner, decision 2026-12-07). Built 2026-12-07 (#1799): torch 2.13 needs torchvision 0.28; both bumped with a test for the pair, #1672 closed | tool-fixer (opus) |
| P-L52 | A review agent that returns nothing stops the lane instead of passing it as zero findings (#1802's review did so on 2026-12-07). Built 2026-12-07 (#1803) | process-engineer |
| P-L53 | Housekeeping and a fast orient, after agent experience slipped in the rescore. Built 2026-12-07 (#1806): worktrees 51 to 10, `orient --short` 0.67 s (was 3.3 to 5.2 s) | process-engineer |

### Merge and ratchet decisions (advisor; agent's calls on its open questions)

- **Ratchets measure against the base commit at check time:** `CHECK_BASE`, else `HEAD^1` in CI, else the merge base with `origin/main`. If no base can be found the check stops; it never passes silently.
  - A file over its size limit may shrink but never grow. A replay of the last 400 commits on main found 21 growths that the 10% headroom let through.
  - Counts (habits, comments, mypy errors per file) fail when a key grows and the total grows too.
  - Strict mypy folders stay at 0 errors, and ruff stays clean.
- **No ledgers and no merge drivers.**
  - `py_sizes.csv`, the habits baseline and `mypy_baseline.json` are deleted.
  - `hand_tables.csv` becomes a `CodeTable` annotation in the code.
  - `docs/INDEX.md` is built where it is read and no longer committed.
  - `.gitattributes`, `merge_drivers.py`, `merge_hand_tables.py` and ADR-041 go.
  - Without the drivers, GitHub's update-branch is safe to use.
- **Merges:** `gh pr merge --auto --merge` with strict left off, plus the watch on main's push run. `land_queue.py` and the auto-merge hook rule go, and `land.py` shrinks to about 200 lines. A push while auto-merge is armed is allowed, because `check` gates every head. The deploy gate (`ci_pass.py`, G0c) stays.
- **CI fails fast:** a `guards` job runs the cheap static guards beside `plan` and cancels the run when one fails. The same list runs first in `check.sh` and before a push.

### Waves (each lane in its own worktree; `tools/agent/capacity.py` decides how many run once P-L6 lands)

1. P-L1 (running); P-L6 capacity; P-L2a ratchets from the base commit, ledgers and drivers removed; P-L3a the rulings registry and check; P-L8 owner-marks sort (read-only).
2. P-L2b `land.py` cut to auto-merge (after P-L1, which touches it); P-L2c the CI guards job; P-L4 audit prune; P-L3b the `AGENTS.md` and skills rewrite, the hook messages and the `subagent_guard` simplification.
3. P-L7 the repo root and packaging sweep (touches about 300 files, so it runs alone); then P-L5 the quality bar (ruff rules, the mypy floor), one folder per PR.
4. P-L5a (alone: it touches most files), P-L14, P-L15; then P-L5b by folder, P-L16, P-L20, P-L21, P-L23.
5. P-L30, P-L31 first, then P-L17, P-L18, P-L19, P-L22, P-L24, P-L25, P-L26, P-L27, P-L28, P-L29.

## Learned on the way

- Claude Code reads agent definitions when a session starts. The raised `maxTurns` (#1623) applies to sessions started after it merged; agents launched later from an older session still stop at the old limit (P-L2b and P-L3b stopped at 80).
- A `tool-fixer` always runs in its own worktree, so it cannot commit to another lane's PR. Fixes to an open PR go to an agent on that PR's branch, or the coordinator applies them.
- The hand-off's "node digit = area" check would have enforced a wrong rule: the owner corrected it the same day (the address is an octal radio route; children sit near their parent hub). The formal source is the LCOS addressing doc, which the re-plan checks against.

- When reviews keep finding edge cases in one piece of code, change the design rather than patch it: `land.py`'s update loop drew 3 then 9 findings, and the fix was to let GitHub's strict rule do the waiting.
- A guard fails closed: the Cursor adapter's review found four ways a guard error became an allow, and that `edit_guard.py` allowed an edit when it crashed under Claude Code.
- Hooks run from the main checkout, not the worktree. A guard fix takes effect only once the main checkout has it (lane P-L10).
- A workflow agent does not take `isolation` from its agent definition: wave 4's tool-fixers ran in the session's current folder. The P-L21 fix agent ran `make sync-main PR=1722` in the coordinator's dark-mode-close worktree, so #1723 carried P-L21's unreviewed first version onto main; #1722 landed its reviewed fixes on top. `lane.js` and `rescore.js` now set `isolation: 'worktree'` on every editing agent, and a test holds it (hart-43, 2026-12-05).
- A project on the portal is its page's slug. A lane brief that named the page by path (`archive/history/wiki/projects/process-reset.md`) made a second, empty project on the portal when its agent ran `make wt PROJECT=`; events now store and read the slug, and lane agents run neither `make wt` nor `make note` (hart-43, 2026-12-05). Taking over as coordinator also means the page's `Coordinator:` line and an ETA per running lane (`make note PROJECT=<slug> LANE= ETA=`).
- A workflow cannot end in `make land`: its agents are subagents, and the guard refuses them merges. The `lane` workflow returns the ready PRs and the coordinator lands them (hart-43, 2026-12-05).

## Feedback from the sessions (2026-12-05)

hart-1e and hart-a7, asked for the owner. Taken into lanes:

- `make ready` and `make panels` run past the 600 s command limit; they get a background form with a `-wait` command, as `make land` has (P-L23).
- The brief template's `make ready` prefix is one the guard refuses; agent worktrees lack `media/` and the car cards, so site lanes cannot build photos; a worktree with a checked-out submodule is not removed after a land; the owner-mark check does not say it scans data CSVs, and `make ready` once passed a mark that GitHub's check then failed (#1632); when to skip the signal twin is written nowhere and `make ready` should decide it from what changed (P-L23).
- Site lanes skipped review; P-L16 says which PRs need one.
- A conductor session: both would use it for "who owns this file" and "where does this check go", and neither wants a land to wait on it. Merge order is now GitHub's (P-L14); the lookups become a tool (P-L26) and pending owner decisions one list (P-L27). No conductor agent.
- GitHub auto-merge once stayed armed on a clean, green PR for 20 minutes (#1664) until it was re-armed; `make land` re-arms after a grace period (P-L14).

## Report cards after P-L30

The five cards stay. Security and supply chain (Dependabot alerts, Actions pinned to hashes, secret-scanning findings, dependencies with known vulnerabilities) is an area of the project card; process health (ruling rows and their enforcers, owner notes in code, `AGENTS.md` size, stale project pages, decisions waiting) is an area of the agent-experience card. The data card keeps its existing feedback; its model-fit judgment waits for the data structure reviews project.

## Owner allows

When the owner offers a resource for a task ("add a node if you need one"), the session writes it on that project's page under this heading: the resource and its scope. Agents on that project use it without asking again; it ends with the project and is not a ruling.

## Next projects

- Data-masters follow-ups (ADR-039), after this project: hand-coding that should come from data or a generator (the site's colour literals, the counted hand tables) and leftovers of one-off requests (scripts, pages, flags and notes nothing reads or runs). Start from a ranked list (P-L30's counts, the pipeline map and git history), not a full read.

## Closed (2026-12-07)

Every lane merged (P-L53 #1806 last). The report cards after it merged in #1804: only the scores that improved were published (the owner chose this on 2026-12-07): project 9.2, data 8.5 and code about 3.44 (an estimate). Website UX measured 7.7 and agent experience 8.65; both stay at their 11-28 scores until the drops are fixed.

Not verified: whether the PreToolUse payload carries `agent_id` (the restore allowance fails closed without it); whether a workflow agent's `opts.model` overrides its agent file's `model:` (P-L19); the first nightly random-order run (P-L38); the real-or-false split of guard blocks (P-L18 counts them, cannot tell them apart). Not fixed: two takeovers racing on the Coordinator line (P-L46); the sweep does not prune JSON files in `.claude/progress/` (14 LCOS mockup files from 2026-12-02 and 03).

## Retro (2026-12-07)

Before is the audit of 2026-12-04 (Evidence); after is main on 2026-12-06 and the P-L18 outcomes for the 7 days to 2026-12-06.

| Measure | Before | After |
|---|---|---|
| Main red | 1 of 146 pushes | 0 of 55 |
| GitHub check failures on PRs | about 10% | 7.6% (11 of 145) |
| Median PR open to merge | 5.4 min | 16.6 min |
| Files with their own repo root | 298 | 79 |
| `sys.path` edits | 614 | 103 |
| Root `AGENTS.md` | word budget | 500 words, no budget |
| Rulings with an enforcer | none | 56 rows |
| Process budget check | stopped `make ready` 5 times | removed |

Agent outcomes: 18 of 18 lane PRs merged (89% first time), 51 of 59 review findings confirmed, 461 guard blocks (interpreter code 75, git writes 66, unresolved expansion 47), 18 turn-limit stops.

What worked:

- Lanes through the `lane` workflow with review by risk and a verifier per finding: the evening's seven lanes had no rework round.
- GitHub's up-to-date rule and auto-merge kept main green; the price is the slower merge.
- Rules moved into hooks, checks and `wiki/rulings.toml`; `AGENTS.md` is an index.

What to fix, each a lane:

- Rework cost more than building: shared page rows merged again and again. One page PR per wave, sent by the coordinator, avoided it on the evening of 2026-12-06.
- Small friction was lived with until counted (the stale ETA warning, capacity polling, the takeover line, `BG=1 ETA=`): P-L45 to P-L49.
- Owner decisions waited on the end of a report instead of being asked when found. The owner asked on 2026-12-07: "if there are decisions ask me, why are we waiting to prompt?" The coordinator asks each decision as multiple choice the moment it appears.
- 461 guard blocks in a week, a third from three subagent_guard rules: the next process lane measures which are false, from P-L18's counts.
- Dependabot's automatic merge stalls on a failing check with no one told: P-L51 and P-L29's notify.
- Agent experience went down, not up: 8.8 to 8.65 measured. The project's own workflow runs left 51 worktrees and a slow `orient`, and the coordinator noticed only when the rescore measured it. P-L53 fixed most of it; the progress JSON files remain. A process project rescores agent experience before it closes, not after.
- A rescore guessed UX and mixed two code scales; the owner held it until each was measured. The rescore workflow should refuse a category whose measures did not run.

Learned 2026-12-06: most delay was rework (re-merging the shared page rows and re-running GitHub's check), not building; GitHub runs in UTC and its make prints its folder with -C; land PRs that wait on another as soon as it merges.

Learned 2026-12-05: when reviews keep finding edge cases, redesign instead of patching (string blanking, the restore allowance, `whois PATH=` became `FILE=`); guards fail closed; a make variable named PATH replaces the recipe's PATH; owner feedback on a page goes to the page's owner session, not through the coordinator.

## Done when

A retro on this page (what worked and what to fix, from the coordinator, the agents' reports, the other sessions and the owner), each fix a lane rather than a rule. Every lane is merged with tests, `AGENTS.md` fits on one screen, no process budget check remains, and the owner has a short report with the before and after numbers.
