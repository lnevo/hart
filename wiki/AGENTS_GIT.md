# Git and multi-agent conventions (HART)

## Repo

- Public GitHub repo: **[lnevo/hart](https://github.com/lnevo/hart)** (local folder `hart`).  
- Single remote: `origin` → `https://github.com/lnevo/hart.git`  
- `main` is protected on GitHub: PRs and a passing `check` job are required, no force-push or deletion. The owner can bypass this.  
- Secrets never commit: `.env.local`, credentials, private keys.
- `archive/` stays in the tree but `.ignore` hides it from ripgrep (and tools that honour it); search it with `rg --no-ignore <term> archive`.

## Branch naming

Work branches are `agent/claude/<topic>` (`make wt` and `make ready` name them); `main` is the releasable panel and data.

## Rules

1. One behavior per PR / branch when practical.  
2. Agents do not push to `main`. `main` takes a change only through a pull request whose `check` has passed on its last commit, and since 2026-11-17 that holds for admins too (branch protection "Do not allow bypassing"), so `gh pr merge` from the owner's account is refused until the check passes.  
3. Do not amend pushed commits.  
4. Every agent works in its own worktree, `.claude/worktrees/<topic>/` (`make wt TOPIC=<topic>`, or `isolation: "worktree"` for a subagent). Never edit, commit or switch branches in the main checkout; it stays on `main` for pulls and deploys. A second session in a shared checkout can switch the branch under the first, so its next commit lands on the wrong branch. Merged, clean worktrees are removed after `gh pr merge`, by `make land` as soon as it sees the merge (unless it runs inside that worktree) and hourly by `make housekeeping`, which the owner's cron runs in the main checkout (`factory/agent/housekeeping.py`; log in `~/.cache/hart/housekeeping/`). `make housekeeping` also deletes each local branch that is merged into `origin/main` and checked out in no worktree, with `git branch -d` (never `main`, never a remote branch; `DRY=1` names them only). A worktree with a branch whose commit is on `origin/main` and that no merged PR took goes too once it is clean, its branch has no open PR, and it is untouched for an hour (`agent-*`, `wf_*` and `review-*` folders) or six hours (any other).  
   Cursor: `make wt TOPIC=<topic>`, then open that folder as the workspace.  
   There is one sweep, `factory/ship.py sweep` (`factory/ship_tidy.py`; `make wt-sweep` runs it now), and one runs at a time. It removes a merged worktree and its local branch once the PR is merged. One with uncommitted work is moved aside whole, 24 hours after the merge and once nothing in it changed for 24 hours, to `~/.cache/hart/held-worktrees/`, with a note there that says how to put it back; nothing lists it or counts it after that. Housekeeping (`factory/agent/held_prune.py`) deletes it 30 days after the move, by the date in its folder's name, with its unsaved and ignored files, commits on no branch and its submodules' own commits; an unmerged branch is kept. A tree with another lock or a process that uses it, or with another repository or a stopped git operation in it, stays with one line; one whose place or record is not as the sweep left it, or whose deletion stopped, stays until a person looks. The sweep keeps a worktree that holds the current folder, has an open PR, a stopped git operation, commits after the merged head, submodule work (changes, untracked files, a stash, or a commit that neither its remote nor the main checkout's clone holds), a repository of its own, or a real folder where `make wt` puts a link to `media/`, `ops/car-cards/` or `ops/hart-ops/.venv/`; one that a live session's lock or any live process holds; and one that a check could not judge. Other gitignored files, and a submodule that only stands at another commit, keep nothing. It never ends a process, and keeps a detached worktree and one whose PR closed unmerged until someone removes it by hand. Claude Code locks each `agent-<id>` worktree to its session's pid: that lock binds while the session runs, and after it until the worktree sat untouched for an hour. Claude Code's own cleanup removes a clean `wf_*` or `agent-a<hex>` worktree once its session's lock is gone, even while the lane's PR is open, so `make ready` locks such a worktree after its push with `hart: lane branch <branch>` (Claude Code's lock text kept after `; was: `); Claude Code never lifts a lock it did not write, and the sweep takes that lock as binding only through the kept text.  
   Who hears of a worktree that stays (`LIVE_WORK` and `lead_lines` in `factory/agent/owner_notify.py`): the lead, through `make orient` after seven days, of one with work and no PR, of a reused branch name and of one that only waits (in use, locked, not readable, idle and detached), and at once of one whose time cannot be read. Session start runs no sweep; the full lines of each hourly one are in `~/.cache/hart/housekeeping/housekeeping.log`. The session-start hook warns in one line when the auto-memory folder passes 40 files or has a broken link or index entry.  
   `make land` and the hourly sweep clean up by themselves. The tool for one worktree they keep for good (detached, or its PR closed unmerged) is `make wt-rm TOPIC=<topic>` or `WT=<path or folder>` (`factory/ship_tidy.py`), never `git worktree remove --force`: a forced remove deletes each checked-out submodule's repository with its branches, stash and unpushed commits unread. `wt-rm` runs the sweep's checks and removal, whether or not a PR merged, first writes `refs/rescue/<branch>` when no remote branch holds the head, and refuses the main checkout, the current worktree, changes, an open PR, a live session's lock and a process in it. The subagent guard blocks it.  
   `make wt` checks out the `model-railroad-skills` submodule the schematic and Layout Editor checks import; in a worktree it did not make (a subagent's), the first Bash call starts that checkout, and `make ready` waits for it or does an unfinished one again.  
5. **Who works on what:** `make orient` (`factory/repo/orient.py`) prints every worktree with commits not on `origin/main` or locked by a running session (branch, last commit, lock, PR), the operating flag, what each layout host last got, the open PRs, and what a host holds that is waiting to come into the repo (one line per source with the command that pulls it in: a PanelPro Store on the Pi or dev, the Pi's Operations Pro files, the DecoderPro roster against the dev copy; the live STS is not checked, and the line says why), asked read-only of the checks the pulls and the deploy gate make; a part it cannot read, or a Pi that does not answer, is one line. Its Overlap section lists every file changed in two or more places (each live worktree's commits since its merge base with `origin/main`, plus its staged, unstaged and untracked files; each open PR's files from the same `gh pr list` call; a PR with a local worktree counts once; the main checkout and merged branches are skipped), naming the branches or PRs ([`factory/repo/orient_overlap.py`](../factory/repo/orient_overlap.py)). Its `Leads:` line (written by `make takeover`) and its `Waiting jobs` come from the job records, and the Overlap list leaves out a worktree outside the main checkout's `.claude/worktrees/<topic>/` folders unless a running session holds it, so stale copies give no warning. A file that only branches of one lane prefix share (`agent/claude/ux-`) is listed apart, one line per prefix. The session-start hook prints the worktrees and one Overlap line when a file is changed in two places (local worktrees only, no network). A lead reads the Overlap lines for which lane touches which file instead of keeping that list by hand; a file in two lanes still goes to the earlier one, and the later lane waits or merges main in after it. A worktree git lists whose folder is gone, and a red main no open PR says it fixes, are one line each.  
6. **Close-out:** the definition of done in [`.claude/commands/done.md`](../.claude/commands/done.md) (`/done`).  
7. Update `wiki/` when a decision changes; chat is not SoR. A decision goes in its ADR; work goes in its project page and the Open work list in `wiki/home.md`. There is no status entry or status log (ADR-038, superseded 2026-11-29); history is `git log` and the PRs.

## Hooks

A fresh clone needs `git config core.hooksPath .githooks` to enable the pre-commit tracked-file check.

## Where agent instructions live

Each rule has one home, at the lowest layer that holds it: a hook or check, then the tool's message, then the skill, agent or folder `AGENTS.md` of that work, then the root `AGENTS.md`; standing rulings are rows in `wiki/rulings.toml`.

| What | Where | Holds |
|------|-------|-------|
| Rules for every tool | `AGENTS.md` | Daily commands, the close-out rule, owner, subagents, do-nots |
| Close-out steps | `.claude/commands/done.md` | The definition of done |
| Scoped rules | `cats/`, `jmri/`, `jmri/build/schematic/`, `ops/hart-ops/` `AGENTS.md` | Only what applies under that folder; loaded when a session works there |
| Claude Code | `.claude/commands/done.md`, `.claude/settings.json`, `.claude/hooks/main_guard.py` | Pointer and guard hook; Claude Code reads `AGENTS.md` |
| Subagents | `.claude/agents/` | The project agents; see below |
| Facts and decisions | `wiki/`, ADRs | Never in chat or tool memory |
| Build handoffs | `docs/benchwork/helix/` | Update `HART_Neville_Helix_BUILD_STATUS.md` in place; old handoffs go to `archive/history/helix/` |
| Tool memory | Per-machine, outside git | Preferences only. Anything every agent needs goes in `AGENTS.md` or an ADR |
| Submodules | Their own repos | `external/*` rules travel with each repo |

## Claude subagents

| Agent | Use for | Access | Model |
|-------|---------|--------|-------|
| `site-builder` | Website pages and data | Edits in a worktree, ships with `make ready`, no merge or publishing | Sonnet |
| `site-reviewer` | Website review; name the lens in the brief | Read-only | Sonnet |
| `panel-tracer` | Why the panel or signals behave as they do | Read-only | Opus |
| `repo-auditor` | Dead code, stale docs, structure | Read-only | Sonnet |
| `archive-researcher` | History and archive proposals | Read-only | Sonnet |
| `voice-reviewer` | Any text against the writing rules | Read-only | Sonnet |
| `schematic-builder` | Schematic, panel and device-map code | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `finding-verifier` | One claimed bug against the code | Read-only | Sonnet |
| `pr-reviewer` | Review of one PR or commit outside the `lane` workflow, at the depth the brief gives | Read-only | Opus |
| `data-lane` | One ADR-039 data-masters lane outside `jmri/build/schematic/` and `tools/hartlib/` | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `tool-fixer` | Splits with no change in behaviour, and fixes to repo tools and checks where no other agent owns the paths | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `process-engineer` | The agent and CI process: `factory/agent/`, `factory/ci/`, `.claude/hooks/`, `.github/`, the `Makefile` and the guard tests | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `docs-keeper` | Wiki pages, ADRs, `docs/` and archiving finished pages; no code or data | Edits in a worktree, ships with `make ready`, no merge | Sonnet |
| `advisor` | A second opinion on one small, hard problem (`/advisor`) | Read-only | Fable |

- The definition holds the standing rules. The brief holds only the goal, the scope and what is already ruled out.
- Stop a run by its PID or worktree path, never `pkill -f` on a shared script name or `killall`; stage files by name, never `git add -A` (the main guard blocks both).
- Editing agents ship their own work with `make ready` (`factory/ship.py`): it commits the files they name, merges `origin/main` when the branch is behind it, checks, pushes and opens the PR; it never merges, deploys or touches a host. The lead writes the attribution lines to `.claude/ready-attribution.json` in the main checkout (gitignored) or names a file in `HART_READY_ATTRIBUTION`. Each project's lead lands its own PRs (`make land PR=N`; no merge queue, GitHub orders the merges; steps in [`merging.md`](../.claude/skills/coordinate/merging.md)) and verifies. Website deploys are announced to every session before and after, and take the deploy lock; layout-host deploys run as needed through the deploy skill (R1). `.claude/hooks/subagent_guard.py` blocks a gh write other than `gh pr edit` and `gh pr comment`, deploys and host actions in subagents. It reads only the command line, so the gh calls `make ready` makes are held by `factory/ship.py`'s own rules. `Bash` can still write, so read-only also rests on the agent's instructions. The `lane` workflow verifies review findings; editing agents cannot launch `finding-verifier`.
- The fields of a PR body: [`pull_request_template.md`](../.github/pull_request_template.md). A `make ready` re-run replaces the body with `BODY_FILE` and keeps the `Lane:` line when the file has none; a `Reviewed:` line has to be in the file. The session-start list (`factory/agent/pr_unlanded.py`, run by `worktree_sweep.py`, also after a `/clear`) names each open agent PR whose job and lead records name no other live session: "Ready and nobody is landing it", with its `make land` command, when its check passed, it has no conflict and no owner question waits on it, its lane or its project; otherwise what it waits on. A session with no work of its own takes a ready one.
- Split a job likely to pass 50 turns into stages. At `maxTurns` the agent stops with partial output and can be resumed.
- Agents that edit files may run in parallel, each in its own worktree, when they touch different files and do not need each other's unmerged work (`isolation: "worktree"` branches from `main`, not the current branch). One agent at a time owns a shared generated output (`tables.xml`, panels); the others regenerate it on rebase. Heavy builds and checks go to the uat box (`make remote`). dev-only PanelPro jobs (`make panelpro-test`, SML discovery, screenshots) run one at a time across all sessions.
- A subagent with `isolation: "worktree"` starts with no submodules; its first Bash call links the mirrors and starts their checkout (`worktree_sweep.py`); `make ready` waits for it or does an unfinished one again. `git restore <paths>` puts back its own files. Plugin edits (`external/model-railroad-skills`) stay in the lead's own worktree.
- Add an agent only when a task recurs. Do not add agents for deploys or live hardware; those stay visible in the main session.

## JMRI command watcher

`jmri/layouts/hart/scripts/jmri_cmd_watcher.py` is a standing part of the Pi Start Up. The package also copies the file to dev and uat, but it is not in their Start Up lists, so it does not run there. It runs a file dropped at `/tmp/jmri_cmd.py` inside JMRI and writes the result to `/tmp/jmri_cmd.out`, which gives agents a live way to query JMRI. That code has JMRI's full access, so the rules on field turnouts and `track/cmd` apply to it, and subagents cannot reach it: their guard (`.claude/hooks/subagent_guard.py`) allows `ssh` only for plain read-only commands (no quotes, `=`, `$`, redirects or grouping; a short list of programs that cannot write). The guard is a guardrail against mistakes, not a security boundary. The operating flag is enforced where a command is dropped, and the watcher runs only a job whose first line is the stamp of `tools/hosts/jmri_cmd_stamp.py` (the sha256 of the rest of the file); any other file goes to `/tmp/jmri_cmd.refused` unrun. `drop_job.sh`, `pi_quit_panelpro.sh`, `cs105.sh` (`roster-sync --apply`) and `loco_roster_import.sh --apply` refuse while the flag is held (only `loco_roster_import.sh` goes through `operating.sh guard`, so an agent holder's own task and the owner's `HART_DEPLOY_WHILE_OPERATING=1` pass there); `cs105.sh reboot`, `consist attach` and `detach` run only for the agent holder's task (`operating.sh holder`), while `reboot --force` runs under any flag or none (the owner's override; no hook stops an agent from typing it). `consist query` and the plans only read and run in a session. All four scripts stamp their jobs after their checks. The CS-105 status check does not use the watcher: `cs105_status.py`, a Pi Start Up timer, sends one LCC Verify Node ID addressed to the CS-105 every 5 minutes and writes the answer to `/tmp/hart_cs_status`, which the status portal build reads. A new script that drops a command must be listed in `tools/hosts/tests/test_jmri_cmd_writers.py` and stamp its job. At start the watcher sets aside a command left from before it (`/tmp/jmri_cmd.stale`) and does not run it. The stamp is a plain checksum with no secret key, so a job typed by hand with a forged stamp still runs, a known gap (wiki/rulings.toml, R74).

## Layout env

```bash
export JMRI_LAYOUT=hart
```
