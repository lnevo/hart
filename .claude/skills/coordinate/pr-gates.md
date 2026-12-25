# PR gates: the owner's decisions

The owner's decisions on the gates in [`merging.md`](merging.md), "No failed PRs".

- A docs-only PR skips the full remote run before it opens. It is docs-only when every changed file is Markdown under `wiki/` or `docs/`, Markdown under `.claude/skills/` or `.claude/agents/`, or `AGENTS.md`, and no code, tables, `www/` or `checks.toml` changes. A folder's `AGENTS.md` and `CLAUDE.md` are full. It still passes `make static` locally and the quick docs checks (`./factory/check.sh` runs only those on a docs-only diff, never the full run) and the required CI before merging.
- A data edit takes the full path: `make pr-kind` prints `full` for any change that is not all Markdown docs, and the PR opens as a draft as below (plan E, D1225-cd98; the rule: `docs/pipeline-map/checks-and-remote.md`, "Every other change is full").
- Anything else opens as a draft with GitHub's check as the gate; when it feeds a check that reads private files, the plan checks run on dev first, and the full `make remote` is run on its own (`REMOTE=1` on make ready is gone; step 5 of "No failed PRs").
- Group related work into fewer PRs: one branch per lane, small related lanes batched into one PR, not a PR per step. Each merge costs a CI cycle and a push run on main to watch.
