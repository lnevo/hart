---
name: operating-flag
description: Use when the owner says they are operating or done operating, hands the layout to an agent task or takes it back, when a speed-matching job starts or ends, before running the sensor mimic, when a hook blocks a host or layout action because the operating flag is set, or when asked to run tools/hosts/operating.sh.
---

# The Yardmaster flag

The flag says who holds the layout. `tools/hosts/operating.sh` keeps it in `~/.hart_operating` on the Mac, where the agents run. The rule is R74 in `wiki/rulings.toml` (owner, D1215-2925).

## The Yardmaster (R74)

1. One Yardmaster at a time. The flag names the holder: owner (operating or working on the layout), speedmatch (set when a job starts), or agent (one agent, one named task the owner ordered). No holder = idle.
2. The owner sets and clears owner and hands agent to one named task; the agent clears it when done; speed-match sets and clears its own. A flag left set stays set: only whoever set it, or the owner, clears it.
3. Layout computers (Pi, Windows: deploys, PanelPro, STS, shell): agents act only when idle or holding it for that task; never under owner unless the owner says so. Idle, the Windows box and its WSL are open to agents as the Mac is (sessions, ad-hoc shell, builds, tests); under any holder, agents do nothing there but an agent holder for its own task.
4. Layout commands (turnouts, signals): only the current Yardmaster, only through JMRI, never by publishing to command topics directly, never onto an occupied block, every command logged. The one exception is a signal test (below).
5. Sensor mimic: only an agent Yardmaster, after the owner confirms the layout is off (normally LCOS nodes and the command station powered down); clear its retained sensor messages before releasing.
6. Tests, CI, checks, builds, deploy scripts and all no-holder host operations never publish to the layout broker or command the layout, directly or indirectly, whoever holds the flag; they use a fake broker. With no holder, agents use only the defined host scripts (deploy, STS update, PanelPro start and stop, ops-pull) on the Pi with their documented operations, never ad-hoc shell, directly or through a script. On the Windows box, as everywhere, only the Yardmaster commands the layout, and no agent publishes to the broker or writes to JMRI.

## A signal test (R74's one exception)

The owner grants it by name: `! tools/hosts/operating.sh on --by agent <worktree folder> signal debugging, no trains, owner watching`. The script refuses any other reason. Then the holder's main session, never a subagent, runs from that worktree:

`tools/mqtt/signal_debug.py IH432 Red --seconds 10` (Red, Yellow, Green or Dark; 1 to 60 seconds)

- One head for each run and one run at a time. It sends to `track/signalhead/<packed>` and to no other topic. The aspect ignores occupancy and switches, so no train moves on it.
- It runs only while JMRI drives the head: `sml_mode` is `enabled`, JMRI and the bridge are not reported offline, and JMRI's last word for the head is an aspect, not `Unheld`. In any other mode LCOS drives the head, and it cannot go back to JMRI.
- JMRI and CATS do not see the test: they keep showing JMRI's own aspect. If JMRI changes the aspect during the test, the head follows JMRI.
- It reads the flag every second. When the owner takes the layout over, the flag is cleared or it cannot be read, the test ends and the head is still given back to JMRI (exit 1).
- At the end, or when stopped, it sends JMRI's current aspect again. If `sml_mode` is changing it first waits up to 15 seconds, because the bridge drops head messages then. Test messages are never retained, so JMRI's own retained message stays as it was.
- Every message is written to `~/Library/Logs/hart-signal-debug.log` before it is sent.
- Exit 1 means the head may not be back under JMRI: tell the owner. A test killed outright leaves its aspect on the head; run the script again, or have JMRI change the aspect.
- It never starts or stops the LCOS bridge (R12).

## Commands

