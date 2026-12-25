# PR gates: the owner's decisions

The owner's decisions on the gates in [`merging.md`](merging.md), "No failed PRs".

- A docs-only PR skips the full remote run before it opens. It is docs-only when every changed file is Markdown under `wiki/` or `docs/`, Markdown under `.claude/skills/` or `.claude/agents/`, or `AGENTS.md`, and no code, tables, `www/` or `checks.toml` changes. A folder's `AGENTS.md` and `CLAUDE.md` are full. It still passes `make static` locally and the quick docs checks (`./factory/check.sh` runs only those on a docs-only diff, never the full run) and the required CI before merging.
- A data edit that changes no behaviour skips it too, and `make pr-kind` decides it: it prints `light` when every changed file is docs or data that only static checks read (the rule: `docs/pipeline-map/checks-and-remote.md`, "Light changes"). It passes `./factory/check.sh`, which then runs the light checks and ends `LIGHT CHECKS PASSED`, then the required CI. Say in the PR body that `make pr-kind` printed `light`. A change to anything a script, check, table or host acts on prints `full`.
- Anything else opens as a draft with GitHub's check as the gate; when it feeds a check that reads private files, the plan checks run on dev first, and the full `make remote` is run on its own (`REMOTE=1` on make ready is gone; step 5 of "No failed PRs").
- Group related work into fewer PRs: one branch per lane, small related lanes batched into one PR, not a PR per step. Each merge costs a CI cycle and a push run on main to watch.
