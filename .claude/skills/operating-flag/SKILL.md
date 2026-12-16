---
name: operating-flag
description: Use when the owner says they are operating or done operating, hands the layout to an agent task or takes it back, when a speed-matching job starts or ends, before running the sensor mimic, when a hook blocks a host or layout action because the operating flag is set, or when asked to run tools/hosts/operating.sh.
---

# The Yardmaster flag

The flag says who holds the layout. `tools/hosts/operating.sh` keeps it in `~/.hart_operating` on the Mac, where the agents run. The rule is R74 in `wiki/rulings.toml` (owner, D1215-2925).

## The Yardmaster (R74)

1. One Yardmaster at a time. The flag names the holder: owner (operating or working on the layout), speedmatch (set when a job starts), or agent (one agent, one named task the owner ordered). No holder = idle.
2. The owner sets and clears owner and hands agent to one named task; the agent clears it when done; speed-match sets and clears its own. A flag left set stays set: only whoever set it, or the owner, clears it.
3. Layout computers (Pi, Windows: deploys, PanelPro, STS, shell): agents act only when idle or holding it for that task; never under owner unless the owner says so.
4. Layout commands (turnouts, signals): only the current Yardmaster, only through JMRI, never by publishing to command topics directly, never onto an occupied block, every command logged.
5. Sensor mimic: only an agent Yardmaster, after the owner confirms the layout is off (normally LCOS nodes and the command station powered down); clear its retained sensor messages before releasing.
6. Tests, CI, checks, builds and deploy scripts never publish to the layout broker or command anything, whoever holds the flag; they use a fake broker.

## Commands

| Do | Command |
|---|---|
| The owner is operating | `tools/hosts/operating.sh on [reason]` (same as `--by owner`) |
| The owner is done | `tools/hosts/operating.sh off --owner` |
| The owner hands the layout to one task | The owner types `yardmaster agent: <worktree folder>` in that task's session; the prompt hook logs the grant to `~/.cache/hart/yardmaster-approvals.jsonl`. Within 30 minutes that session runs `tools/hosts/operating.sh on --by agent <worktree folder> --approved <the grant's at> [reason]`; the main guard passes it only for that session, task and time (D1215-b8e3). Add `--layout-off` when the owner confirms the layout is off (the sensor mimic needs it) |

The grant check is a guard, not a lock: the guards refuse any agent command, Write or Edit that names the approvals log and record the attempt in `~/.cache/hart/yardmaster-attempts.jsonl`, but an agent could still forge the flag or the log by a route the guards do not read. The parked password grant closes that (D1215-334d).
| That task is done | `tools/hosts/operating.sh off --by agent <worktree folder>`, after the mimic cleared its retained messages |
| A speed-matching job | `drop_job.sh` sets `--by speedmatch` itself; clear it with `tools/hosts/operating.sh off --by speedmatch` once the run's log ends |
| Read it | `tools/hosts/operating.sh status` (exit 0 when set, 1 when clear; prints the holder and task) |
| Deploy anyway (owner only) | `HART_DEPLOY_WHILE_OPERATING=1` before the deploy: `sync_hart_package.sh` and `redeploy_commit.sh` refuse on their own while the flag is set |

Only the owner runs `on`, `on --by owner`, `on --by speedmatch` and `off --owner`, typing them with `!` in the session; the guards refuse them from an agent in every form. An agent runs `on --by agent <task> --approved <at>` only behind the owner's typed grant above. An agent runs `status`, `guard`, `off --by speedmatch` and `off --by agent <its own task>`. The task name is the folder of the session's worktree: the main guard matches a session whose working directory resolves inside `<main checkout>/.claude/worktrees/<task>`, then ties the task to the first such session that acts after the flag is set (its session id, kept in `<flag>.session`); any other session, or one it cannot resolve, is blocked. An owner `on` takes over a speedmatch or agent flag; any other second `on` keeps the first. A flag left set is cleared only by its holder or the owner.

## What the guards block

`.claude/hooks/main_guard.py`, while the flag is set, in every session but the agent holder's task:

- host deploys (`sync_hart_package.sh`, `make redeploy`), `pi_quit_panelpro.sh`, `pi_start_panelpro.sh`, `pi_sts_update.sh`
- ssh commands to the Pi or Windows that touch JMRI, CATS, java, docker, a shell or a reboot
- new speed-matching jobs, unless speed matching holds the flag

Whoever holds the flag: a publish to `track/cmd`. A curl write to JMRI's JSON turnout, signal or route API passes only for the agent holder's task. `subagent_guard.py` blocks all of these for subagents under every holder. `tools/mqtt-mimic` publishes only for an agent holder with `--layout-off` recorded, and clears its retained topics when it stops.

Mac-only work stays open: tables pull, Mac install, the Mac's PanelPro, `make panelpro-test`.

Agents may ssh to the Pi themselves (host from `HART_PI_SSH` via `tools/env/load_env.sh`, BatchMode); while the flag is set it still blocks JMRI, CATS, java, docker and reboot commands there.

## Sources

- `tools/hosts/operating.sh`, `.claude/hooks/main_guard.py`, `.claude/hooks/subagent_guard.py`, `tools/mqtt-mimic/mimic_bus.py`
- [ADR-025](../../../wiki/decisions/ADR-025-operating-flag.md) (superseded by R74), `docs/jmri/speedmatching/RUNBOOK.md` (`drop_job.sh`)
