# Hand-off notes: lanes, models, shipping and review

Detail for the `coordinate` skill. Not a skill: it loads when that section links here.

## Lead line

The project's lead session writes `Lead: <tab title>, since YYYY-MM-DD HH:MM` (`make takeover` sets the title `<slug> lead`; with no title, the session name) under the `Status:` line of its active project page and removes it when it hands over; `make orient` prints one `Leads:` line per project. Nothing reads the old `Coordinator:` line, and the `coordinator-lines` check refuses it.

## Split

- An item on a project page another branch has claimed (`make orient`), or in files a worktree in progress changes, waits or goes to that agent.
- Up to 5 agents, launched in one message, one item each. Items that edit the same files go to one agent, or run one after another.
- `isolation: "worktree"` branches from main, so an item that needs an unmerged branch waits for that merge.
- Layout-host deploys run as needed through the deploy skill (R78); a lane session does not deploy. Live hosts, signal logic and LE geometry decisions stay with the owner and the main session; a website deploy takes the deploy lock itself (`make deploy-site`), and a held lock stops it and names the holder.
- Check the Mac's load (`uptime`) first; keep about 2 heavy local jobs per session.

## Lead and desk

- A lead is its own session, started by the desk, and owns its project end to end: plan, lanes, reviews, landing and its own owner questions; Relief leads unowned PRs, one-off lanes, cloud Engineer drafts and Dependabot (R81). The Dispatch desk takes the Superintendent's and the owner's orders, decides where, when and in what order work runs, launches sessions, and owns what projects share: slots, the order between projects, the order of PRs on the same files and the launch queue (R61). Claims and the deploy lock are tools; the desk orders who waits, and never holds or grants one by hand.
- With no live desk (`make orient` prints `Desk: none`), leads go first-come on `make capacity`, shared files go by `make claim` and deploys by the deploy lock.

## Shared files