| Do | Command |
|---|---|
| The owner is operating | `tools/hosts/operating.sh on [reason]` (same as `--by owner`) |
| The owner is done | `tools/hosts/operating.sh off --owner` |
| The owner hands the layout to one task | `tools/hosts/operating.sh on --by agent <worktree folder> [reason]`; add `--layout-off` when the owner confirms the layout is off (the sensor mimic needs it) |
| That task is done | `tools/hosts/operating.sh off --by agent <worktree folder>`, after the mimic cleared its retained messages |
| A speed-matching job | `drop_job.sh` sets `--by speedmatch` itself; once the run's log ends, ask the owner to clear it (`! tools/hosts/operating.sh off --by speedmatch`); the guards refuse it from an agent |
| Read it | `tools/hosts/operating.sh status` (exit 0 when set, 1 when clear; prints the holder and task) |
| Deploy anyway (owner only) | `HART_DEPLOY_WHILE_OPERATING=1` before the deploy: `sync_hart_package.sh` and `redeploy_commit.sh` refuse on their own while the flag is set |

Only the owner runs the `on` lines, `--layout-off` and `off --owner`, typing them with `!` in the session (`! tools/hosts/operating.sh on --by agent <task>`); the guards refuse them from an agent in every form. An agent runs `status`, `guard` and `off --by agent <its own task>`; only the owner or the speed-matching job itself (`drop_job.sh`) clears a speedmatch flag. The task name is the folder of the session's worktree: the main guard matches a session whose working directory resolves inside `<main checkout>/.claude/worktrees/<task>`, then ties the task to the first such session that acts after the flag is set (its session id, kept in `<flag>.session`); any other session, or one it cannot resolve, is blocked. An owner `on` takes over a speedmatch or agent flag; any other second `on` keeps the first. A flag left set is cleared only by its holder or the owner.

## What the guards block

`.claude/hooks/main_guard.py`, while the flag is set, in every session but the agent holder's task:

- host deploys (`sync_hart_package.sh`, `make redeploy`), `pi_quit_panelpro.sh`, `pi_start_panelpro.sh`, `pi_sts_update.sh`
- ssh commands to the Pi that touch JMRI, CATS, java, docker, a shell or a reboot
- any ssh, scp or rsync with the Windows box (`HART_WIN_SSH`); `win_run.sh` and `make remote` exit 3 on their own
- new speed-matching jobs, unless speed matching holds the flag

Whoever holds the flag, and with none set: any command line that names `operating.sh` or the flag file, unless the whole line is one of these. Run them alone, with no quotes, redirect, pipe, `cd` or second command, by the repo path or the absolute path:

- `tools/hosts/operating.sh status`, `tools/hosts/operating.sh guard <word>`, `tools/hosts/operating.sh off --by agent <its own task>`
- `cat`, `git grep -n [<word>]`, `git log [--oneline] [-<n>]` or `git diff [--stat] [<ref>]` of `tools/hosts/operating.sh`, and `git grep -n operating.sh`

Use the Read tool for other looks at the script. A commit message or PR body that names them goes in a file (`make ready BODY_FILE=... MSG_FILE=...`).

Whoever holds the flag: a publish to `track/cmd`, `track/signalhead`, `track/signalmast` or `track/bridge/sml_*`. `tools/mqtt/signal_debug.py` passes only for the agent holder's task. A curl write to JMRI's JSON turnout, signal or route API passes only for the agent holder's task. `subagent_guard.py` blocks all of these for subagents under every holder. With the flag clear it lets a subagent's ssh, scp or rsync reach the Windows box, unless the remote command names the broker, a field topic, a JMRI JSON write or another host. `tools/mqtt-mimic` publishes only for an agent holder with `--layout-off` recorded, and clears its retained topics when it stops.

Mac-only work stays open: tables pull, Mac install, the Mac's PanelPro, `make panelpro-test`.

Agents may ssh to the Pi themselves (host from `HART_PI_SSH` via `tools/env/load_env.sh`, BatchMode); while the flag is set it still blocks JMRI, CATS, java, docker and reboot commands there.

## Sources

- `tools/hosts/operating.sh`, `.claude/hooks/main_guard.py`, `.claude/hooks/subagent_guard.py`, `tools/mqtt-mimic/mimic_bus.py`
- [ADR-025](../../../wiki/decisions/ADR-025-operating-flag.md) (superseded by R74), `docs/jmri/speedmatching/RUNBOOK.md` (`drop_job.sh`)
