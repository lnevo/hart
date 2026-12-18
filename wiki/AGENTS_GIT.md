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
4. Every agent works in its own worktree, `.claude/worktrees/<topic>/` (`make wt TOPIC=<topic>`, or `isolation: "worktree"` for a subagent). Never edit, commit or switch branches in the main checkout; it stays on `main` for pulls and deploys, and hooks enforce it. A second session in a shared checkout can switch the branch under the first, so its next commit lands on the wrong branch. Merged, clean worktrees are removed at session start, after `gh pr merge`, after each `make land` (its job runs the sweep and the progress prune once the merge is done; a just-merged worktree waits out the 30-minute grace) and hourly by `make housekeeping`, which a per-user launchd agent runs in the main checkout (`make housekeeping-install`, `factory/agent/housekeeping.py`; log in `~/.cache/hart/housekeeping/`). The hourly and post-land runs never touch a dirty worktree, one whose lock a live session holds (a merged, clean `agent-*` worktree aside, below), or the main checkout's working tree; a dead session's lock is judged by the sweep's usual rule. The land job stays alive for its sweep after `make land-wait` returns. It also deletes each local branch that is merged into `origin/main` and checked out in no worktree, with `git branch -d` (never `main`, never a remote branch; `DRY=1` names them only). A lane's progress file is archived once its branch or the PR its project-page row names merged, even while the page is active; a reused lane topic whose earlier branch merged is archived once no worktree, branch or open PR uses it (`factory/agent/progress_prune.py`). Any worktree whose commit is on `origin/main` or a remote branch (PR or not, also after a PR closed unmerged or went out under another branch name), detached or not, goes too once it is clean, no rebase or merge is stopped in it, its branch has no open PR, and it is untouched for an hour (`agent-*`, `wf_*` and `review-*` folders, counted once their session's lock is gone) or six hours (any other) (`factory/agent/worktree_rules.py`); a running session's lock keeps it.  
   Cursor: `make wt TOPIC=<topic> AGENT=cursor`, then open that folder as the workspace.  
   The sweep removes a merged worktree and its local branch once the merge is 30 minutes old; one with uncommitted work, and the running session's own, are kept; one with commits after the merged head is removed only when each of them is already on `origin/main` (`git cherry`, or merging it would change nothing) (`make housekeeping` runs it by hand). At session start the hook prints one summary line that names only the worktrees that need a look; the full lines are in `.claude/logs/worktree-sweep.log`. The same hook moves progress files of finished lanes (a day untouched, two for dashboards and hand-off, coordinator or steward files; topic used by no worktree, open PR or active project page) to `.claude/progress/archive/` (`factory/agent/progress_prune.py`), and warns in one line when the auto-memory folder passes 40 files or has a broken link or index entry. Claude Code locks each `agent-<id>` worktree to its session's pid: the sweep keeps it while that session runs and removes it once the session has exited and the worktree has sat untouched for an hour. It also removes one under a live session's lock once its branch's PR merged over 2 hours ago (within 2 hours the session can still resume the agent), its commit is on `origin/main`, it has no uncommitted or untracked changes and no process runs in it; any other locked worktree keeps its lock. Claude Code's own cleanup removes a clean `wf_*` or `agent-a<hex>` worktree once its session's lock is gone, even while the lane's PR is open, so `make ready` locks such a worktree after its push with `hart: lane branch <branch>` (Claude Code's live-session lock text kept after `; was: `); Claude Code never lifts a lock it did not write. The sweep treats that lock as binding only through the kept session text, so it removes the worktree as usual once its PR merged, unlocking it first (`ready.lock_lane`, `worktrees.lock_held`). No sweep removes a worktree that a live process has as its current folder (one `lsof -d cwd` scan) or that a live `make land` ticket names as its checkout (`factory/agent/worktree_busy.py`). The land job reads `ci_pass.py` and the live paths list at its start, so a checkout removed while it waits cannot stop it.  
   To remove one worktree before the sweep would, the main session runs `make wt-rm WT=<path or folder>` (`factory/agent/worktree_remove.py`), never `git worktree remove --force`: a forced remove deletes each checked-out submodule's repository with its branches, stash and unpushed commits unread. `wt-rm` uses the sweep's removal (`submodule_risk` before any force: a submodule commit counts as saved when a remote branch of the worktree's clone, or a branch, remote branch or tag of the main checkout's copy, holds it; the branch deleted with `-D` only when its commit is on a remote branch) and refuses the main checkout, the current worktree, changes, a stopped rebase, a process in it, gitignored files that removal would delete (mirror links, Python caches, saved progress notes and top-level `.cache/` excepted) and a lock whose session still runs (`FORCE_LOCK=1` lifts that lock). The automatic sweep (`make housekeeping`) keeps such a worktree too and names the files in its kept line. The subagent guard blocks it.  
   `make wt` checks out the `model-railroad-skills` submodule the schematic and Layout Editor checks import; in a worktree it did not make (a subagent's), `factory/check.sh` checks it out on its first run.  
   The pipeline map is derived at run time from `factory/pipeline/map/` (one TOML file per lane; ADR-037, 2026-11-29 amendment), so it needs no merge driver; the repo has none. The map pages are built, not committed (`make site-data` for a local look; [ADR-036](decisions/ADR-036-generated-views-not-committed.md)).  
5. **Who works on what:** `make orient` (`factory/repo/orient.py`) prints the claims, every worktree with commits not on `origin/main` or locked by a running session (branch, last commit, lock, PR), the operating flag, what each layout host last got, the open PRs, and what a host holds that is waiting to come into the repo (one line per source with the command that pulls it in: a PanelPro Store on the Pi or dev, the Pi's Operations Pro files, the DecoderPro roster against the dev copy; the live STS is not checked, and the line says why), asked read-only of the checks the pulls and the deploy gate make; a part it cannot read, or a Pi that does not answer, is one line. Its Overlap section lists every file changed in two or more places (each live worktree's commits since its merge base with `origin/main`, plus its staged, unstaged and untracked files; each open PR's files from the same `gh pr list` call; a PR with a local worktree counts once; the main checkout and merged branches are skipped), naming the branches or PRs; files with a merge driver in `.gitattributes` (none today) are listed apart as auto-merges, not clashes ([`factory/repo/orient_overlap.py`](../factory/repo/orient_overlap.py); `overlaps_for(paths, exclude_worktree)` answers the same for one branch's files before a push). Its `Leads:` lines (one per active project, from the page's `Lead:` line; the old `Coordinator:` still reads) are read from the main checkout and from live worktrees only (a running session's lock, commits ahead or changes under `wiki/projects/`), there is no `Queue:` line, and the Overlap list leaves out a worktree outside the main checkout's `.claude/worktrees/<topic>/` folders unless a running session holds it, so stale copies give no warning. A file that only branches of one lane prefix share (`agent/claude/ux-`) is listed apart, one line per prefix. The session-start hook prints the claims, the worktrees and one Overlap line when a file is changed in two places (local worktrees only, no network). A lead reads the Overlap lines (and `make inflight`) for which lane touches which file instead of keeping that list by hand; a file in two lanes still goes to the earlier one, and the later lane waits or merges main in after it. A claim is one line directly under the `Status:` line of an active `wiki/projects/` page, `Claimed: <branch>, <absolute worktree path>, since YYYY-MM-DD HH:MM`; more claims follow each other. `orient.py claim <page>` writes it in your worktree when you start on that project and `orient.py unclaim <page>` removes it in the commit that ends the work, so main never carries one. Orient reads every worktree's copy of the pages, committed or not, so a claim shows as soon as it is written; one whose worktree is gone or on another branch shows as stale, and a malformed or misplaced line, or a claim on a page that is not active, as a problem.  
6. **Close-out:** the definition of done in [`.claude/commands/done.md`](../.claude/commands/done.md) (`/done`).  
7. Update `wiki/` when a decision changes; chat is not SoR. A decision goes in its ADR; work goes in its project page and the Open work list in `wiki/home.md`. There is no status entry or status log (ADR-038, superseded 2026-11-29); history is `git log` and the PRs.

## Hooks

A fresh clone needs `git config core.hooksPath .githooks` to enable the pre-commit tracked-file check.

## Where agent instructions live

Each rule has one home, at the lowest layer that holds it: a hook or check, then the tool's message, then the skill, agent or folder `AGENTS.md` of that work, then the root `AGENTS.md`; standing rulings are rows in `wiki/rulings.toml`. `factory/audit/check_agent_docs.py` (part of `factory/check.sh`) fails if these files name a path that no longer exists.

| What | Where | Holds |
|------|-------|-------|
| Rules for every tool | `AGENTS.md` | Daily commands, the close-out rule, owner, subagents, do-nots; capped by `check_agent_docs.py` |
| Close-out steps | `.claude/commands/done.md` | The definition of done; Cursor's close-out points at it |
| Scoped rules | `cats/`, `jmri/`, `jmri/build/schematic/`, `ops/hart-ops/` `AGENTS.md` | Only what applies under that folder; loaded when a session works there |
| Cursor | `.cursor/rules/close-out.mdc`, `.cursor/commands/`, `.cursor/hooks.json` | Generated by `factory/agent/cursor_mirror.py` from the Claude hooks, commands and the whats-left skill; `hooks.json` runs the Claude hooks through `.claude/hooks/cursor_adapter.py` ([ADR-043](decisions/ADR-043-cursor-mirror.md)). Cursor also reads `AGENTS.md`. After a hook, command or skill change, rerun the generator; the `cursor-mirror` check fails until it is |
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
| `data-lane` | One ADR-039 data-masters lane outside `jmri/build/schematic/` and `tools/hartlib/` | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `tool-fixer` | Splits with no change in behaviour, and fixes to repo tools and checks where no other agent owns the paths | Edits in a worktree, ships with `make ready`, no merge | Sonnet (Opus when the fix changes what a check decides) |
| `process-engineer` | The agent and CI process: `factory/agent/`, `factory/ci/`, `.claude/hooks/`, `.github/`, the `Makefile` and the guard tests | Edits in a worktree, ships with `make ready`, no merge | Opus |
| `docs-keeper` | Wiki pages, ADRs, `docs/` and archiving finished pages; no code or data | Edits in a worktree, ships with `make ready`, no merge | Sonnet |
| `advisor` | A second opinion on one small, hard problem (`/advisor`) | Read-only | Fable |

- The definition holds the standing rules. The brief holds only the goal, the scope and what is already ruled out.
- Editing agents ship their own work with `make ready` (`factory/agent/ready.py`): it commits the files they name, merges `origin/main` only when needed, regenerates and checks, pushes, runs `make remote` unless the change is light, and opens the PR; it never merges, deploys or touches a host. The lead writes the attribution lines to `.claude/ready-attribution.json` in the main checkout (gitignored) or names a file in `HART_READY_ATTRIBUTION`. Each project's lead lands its own PRs (`make land PR=N`; no merge queue, GitHub orders the merges, R52; steps in [`merging.md`](../.claude/skills/coordinate/merging.md); `factory/agent/land.py`, which the guard blocks in subagents) and verifies. Website deploys are announced to every session before and after (claims and a lock coming in ML-L2); layout-host deploys stay with the owner. `.claude/hooks/subagent_guard.py` blocks every other git and gh write, deploys and host actions in subagents. It reads only the command line, so the git and gh calls `make ready` makes are held by `ready.py`'s own rules. `Bash` can still write, so read-only also rests on the agent's instructions. Editing agents verify their own `/code-review` findings with `make triage PR=N FINDINGS=<file>` (they cannot launch `finding-verifier`). `.claude/hooks/brief_check.py` (PreToolUse on Agent) warns, without blocking, when an editing agent's brief tells it to run `make land` or to send findings to `finding-verifier` with no `make triage`.
- `make ready` also records who owns the PR: `~/.cache/hart/pr-owners/<N>.json` holds the session id and pid (a subagent's owner is its parent session). It adds `Lane: U-<N> of unowned` to a new PR body that has no `Lane:` line; a re-run with `REPLACE_BODY=1` drops that added line. `.claude/hooks/pr_owner_stop.py` (Stop hook) blocks once per PR when the session owns an open PR whose checks passed or are running and no land job runs, and names `make land PR=N` or a hand-off. The session-start "Unlanded PRs" list (`factory/agent/pr_unlanded.py`, run by `worktree_sweep.py`) names each open `agent/*` PR over 2 hours old with no failing check, no land job and no live owner, and raises a `pr-unlanded:N` owner alarm that drops once the PR is merged or closed.
- Split a job likely to pass 50 turns into stages. At `maxTurns` the agent stops with partial output and can be resumed.
- Agents that edit files may run in parallel, each in its own worktree, when they touch different files and do not need each other's unmerged work (`isolation: "worktree"` branches from `main`, not the current branch). One agent at a time owns a shared generated output (`tables.xml`, panels); the others regenerate it on rebase. Heavy builds and checks go to the uat box (`make remote`). dev-only PanelPro jobs (`make panelpro-test`, SML discovery, screenshots) run one at a time across all sessions.
- A subagent with `isolation: "worktree"` starts with no submodules; `make wt-submodules` checks them out in the current worktree (LE-21, #2530). `git restore <paths>` puts back its own files; the guard allows it only for an agent whose `.claude/agents/<name>.md` in the main checkout sets `isolation: worktree`, in a linked worktree, with no `cd` or `-C` in the line (`.claude/hooks/subagent_allow.py`). Plugin edits (`external/model-railroad-skills`) stay in the lead's own worktree.
- Add an agent only when a task recurs. Do not add agents for deploys or live hardware; those stay visible in the main session.

## JMRI command watcher

`jmri/layouts/hart/scripts/jmri_cmd_watcher.py` is a standing part of the Pi Start Up. The package also copies the file to dev and uat, but it is not in their Start Up lists, so it does not run there. It runs any file dropped at `/tmp/jmri_cmd.py` inside JMRI and writes the result to `/tmp/jmri_cmd.out`, which gives agents a live way to query JMRI. That code has JMRI's full access, so the rules on field turnouts and `track/cmd` apply to it, and subagents cannot reach it: their guard (`.claude/hooks/subagent_guard.py`) allows `ssh` only for plain read-only commands (no quotes, `=`, `$`, redirects or grouping; a short list of programs that cannot write). The guard is a guardrail against mistakes, not a security boundary.

## Layout env

```bash
export JMRI_LAYOUT=hart
```

## Cursor Cloud Agents (secondary tool)

Cloud agents clone **GitHub**, not your dev disk. Uncommitted local work is invisible until push.

1. Confirm GitHub + **hart** are linked: [cursor.com/dashboard/cloud-agents](https://cursor.com/dashboard/cloud-agents) (Environments → select `lnevo/hart`).  
2. Integrations: [cursor.com/dashboard/integrations](https://cursor.com/dashboard/integrations).  
3. Prefer Agents Window → env dropdown **Cloud**, or `/in-cloud` for a cloud subagent.  
4. Repo env defaults: [`.cursor/environment.json`](../.cursor/environment.json) installs what CI installs and runs `./factory/check.sh` once.  
5. Before handoff: commit + `git push -u origin HEAD` on an `agent/...` branch (never push to `main` from agents).

GUI CATS / JMRI on dev stays **local**. Cloud work = XML/scripts/docs + static verify; human launches CATS on the layout host.