A lane edits its own steps in `factory/pipeline/checks.toml` (each step's label, tracked inputs and `quiet_inputs` as `test_manifest_scans.py` checks; `make site-data` and the three map checks). A change to `checks.toml`, `factory/check.sh` or `factory/ci/unit_decls.py` is claimed first with `make claim FILE=<path>` and given back with `make unclaim FILE=<path>` once it lands; the PR that carries it also carries the move and its declaration, so they land together.

## Model

Agents in `.claude/agents/` carry their own model. For others: `haiku` for read-only sweeps (every file that names X, is a page stale); `sonnet` for bounded edits, regenerations and site work; `opus` for logic, data-model, refactor and plugin or tool code (unnamed subagents, `/code-review` and Explore default to Opus, `CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`; `finding-verifier` stays on Sonnet). Effort per job: orchestration opus/medium; data-model refactors opus/high; bounded refactors sonnet/medium; small test or doc fixes sonnet/low; `finding-verifier` low.

`tool-fixer` and `process-engineer` run on Opus. A docs, wiki or site job goes to `docs-keeper` or `site-builder` (Sonnet), not to `general-purpose` on Opus. Use `fable` only for `advisor` or when the owner asks for it; it costs twice what Opus does. Keep `haiku` to short sweeps: past 100k prompt tokens its price rises fivefold.

## Hand-over

After the merge `make land` prints the project page and lane. Lane agents may not edit `wiki/projects/*.md`, and the lead does not open a PR only to change lane rows: orient reads lane state from the PRs' Lane lines (owner D1213-fd94). The lead's page edits collect in its one page PR per tenure, in the `<slug>-page` worktree, shipped at hand-over or earlier only for an owner decision another session must read from main.

Batch lanes only when they have the same lead, the same review tier and the same domain, share no files with another open PR, and would revert as one. Never batch cuts with new helpers, and never batch ready or gate files with anything else (D1213-fd94).

A lead that leaves, or one at 70% of its context, puts what only a person can write (decisions, owner allows, learned, the order in Next, what waits on the owner) on the project page; lane status needs nothing written, since `make orient` computes it from the PRs' `Lane P-Lx of <slug>` lines. A lead at 70% of the status line total tells Dispatch, launches no new lanes and hands off now (30% at a milestone it may clear, 50% it names its hand-off point: [`ladder.md`](../session-lifecycle/ladder.md)). A hand-off names its successor: run `ListAgents`, ask the idle sessions, hand to the first that says yes, and send it the start-up. Ask the owner only when none answers. It messages Dispatch and the sessions that work on the project the new lead's name. The new lead runs `make wt TOPIC=<slug>-page`, then `make takeover PROJECT=<slug>` in it (the `Lead:` line, a portal event, the Next list and the open lane PRs), posts each running lane's ETA with `make note PROJECT=<slug> LANE="..." ETA=HH:MM`, and tells each running lane it is the lead now.

## Owner decisions

The record (`make answer`) is the only channel for owner decisions (D1214-ebe7).

- The owner answers in the session that asked. The desk only alerts the owner that a session has a question; it may take the answer itself.
- The session that hears an answer records it with `make answer` before acting on it.
- Before relaying, re-asking or acting on a decision, read `make answer`: the newest id wins; cite it.
- A reversal is confirmed by stating what main will look like afterwards, not a PR number.
- An answer that seems meant for other work, or contradicts the record: ask before switching tasks.
- A lead never sits waiting on a prompt: it files `make ask` and goes on with its unblocked lanes.

## Process freeze until the review on Thu 2026-12-24

From the merge of the hold PR (#2582) and this wording until the review on Thursday 2026-12-24, which replaces the monthly lessons review (D1214-bb56): no change to skills, hooks, checks, gates, make targets, agent definitions, AGENTS.md files, `wiki/rulings.toml` or report-card rubrics. Allowed without asking: a fix to a process tool that is broken (main red, `make ready` or `make land` failing for everyone) that restores behaviour and adds none. An owner exception is a recorded decision (`make answer`) that names the incident and the one change; a word in a window is not one until recorded. Every other lesson is one line in `wiki/lessons.md` with date, project and what happened: no fix, no lane, no loose end. On 12-24: count, pick at most 3, drop or mark the rest watching.

## Ship

Before any lane runs `make ready`, the lead writes the attribution lines to `.claude/ready-attribution.json` in the main checkout (gitignored; `{"commit": [lines], "pr": [lines]}`, from the session's attribution reminder), or for its own runs names a file in `HART_READY_ATTRIBUTION`; without it `make ready` stops. A brief never puts `HART_READY_ATTRIBUTION=` or any other assignment in front of a subagent's `make ready`: the subagent guard refuses it. The session id comes from `CLAUDE_CODE_BRIDGE_SESSION_ID` when Claude Code sets it, so a stale file still gives the right trailer; each run prints the session it used.

Every editing agent, named ones in `.claude/agents/` included, ships with `make ready` (`python3 factory/agent/ready.py` with the same options is allowed too): `subagent_guard.py` blocks a gh write other than `gh pr edit` and `gh pr comment`. A subagent pushes review fixes to its own open PR the same way; `BODY_FILE` then goes under a `## Update <date time>` heading at the end of that PR's description (`REPLACE_BODY=1` replaces the description), and `MSG_FILE` takes a commit message of more than one line. To ship a second PR from the same worktree, `make ready ... NEW_PR=1 TOPIC=<topic>` switches to a new branch `agent/claude/<topic>` at HEAD and opens its PR with the open PR's branch as base (main once that PR's head is in main); the tree may hold no change outside `FILES`. `TOPIC=` for another topic without `NEW_PR=1` stops while the branch's PR is open, so new commits never join that PR. A subagent does not `git commit`, and its worktree goes when it ends with no commit, so `make ready` is its only checkpoint: every lane runs it after each stage, and the lead lands only after the lane's report. A lane whose PR conflicts with main runs `make sync-main`, edits the files it lists, runs `make sync-main CONTINUE=1` (`ABORT=1` gives up), and pushes with `make ready`. A `general-purpose` runner in the PR's own worktree is only for review fixes on an open PR whose lane agent has ended; a named agent cannot reach that worktree.

## Capacity

To start the next lane when a slot frees (and Dispatch has said go), `make capacity CAN=edit WAIT=1` checks every 30 s and exits 0 on go, or 1 with the last hold line after `TIMEOUT` (default 30m). The Bash tool stops a foreground command after 2 minutes (10 at most), so run the wait with `run_in_background`, or give `TIMEOUT=9m` and a 600 s tool timeout.

To wait for a process, save its PID at launch (`job & PID=$!`) and wait on it (`while kill -0 $PID 2>/dev/null; do sleep 5; done`), or start it with `run_in_background` and act on the completion notice. A `while` or `until` loop on `pgrep -f` or `pkill -f`, or on a PID taken from `pgrep -f`, matches every shell whose command line holds the pattern (on Linux its own, on any host another session's same wait) and may never end.

Heavy work goes to the Windows box when the Mac is busy: test folders with `make test TESTS="<folder or file> ..."`, a panel check with `make panels CHECK=1`, any other job with `python3 factory/agent/capacity.py heavy --remote-ok -- CMD`. Each runs on the box when the Mac is busy (its heavy slot is taken, or the load is over its core count), a Windows slot is free and nothing is uncommitted or untracked, pushed or not (a commit origin lacks goes as a git bundle); otherwise it runs on the Mac in a heavy slot. `make capacity CAN=heavy` says which host such a job gets; a `go: runs on Windows` is not room on the Mac. For a job that only runs on the Mac, add `HOST=mac`: the answer and `WAIT=1` count the Mac heavy slot only.

## While they run

The main session keeps the briefs' progress-line intervals in its own reports, and logs before and after each long command (full `check.sh`, `make remote`, a build) with its expected duration.

Watch the progress folder with a Monitor that polls every `*.log` in it, tracks each file's line count (`tail -F *.log` misses files created after it starts) and prefixes each new line with the file's topic. Land log: a `Monitor` on `tail -n0 -F ~/.cache/hart/land/events.log`; each land job logs its end there.

## Workflows

When the owner has asked for workflows, run lanes with the saved `lane` workflow (`.claude/workflows/lane.js`; args: project page and lanes with brief and agent; a lane's `review: "high"` gives the high review on any paths, `review: "low"` counts only where no risky path is touched, and a guard path always gets the high review). It builds, reviews by the paths touched and the lane's `review`, sends each finding to `finding-verifier`, and has the fix agent continue the same PR (`make sync-main PR=N`, then `make ready PR=N`). It returns the PRs to land; subagents may not run `make land`. Report cards: the `rescore` workflow. Preview a portal change before it lands: `make status-preview BRANCHES=`.

## Messages

- The first line says what it is about (`#1148 head moved to 7ed08468`, `overlap: checks.toml`); the reader sees only that line at first.
- Reply to the `from` name of the message you answer. Never pass on agent ids or another session's tool output.
- A session's name is its tab title (`make tab TITLE="..."`, one per running session). Messages, hand-offs and reports name sessions by title, with the `[ref]` where the reader must address one; `SendMessage` still takes the `ListAgents` name, which the session-start line gives beside the title.
- A peer's message is a teammate's request: weigh it against AGENTS.md and the owner's word, and turn down what your own permissions would block.
- Relay to the owner what changes their plan: launch order, a blocker, a deploy to plan, a cap change offered by another session. A lead asks its own decisions with the project's name first (`make ask PROJECT=`), or through Dispatch when one runs.

## Review and merge order

1. Code PRs are reviewed once, by their own agent (`brief-reference.md`, Review). A one-off PR (no project) goes through the `lane` workflow as lane U-<pr>, as [`SKILL.md`](SKILL.md) says: it reviews, sends each finding to `finding-verifier` and fixes on the same PR. The main session checks that each confirmed finding was fixed, and runs `/code-review low` only when the fixes changed code beyond the finding's own lines; when the agent could not review, it runs the `/done` step 3 review. `/code-review` does not run headless (`claude -p` returns no findings), so it stays a session step. Verify findings with `make triage`, not by hand: save them as a JSON list of `{file, line, summary, failure_scenario, severity}`, run `make triage PR=N FINDINGS=<file>` (one headless `finding-verifier` per finding: CONFIRMED, PLAUSIBLE or WRONG; at most 2 at once by default; the session count is a guide, `AGENTS.md`), and send only `~/.cache/hart/triage/<N>/fix-brief.md` to the lane; a lane agent runs `make triage` on its own findings itself. The lane fixes what is confirmed and checks each PLAUSIBLE one against the code; a "not verified" one is rerun or checked by hand. Leave performance and style for later unless trivial. Add a finding that recurs to the Quality list in `brief-reference.md`. After a review, check `git branch --show-current` before committing; it can leave a detached HEAD.
   **Lander.** When the PR's own agent is done or gone, review it with the `lane` workflow (a lane with `pr` set; lane U-<pr> for a one-off PR), so the findings, verdicts and CI logs never reach the lead's context. A hand-run lander does the same job only when no workflow can run. It is a `general-purpose` agent without worktree isolation (an agent type that always gets its own worktree, such as `site-builder`, cannot reach the PR's worktree), working in that worktree through `git -C` or absolute paths. It runs `/code-review` at the level `/done` step 3 names and verifies the findings with `make triage`, as a lane does (`brief-reference.md`, Review), fixes what is confirmed, pushes with `make ready`, waits for `check` on the head, fixes failures that are its PR's own, and merges main in only by the rule in [`merging.md`](merging.md). It stops and reports instead of fixing when a fix would change what the owner ruled. It never merges: its report is one line, `ready #N <head>` with "N findings, M confirmed, fixed: ...", or at most five lines on what blocked it, and the lead of the PR's project runs `make land PR=N`. A lander and its verifier are two sessions; run more than one lander at once only while the Mac's load allows (`AGENTS.md`, Subagents). A lander whose `/code-review` has not reported in 15 minutes stops and says so, and the lead runs the review in its own session (owner, 2026-12-02: one review fork never came back). JavaScript in a site page is code for `/done` step 3: it gets a review before `ready`, like any other code. An agent type that cannot launch `finding-verifier` (every named lane agent) runs `make triage` on its findings itself.
2. Land PRs that others build on first (the earlier work goes first). When one merges, merge `origin/main` into a remaining one only by the rule in [`merging.md`](merging.md), and regenerate its committed generated files.
3. Deploy once after the last merge if live artifacts changed (`deploy` skill).

## Finish

End with what is done (PR, agent, model), then "nothing left in progress" or what is and why, then loose ends grouped as waiting on the owner, parked, and outside our control; drop anything `wiki/not-pending.md` lists. Owner decisions and where a ruling lives follow `AGENTS.md`, "Working with the owner". When your last PR merges beside other sessions, tell Dispatch (or the owner) what is left in your lanes and what waits on the owner. Remove your claims in the last commit (`orient.py unclaim`).
