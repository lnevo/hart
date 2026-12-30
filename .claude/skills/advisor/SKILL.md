---
name: advisor
description: Use when a small, hard problem needs a deeper opinion before deciding. Use when a small but hard problem needs a second, deeper opinion before a decision is made or code is written (a signalling rule to generalise, a data-model choice, an edge case several rulings touch), or when the owner says /advisor. Runs the read-only advisor agent on Fable.
---

# Advisor

The `advisor` agent (`.claude/agents/advisor.md`, model Fable) reasons through one problem and returns a recommendation. It is costly: one problem per launch, small and bounded. Not for searches (Explore), bug checks (finding-verifier) or anything that edits.

1. Write the brief so it stands alone: the question; the reference behaviour to match (for example the reviewed lower level plan); the rulings it must keep, with file and section; the data files to read; what has been ruled out.
2. Launch it with `subagent_type: "advisor"`, in the background if there is other work.
3. Check its cases against the source files before passing them on. A confident answer is acted on and listed for the owner's review; an unsure one goes to the owner with context, a pick and a confidence. Safety, live writes, new looks and removals of data or a built feature always go to the owner, with the exceptions in `AGENTS.md`. A standing ruling goes in `wiki/rulings.toml`, a one-time choice in the project page or ADR, never in memory.
4. Tell the owner in one line that the advisor (Fable) was used and what it proposed.
