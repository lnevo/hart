---
name: session-lifecycle
description: Use when the owner asks this session's name or address, says to hand off to another session (hart-xx), asks "are you done", "what are you running", "ready to clear", "how is your context", says you have background shells or open shells, or is about to /clear or /exit this session.
---

# A session's own start, hand-off and end

The owner should never have to chase a session's leftovers. This covers one session; a lead that hands over its project also follows "Hand-over" in the coordinate skill's [`handoff-notes.md`](../coordinate/handoff-notes.md).

## Name and address

`ListAgents` prints it first: "This session is hart-xx". The name is the address: another session sends to it with `SendMessage` and that name. Answer with the name in one line. Never give a socket path or session id.

## What is running

Answer "are you done", "what are you running" or "you have shells" from the state, not from memory: background shells and tasks this session started, subagents still running, servers it started (a preview `http.server`, `serve_portal.py`), Monitors, and open PRs or `make land` tickets it holds. Name each one with what it waits for and its ETA.

## Hand-off to another session

On "hand off to hart-xx":

A hand-off names its successor: run `ListAgents`, ask the idle sessions, hand to the first that says yes, and send it the start-up. Ask the owner only when none answers.

1. Put what only a person can write on the project page: decisions, owner allows, what was learned and the Next list (what is left, with the agent or owner part of each). Lane status needs nothing: `python3 factory/agent/lanes.py status` and the session-start hook compute it from the PRs whose body starts `Lane P-Lx of <slug>`. There is no separate hand-off file.
2. A standing ruling the owner gave goes in `wiki/rulings.toml` with its enforcer first; corrections are already in the work.
3. `SendMessage` the target: one line with the project slug, `make takeover PROJECT=<slug>`, and any running job with its log. Tell Dispatch the new lead's name when a Dispatch session runs. Wait for its reply before you stand down.
4. Clear yourself: `make clear-self HANDOVER=<file> TASKS=closed` as the last action of the turn ([`clear-session.md`](clear-session.md)).

A session told "take the hand-off" (also after /clear) runs `make wt TOPIC=<slug>-page`, then `make takeover PROJECT=<slug>` inside that worktree: it sets the page's `Lead:` line there (from the main checkout it refuses and logs nothing; the page's PR goes out with make ready and make highball), logs the change, and prints the page's Next list and the lane PRs still open. That worktree is the tenure's one page PR (owner D1213-fd94): the Lead line, decisions, Next and hand-over notes collect in it and ship once, at hand-over, or earlier only when it records an owner decision another session must read from main. No PR edits only lane rows. Then it posts each running lane's ETA with `make note PROJECT=<slug> LANE="P-L1 P-L2" ETA=HH:MM`. Then start the lanes that are ready (their Starts after is met) without asking the owner for a go, unless the owner said to wait; with a Dispatch session running, wait for its go first. `make wt PROJECT=` and `make note PROJECT=` take only a slug that has a page in `wiki/projects/`.

After /clear, a lead reruns `make takeover PROJECT=<slug>`; this is now a fallback. /clear gives the session a new session id (the attribution id stays), and the new transcript's first lines name the old id in a `derived-from` record. `make orient` and the status line's context gauge (`statusline_context.py`) follow those records (`session_registry.lineage`), so a takeover logged under an id the session had before a /clear still counts, unless another session took the project over since. The rerun is needed when that chain is broken (a transcript moved or deleted); orient then says the lead is no longer running.

## Ready to clear or exit

Before saying done, setting 'done - clear me' or handing over: list your background tasks and stop or hand off by name every one still running.

Before saying "ready to /clear" (or `/exit`), each must hold:

- No background shell, task, Monitor or server of this session runs: stop each by its id or PID (never `pkill -f` on a shared name).
- Each subagent has finished and reported, or was handed off by name.
- Work in a worktree is committed and pushed (`/done`), or its state is in the hand-off.
- Claims released (`python3 factory/repo/orient.py unclaim <page>`), lanes on the portal show their state.
- Standing rulings from this session are rows in `wiki/rulings.toml`.

Then clear yourself with a recap: `make clear-self HANDOVER=<file> TASKS=closed` as the last tool call of the turn ([`clear-session.md`](clear-session.md)), and answer in one line: "Clearing: nothing running, recap written" or what is left and why. No owner action is needed.

## Context, state homes and clearing

The ladder (30%, 50%, 70% of the status line total), one state home per role, one hand-off at a time, clear-and-return for every role and what /instructor checks: [`ladder.md`](ladder.md).
