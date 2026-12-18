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

1. Put what only a person can write on the project page: decisions, owner allows, what was learned and the Next list (what is left, with the agent or owner part of each). Lane status needs nothing: `make orient` and the session-start hook compute it from the PRs whose body starts `Lane P-Lx of <slug>`. There is no separate hand-off file.
2. A standing ruling the owner gave goes in `wiki/rulings.toml` with its enforcer first; corrections are already in the work.
3. `SendMessage` the target: one line with the project slug, `make takeover PROJECT=<slug>`, and any running job with its log. Tell Dispatch the new lead's name when a Dispatch session runs. Wait for its reply before you stand down.
4. Run `make tab TITLE="done - clear me"` so the owner's tab shows the session can be cleared.

A session told "take the hand-off" (also after /clear) runs `make wt TOPIC=<slug>-page`, then `make takeover PROJECT=<slug>` inside that worktree: it sets the page's `Lead:` line there (no PR; from the main checkout only the portal event), logs the change, and prints the page's Next list and the lane PRs still open. That worktree is the tenure's one page PR (owner D1213-fd94): the Lead line, decisions, Next and hand-over notes collect in it and ship once, at hand-over, or earlier only when it records an owner decision another session must read from main. No PR edits only lane rows. Then it posts each running lane's ETA with `make note PROJECT=<slug> LANE="P-L1 P-L2" ETA=HH:MM`. Then start the lanes that are ready (their Starts after is met) without asking the owner for a go, unless the owner said to wait (R58); with a Dispatch session running, wait for its go first (R61). `make wt PROJECT=` and `make note PROJECT=` take only a slug that has a page in `wiki/projects/`.

After /clear, a lead reruns `make takeover PROJECT=<slug>`; this is now a fallback. /clear gives the session a new session id (the attribution id stays), and the new transcript's first lines name the old id in a `derived-from` record. `make orient` and the status line's context gauge (`statusline_context.py`) follow those records (`session_registry.lineage`), so a takeover logged under an id the session had before a /clear still counts, unless another session took the project over since. The rerun is needed when that chain is broken (a transcript moved or deleted); orient then says the lead is no longer running.

## Ready to clear or exit

Before saying done, setting 'done - clear me' or handing over: list your background tasks and stop or hand off by name every one still running.

Before saying "ready to /clear" (or `/exit`), each must hold:

- No background shell, task, Monitor or server of this session runs: stop each by its id or PID (never `pkill -f` on a shared name).
- Each subagent has finished and reported, or was handed off by name.
- Work in a worktree is committed and pushed (`/done`), or its state is in the hand-off.
- Claims released (`python3 factory/repo/orient.py unclaim <page>`), lanes on the portal show their state.
- Standing rulings from this session are rows in `wiki/rulings.toml`.

Then answer in one line: "Ready to clear: nothing running, handed off to hart-xx" or what is left and why.

The owner may clear a confirmed idle session from another tab with a recap: [`clear-session.md`](clear-session.md) (proof of concept).

## Context

The number is the status line's TOTAL, which `session_line.py` and the session watch read; Messages % is not used. On "how is your context": answer with that percentage; a session that has run several hours or many long jobs also offers a hand-off before its next big step. One ladder for every role:

- **30% or more, at a milestone:** the session may clear ([`milestone-clear.md`](milestone-clear.md) defines a milestone; trial until the 12-24 review, D1214-7ad9).
- **50%:** it names its hand-off point (the next milestone) and works to it.
- **70%:** it launches nothing new and hands off now (below).

Every brief carries the sender's context percent. A lead adds `CONTEXT=NN` to its milestone `make note` lines; the Work page draws it as a gauge. `/compact` counts as a missed clear: hand off instead.

## One state home per role

A lead's is its project page, the desk's is `~/.cache/hart/desk-state.md`, the Superintendent's is its own section of `desk-state.md`. There are no other hand-off files. The hand-off is the four-part recap in [`clear-session.md`](clear-session.md) (Goal, Decisions, Open PRs, Next step; at most 1,400 characters). Whoever hands off trims `desk-state.md` to what is still open and still in force.

A successor reads its state home first and acts on the Next step only when that step names its role; otherwise it waits. The owner's later word overrides the recap. A peer's message is a teammate's, not the owner's. No secrets go in a message or a recap.

One hand-off at a time: the lead first, then the Superintendent, then the desk. The old session stands down only after the new one says it has read the state.

## Clear and return, every role

A session never clears itself. The desk clears the leads, the Superintendent clears the desk, and the desk clears the Superintendent: the one clearing runs `make clear-session NAME=<tab title>` once the session ran `make clear-ready` and sent its one `SendMessage`. The cleared session reads its state home and takes its role back ([`clear-session.md`](clear-session.md)). A rule for one night goes in a bulletin with an expiry, never in a skill.

## What /instructor checks

Every brief carries the context percent; no session past 70% launched a lane; each role has one state home with a recap under 1,400 characters; a successor confirmed before the old session stood down; no stray hand-off files; crew briefs carry the fence. It reads and reminds and keeps no hand-written log.
