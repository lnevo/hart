# Dashboard samples

`samples` docs hold {at, mac_load1, mac_cpus, win_load1, win_cpus, win_remote_runs, sessions, subagents, claude_total}, one every 2 minutes.

- Run `Monitor` on `.claude/skills/dashboard/sampler.sh <scratchpad>/dash/samples.jsonl` with a 30-minute timeout. Whoever holds the Monitor starts it again when it ends.
- The sampler prints `SYNC HH:MM` every 10 minutes. When that line appears, write the lines added since the last sync with `samples <file> --since <last SYNC HH:MM>`; each doc gets id `sHHMM` from its own `at`.
- The sampler counts sessions (claude processes on this Mac) and subagents (task outputs written in the last 3 minutes) itself. Do not count with `ListAgents`: a steward lacks it.
- If counts are missing for a stretch, estimate them from file times: a session runs from the first to the last write of its transcript (`~/.claude/projects/*/*.jsonl`), an agent from the first to the last write of its task output. Add `"estimate": true` to those samples docs (stored, not shown).
- The samples show the load the session cap rule reads (`coordinate` skill, Start step 4); job times against earlier runs show slowdown.

