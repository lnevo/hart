# Lessons

The one log of lessons and things to improve that are not a missed definition of done, an incident or an owner ask (owner D1213-8412). A lesson here is not a loose end, an Open work line or a new project.

How it works:

- **Adding.** One line per lesson under "Log": the date, the project or lane, and what went wrong or could be better, in a sentence. A project close that asks no retro (`make close-project` without `RETRO=`) puts its lessons here.
- **Retros.** A retro is asked only on a missed definition of done, an incident or an owner ask (`make close-project PROJECT=<slug> RETRO=miss|incident|owner`), with at most 3 fixes, each a lane, a PR or none.
- **Review.** Monthly, on the report cards' rescore day (owner D1213-6e87). The first review is Thu 2026-12-24 and replaces that month's (D1214-bb56); count its friction from 2026-12-14 (merge of #2582). Count the month's friction from the per-day `friction` counts in `work.json` (`factory/status/merge_flow.py`) since the last review's date and set the counts beside the log. Pick at most 3 lessons to fix, each a lane or a PR. Every other line is dropped (deleted) or marked `watching` with the review date. Write the review's date, the counts and the picks under "Reviews".

## Log

- 2026-12-13, repo-trim P1 (#2550): the high review left 7 nits on the progress lines, none fixed: a skipped or timed-out suite counts its guessed tests as run (random_order.py); run_tests.py --here records timings on CI while the other writers skip CI; the ETA median never ages old rows and mixes sequential and parallel 'unit' runs (run_progress.py); a run slower than its past prints "~0s left" until it ends; ready.py's step finish runs only on OSError and ReadyError, not in a finally; an unlisted step name is taken as the last step; ready.py's cwd test switch turns logging off when make ready runs from a subfolder.
- 2026-12-13, loose-ends (lead tenure page, D1213-fd94): a tenure page worktree needs a marker the worktree sweep honours. A page Claimed line is not one, and a branch name an earlier PR used (`agent/claude/loose-ends-page`, LE-0 #2496) reads as `reused` and up for grabs. A fresh branch name with uncommitted edits reads as `no-pr-dirty`, which the sweep keeps as live work.
- 2026-12-13, loose-ends (LE-11 + LE-22 batched in #2554, D1213-fd94): a PR body's Lane line names one lane id, so the batched lane (LE-22) kept an ETA that passed. No command marks a lane merged or clears its ETA; the lead moved the ETA to the close. Batching under D1213-fd94 needs a Lane line for several ids, or a way to end a lane's ETA.
- 2026-12-14, desk: scoring churn came from poor communication: changes went ahead without a plan or an understanding of the problem.
- 2026-12-14, desk: owner questions were in codes, so lanes and decision ids were unreadable. Ask in plain words, with the context and the advisor's advice.
- 2026-12-14, process (D1214-54aa): make capacity only gates new launches. Tonight it held back the provisional-names worker while a Windows slot was held by a worker re-running make ready for #2585, which had already merged. Capacity should report jobs that hold slots for merged or closed PRs.
- 2026-12-14, process: subagents of one session share its scratchpad, and two lane agents overwrote each other's PR body file there (#2584, #2587). Give each body file a unique name, such as the PR or lane id.
- 2026-12-14, desk: keep one lead per project that the owner can talk to. Slim down what leads do, generate briefs automatically and feed the dashboard, and use more background agents so sessions need clearing less. Scripted /clear is parked.
- 2026-12-14, desk: answers were sometimes taken from the wrong question or session. Rule: after a multiple-choice batch, read back all the final answers before starting; for a single question, go ahead unless the choice seems odd (for example, given in the wrong session), and then push back.
- 2026-12-14, process: trace the CO-L4 worktree removal (archive/history/wiki/projects/car-cards-optimize.md:71).
- 2026-12-14, process: let the rescore and lane workflows pass LOCAL=1 (ux-facts.md:63).
- 2026-12-14, process: warn at /clear while subagents run.
- 2026-12-14, process: guard coverage for general-purpose workers: the subagent guard runs from named agents' frontmatter only.
- 2026-12-14, process: the subagent_guard false-block rate is high, about 200 blocks since 12-12 (~/.cache/hart/hooks/blocks.jsonl).
- 2026-12-14, process: whether make wt-submodules passes the auto-mode classifier in wf_* worktrees is unchecked.
- 2026-12-14, process: CI's docs-only check job did not pass HART_PR_BODY, so a docs PR that grows AGENTS.md failed whatever its `AGENTS.md grows:` line said (#2586; fixed by the CI body PR tonight).
- 2026-12-14, process: a new project's PRs no longer show as unowned (make ready writes 'Lane <id> of wiki/projects/<slug>.md' and the portal reads pages that exist only on a branch); only a hand-written 'Lane: <slug> <id>' line before the page lands still shows as unowned (factory/agent/work_state.py:164).
- 2026-12-14, process: a worker kept re-running make ready on the Windows box after its PR (#2585) had merged, holding a Windows slot while capacity was full. make land or the lane workflow could stop a PR's worker automatically when the PR merges.
- 2026-12-14, U-ready-merged: a worker re-ran make ready on a branch whose PR (#2585) had merged and held a Windows slot while capacity was full; make ready now refuses a branch whose PR is merged or closed.
- 2026-12-14, process (#2589): when gh fails, make ready goes on but prints no note, because pr_view returns None for both a gh failure and no PR; for the 12-24 review.
- 2026-12-14, process: two workers' PRs merged with titles that were not titles: #2588 the freeze reason, #2589 the brief's first line with a scratchpad path. make ready takes TITLE from MSG's first line when TITLE is not given. Retitled by hand.
- 2026-12-14, ci-repeat-work PM (#2611): a worker stopped its own make ready with `kill 7966 11062`, PIDs taken from `pgrep -f "make ready ONEOFF"`, which matches any session's run; it never checked their parent or folder. Every make ready log from 11:18 to 12:50 ended normally, so no other run was found broken, but that was luck. A worker stops only the jobs it started, by its own task id or the tool's own cancel, never a PID taken from ps or pgrep.
- 2026-12-18, Superintendent: controls and tests were built for conditions that never happen (a per-photo backup test, an exemption row, a guard against a deliberate removal). Roster photos come from git (jmri/resources/roster), so any deployed photo can be restored from history; a per-deploy copy added nothing. Put controls where the real harm is.
- 2026-12-19, test-cleanup G (#2838): the deploy-builds cut was estimated from a stale "100 s" code comment and promised 2 to 3 minutes; a stage takes about 10 s and the cut saved 8 s. Time one unit before estimating a cut.
- 2026-12-19, Superintendent: JOB 9's result sat on #2780 for an hour unseen; the reader looked at the last two comments only and the result was not pasted into #2778. Read the whole crew thread since the last job; the cloud-engineer skill (#2834) now pastes results into #2778.
- 2026-12-19, Superintendent (hq-decisions-page): the first Astra run ran in a read-only sandbox, wrote no file and still ended "exit 0" with its notes printed. Crew runs need `-s workspace-write`, and the lead checks the output file exists before reporting.
- 2026-12-19, process: lanes noted under unowned with plain ids (C, T1, T10, T2b, T4, T6, T7, T8, private-guard-pr2) could not be ended: make lane-end PROJECT=unowned takes only U-<n>. Fix queued with the desk.
- 2026-12-19, desk: a green PR (#2834) waited about 40 minutes with nobody landing it. Every green PR has a named lander in the lane table or the desk queue.

## Reviews
