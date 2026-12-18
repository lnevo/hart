# Lead and workers

Stays with the lead: `make land`, `make triage`, `make sync-main KEEP=`, `make wt-rm`, deploys, anything that writes to the Pi or the Windows box, project-page edits, owner questions (`make ask`), and writing `.claude/ready-attribution.json` before the first worker ships. The lead files `make ask` and keeps launching unblocked lanes; it is never cleared while workers run, and hands them off by name first.

Workers ship only through `make ready`. On a refused command, a permission prompt or a Windows timeout they stop and report it in the hand-back; they never wait and never ask the owner. A fix round that leaves the head unmoved is not done. Workers never launch workers. Reviews go through the lane workflow.

When a worker's PR lands or closes, the lead stops that worker (TaskStop). A lead or session is not done, and does not set 'done - clear me', while any task it started is still running: it stops the task or hands it off by name first. Before saying done, setting 'done - clear me' or handing over: list your background tasks and stop or hand off by name every one still running.

Small mechanical jobs are done by scripts, not agents; a script may start an agent when the step needs judgment. An API worker never waits for a free session: it runs on its own call, and its lead reads the result when it ends.
