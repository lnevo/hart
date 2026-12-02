---
name: session-lifecycle
description: Use when the owner asks this session's name or address, says to hand off to another session (hart-xx), asks "are you done", "what are you running", "ready to clear", "how is your context", says you have background shells or open shells, or is about to /clear or /exit this session.
---

# A session's own start, hand-off and end

The owner should never have to chase a session's leftovers. This covers one session; a coordinator that hands over the merge queue also follows "Hand-over" in the coordinate skill's [`handoff-notes.md`](../coordinate/handoff-notes.md).

## Name and address

`ListAgents` prints it first: "This session is hart-xx". The name is the address: another session sends to it with `SendMessage` and that name. Answer with the name in one line. Never give a socket path or session id.

## What is running

Answer "are you done", "what are you running" or "you have shells" from the state, not from memory: background shells and tasks this session started, subagents still running, servers it started (a preview `http.server`, `serve_portal.py`), Monitors, and open PRs or `make land` tickets it holds. Name each one with what it waits for and its ETA.

## Hand-off to another session

On "hand off to hart-xx":

1. Write the hand-off to `.claude/progress/<topic>-handoff.md` in the main checkout: what is done (PRs and their state), what is left with the agent or owner part of each, worktrees and files this session owns, running jobs and their logs, and owner rulings not yet in the repo.
2. Put each owner ruling in its home first (a wiki page, skill, ADR or check, AGENTS.md "Working with the owner"); the hand-off only points to it.
3. `SendMessage` the target: one line with the topic and the hand-off file's path. Wait for its reply before you stand down.
4. Move portal lanes to the new owner with `make note` and, as coordinator, move the `Coordinator:` line (coordinate skill).

A /cleared session told "take the hand-off" or "read the hand-off" lists `.claude/progress/*-handoff.md` in the main checkout, newest first, and reads the one that names it.

## Ready to clear or exit

Before saying "ready to /clear" (or `/exit`), each must hold:

- No background shell, task, Monitor or server of this session runs: stop each by its id or PID (never `pkill -f` on a shared name).
- Each subagent has finished and reported, or was handed off by name.
- Work in a worktree is committed and pushed (`/done`), or its state is in the hand-off.
- Claims released (`python3 tools/ops/orient.py unclaim <page>`), lanes on the portal show their state.
- Owner rulings from this session are in the repo; memory keeps only what the repo has no place for.

Then answer in one line: "Ready to clear: nothing running, handed off to hart-xx" or what is left and why.

## Context

On "how is your context": when the session has run several hours or many long jobs, say so and offer a hand-off (above) before the next big step, rather than starting it.
