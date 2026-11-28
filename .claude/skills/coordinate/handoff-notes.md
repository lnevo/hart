# Hand-off notes: lanes, models, shipping and review

Detail for the `coordinate` skill. Not a skill: it loads when that section links here.

## Split

- Run `make orient` first: an item on a project page another branch has claimed, or in files a worktree in progress changes, waits or goes to that agent.
- Up to 5 agents, launched in one message, one item each. Items that edit the same files go to one agent, or run one after another.
- `isolation: "worktree"` branches from main, so an item that needs an unmerged branch waits for that merge.
- Deploys, live hosts, signal logic and LE geometry decisions stay in the main session.
- Check the Mac's load (`uptime`) first. Keep about 2 heavy local jobs per session; agents run full checks and suites through `make remote` after pushing.

## Shared files

A lane edits its own steps in `tools/pipeline/checks.toml` under the owning session's rules (each step's `git` field, label, tracked inputs and `quiet_inputs` as `test_manifest_scans.py` checks; `make map` and the three map checks) and asks that owner for a look before "ready". Changes to `tools/check.sh` and `tools/audit/check_stamps.py` go to the owner; it may let the lane's PR carry the edit, so that a move and its declaration land together.

## Model

Agents in `.claude/agents/` carry their own model. For others: `haiku` for read-only sweeps (every file that names X, is a page stale); `sonnet` for bounded edits, regenerations and site work; `opus` for logic, data-model, refactor and plugin or tool code, passed explicitly: unnamed subagents default to Sonnet (`CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`). Say which agent and model got each item. Effort per job (owner: "appropriate models and efforts"): orchestration opus/medium; data-model refactors opus/high; bounded refactors opus/medium; small test or doc fixes sonnet/low; `finding-verifier` low.

## Hand-over

When the coordinator leaves, it writes the queue to a hand-off file: the order, each PR's state and head commit, who owns which files, and what waits on the owner. It messages every session the new coordinator's name, and moves the `Coordinator:` line. The new coordinator confirms with each session that it now gives the "go" before it gives one.

## Ship

Setup: before any lane runs `make ready`, the coordinator writes the attribution lines to `.claude/ready-attribution.json` in the main checkout (gitignored; `{"commit": [lines], "pr": [lines]}`, from the session's attribution reminder) or names a file in `HART_READY_ATTRIBUTION`. Without it `make ready` stops. The session id in those lines comes from `CLAUDE_CODE_BRIDGE_SESSION_ID` when Claude Code sets it, so a stale file still gives the right trailer; each run prints the session it used.

Every editing agent, named ones in `.claude/agents/` included, ships with `make ready` (`python3 tools/agent/ready.py` with the same options is allowed too): `subagent_guard.py` lets it through and blocks every other git and gh write. A subagent pushes review fixes to its own open PR the same way; `BODY_FILE` then replaces that PR's description, and `MSG_FILE` takes a commit message of more than one line. A subagent cannot `git commit`, and its worktree goes when it ends with no commit, so `make ready` is its only checkpoint: every lane runs it after each stage, and the coordinator lands only after the lane's report. A lane whose PR conflicts with main runs `make sync-main` in its worktree, edits the files it lists, runs `make sync-main CONTINUE=1` (`ABORT=1` gives up), and pushes with `make ready`. A `general-purpose` runner in the PR's own worktree is only for review fixes on an open PR whose lane agent has ended, since a named agent cannot reach that worktree.

## While they run

Watch the progress folder with a Monitor that polls every `*.log` in it and tracks each file's line count (`tail -F *.log` misses files created after it starts), prefixes each new line with the file's topic, and put new lines on the wave's live dashboard as they arrive (`dashboard` skill). Land log: a `Monitor` on `tail -n0 -F ~/.cache/hart/land/events.log`; each land job logs its end there.

## Review and merge order

1. Code PRs are reviewed once, by their own agent (`brief-reference.md`, Review). The main session checks that each confirmed finding was fixed, and runs `/code-review low` only when the fixes changed code beyond the finding's own lines; when the agent could not review, it runs the `/done` step 3 review. `/code-review` does not run headless (`claude -p` returns no findings), so it stays a session step. Verify findings with `make triage`, not by hand: save them as a JSON list of `{file, line, summary, failure_scenario, severity}`, run `make triage PR=N FINDINGS=<file>` (one headless `finding-verifier` per finding: CONFIRMED, PLAUSIBLE or WRONG; at most 3 at once, under the session cap), and send only `~/.cache/hart/triage/<N>/fix-brief.md` to the lane. The lane fixes what is confirmed and checks each PLAUSIBLE one against the code; a "not verified" one is rerun or checked by hand. Leave performance and style for later unless trivial. Add a finding that recurs to the Quality list in `brief-reference.md`. After a review, check `git branch --show-current` before committing; it can leave a detached HEAD.
2. Queue PRs that others build on first. When one merges, merge `origin/main` into a remaining one only by the rule in [`merging.md`](merging.md), and regenerate its committed generated files.
3. Deploy once after the last merge if live artifacts changed (`deploy` skill).
