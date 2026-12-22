# Lead and workers

One task per agent, with a short brief. The lead keeps the overall picture. Workers report numbers and conclusions, without file dumps. The lead hands off at the context ladder's limit ([`ladder.md`](../session-lifecycle/ladder.md), 70%) instead of carrying on.

Brief practices, for every brief and every editing agent:
- Before adding a test or check, name what already covers the case, and reuse or extend it instead.
- Report what the change adds in seconds per run and in lines.
- Run each command once, with no polling. A check may run again after a fix. A timing is read once, from the tool's own output.

Stays with the lead: `make land`, `make triage`, `make sync-main KEEP=`, `make wt-rm`, deploys, anything that writes to the Pi or the Windows box, project-page edits, owner questions (`make ask`), and writing `.claude/ready-attribution.json` before the first worker ships. The lead files `make ask` and keeps launching unblocked lanes; it is never cleared while workers run, and hands them off by name first.

Workers ship only through `make ready`. On a refused command, a permission prompt or a Windows timeout they stop and report it in the hand-back; they never wait and never ask the owner. A fix round that leaves the head unmoved is not done. Workers never launch workers. Reviews go through the lane workflow. A PR that touches `factory/ci/`, `factory/agent/`, `.claude/hooks/`, `.github/` or the `Makefile` also gets a read-only review from the outside crew: Astra through Codex and Grok through Cursor (the crew roster, `ROSTER.md` in the crew-models job folder, says how to call each). The lead puts the diff in the job's brief, and their findings go through `finding-verifier` like any other. Site and docs PRs skip it.

When a worker's PR lands or closes, the lead stops that worker (TaskStop). A lead or session is not done, and does not set 'done - clear me', while any task it started is still running: it stops the task or hands it off by name first. Before saying done, setting 'done - clear me' or handing over: list your background tasks and stop or hand off by name every one still running.

Small mechanical jobs are done by scripts, not agents; a script may start an agent when the step needs judgment. An API worker never waits for a free session: it runs on its own call, and its lead reads the result when it ends.

Sibling lanes get files that do not overlap, and a shared page (for example `wiki/projects/timings.md`) has one owner; the conflicts on #3048, #3050 and #3055 came from sibling lanes editing the same files.
