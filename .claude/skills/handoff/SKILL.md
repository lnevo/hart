---
name: handoff
description: Use when the owner says go on a hand-off or a plan with several independent items, when a job is split across parallel subagents, when briefing, tracking, merging or closing out several agents' work, or when setting the progress-line cadence of a long job (ETA and milestone lines, intervals by job length).
---

# Run a hand-off as parallel agents

`AGENTS.md`, "Subagents", says how to pick an agent and when to ask first; the agents' own descriptions say which fits a job. The progress intervals are under "While they run". On "go" for a hand-off, run its independent items as parallel agents without being asked.

## Split

- When another session runs (`ListAgents`), follow the `coordinate` skill first: find the merge queue's coordinator and the files other lanes own. Merge mechanics, merge-driver files and the gates are in [`merging.md`](../coordinate/merging.md); generated files that several PRs regenerate follow the rule there.
- Run `make orient` first: an item on a project page another branch has claimed, or in files a worktree in progress changes, waits or goes to that agent.
- Size each brief to one PR's work and about 40 tool calls; split larger work into two lanes.
- Up to 5 agents, launched in one message, one item each. Items that edit the same files go to one agent, or run one after another.
- `isolation: "worktree"` branches from main, so an item that needs an unmerged branch waits for that merge.
- Deploys, live hosts, signal logic and LE geometry decisions stay in the main session.
- Check the Mac's load (`uptime`) first. Keep about 2 heavy local jobs per session; agents run full checks and suites through `make remote` after pushing.

## Model

Agents in `.claude/agents/` carry their own model. For others: `haiku` for read-only sweeps (every file that names X, is a page stale); `sonnet` for bounded edits, regenerations and site work; `opus` for logic, data-model, refactor and plugin or tool code, passed explicitly: unnamed subagents default to Sonnet (`CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`). Say which agent and model got each item.

## Brief

Setup: before any lane runs `make ready`, the coordinator writes the attribution lines to `.claude/ready-attribution.json` in the main checkout (gitignored; `{"commit": [lines], "pr": [lines]}`, from the session's attribution reminder) or names a file in `HART_READY_ATTRIBUTION`. Without it `make ready` stops. The session id in those lines comes from `CLAUDE_CODE_BRIDGE_SESSION_ID` when Claude Code sets it, so a stale file still gives the right trailer; each run prints the session it used.

Copy the brief template in [`brief-reference.md`](brief-reference.md#brief-template) and fill it in; keep every line.

Every editing agent, named ones in `.claude/agents/` included, ships with `make ready` (`python3 tools/agent/ready.py` with the same options is allowed too): `subagent_guard.py` lets it through and blocks every other git and gh write. A subagent pushes review fixes to its own open PR the same way; `BODY_FILE` then replaces that PR's description, and `MSG_FILE` takes a commit message of more than one line. The coordinator lands every PR. A subagent cannot `git commit`, and its worktree goes when it ends with no commit, so `make ready` is its only checkpoint: every lane runs it after each stage, and the coordinator lands only after the lane's report. A lane whose PR conflicts with main runs `make sync-main` in its worktree, edits the files it lists, runs `make sync-main CONTINUE=1` (`ABORT=1` gives up), and pushes with `make ready`; when to merge main at all is in [`merging.md`](../coordinate/merging.md). A `general-purpose` runner in the PR's own worktree is only for review fixes on an open PR whose lane agent has ended, since a named agent cannot reach that worktree.

## While they run

Set each brief's interval by the job's expected length: under about 10 minutes, start and end lines only; 10 to 30 minutes, a line at least every 3 minutes; longer, every 5. The main session follows the same intervals in its own reports, and logs before and after each long command (full `check.sh`, `make remote`, a build) with its expected duration. Watch the progress folder with a Monitor that polls every `*.log` in it and tracks each file's line count (`tail -F *.log` misses files created after it starts), prefixes each new line with the file's topic, and put new lines on the wave's live dashboard as they arrive (`dashboard` skill), which every hand-off of more than one agent has. Tell the owner only blockers, decisions and merges. Never report a pending agent's result before it arrives.

## Merge and close

The coordinator lands each PR with `make land PR=N` (steps and exit codes in [`merging.md`](../coordinate/merging.md)). Merge mechanics (when main goes back into a branch, merge-driver files, the post-merge watch, Main red, the baseline sweep, the "No failed PRs" gates, docs-only and `make pr-kind` light PRs, batching lanes into fewer PRs): [`merging.md`](../coordinate/merging.md) and [`pr-gates.md`](../coordinate/pr-gates.md). Beside other sessions, merges go through the [`coordinate`](../coordinate/SKILL.md) queue.

1. Code PRs are reviewed once, by their own agent (`brief-reference.md`, Review), which ships all its fixes in one push. The main session does not review them again: it checks that each confirmed finding was fixed, and runs `/code-review low` only when those fixes changed code beyond the finding's own lines. When the agent could not run a review, the main session runs the `/done` step 3 review. Verify the findings with `make triage`, not by hand: save the review's findings as a JSON list of `{file, line, summary, failure_scenario, severity}`, run `make triage PR=N FINDINGS=<file>` (one headless `finding-verifier` per finding, at most 3 at once, under the session cap), read only `~/.cache/hart/triage/<N>/fix-brief.md` and send it to the lane. The lane fixes what is confirmed and checks each PLAUSIBLE one against the code; a "not verified" one is rerun or checked by hand. Leave performance and style for later unless trivial. `/code-review` does not run headless (`claude -p` returns no findings), so the review itself stays a session step. Add a finding that recurs to the Quality list in `brief-reference.md`. After a review, check `git branch --show-current` before committing; it can leave a detached HEAD.
2. Queue PRs that others build on first. When one merges, merge `origin/main` into a remaining one only by the rule in `merging.md`, and regenerate its committed generated files.
3. Deploy once after the last merge if live artifacts changed (`deploy` skill).

## Finish

End with what is done (PR, agent, model), then "nothing left in progress" or what is and why, then loose ends grouped as waiting on the owner, parked, and outside our control. If `not-pending.md` exists in `wiki/` (a parallel PR adds it), drop anything it lists. Ask several owner decisions as multiple choice, up to 4 at a time, recommended option first. An owner ruling about how a skill, tool or check works goes into that skill or the wiki in the lane's own PR; memory keeps only what has no place in the repo (private facts, owner preferences).
