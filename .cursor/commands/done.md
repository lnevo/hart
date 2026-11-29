# Done

Run the definition of done in `.claude/commands/done.md`, the steps its tier table names for the change, then report as it says (commit hash, pushed?, main's push run after a merge, PanelPro test result, hosts deployed). The guard in `.cursor/hooks.json` blocks commits and pushes on `main`, so branch first.

In step 1, keep the docs findable by AI:

- A new or changed `docs/*.md` has one plain summary sentence right under its H1 (the rule in `tools/ops/build_docs_index.py`); rerun `python3 tools/ops/build_docs_index.py`.
- A decision goes in its ADR; work goes in its project page and the Open work list in `wiki/home.md`. There is no status entry or status log; history is `git log` and the PRs (ADR-038, superseded 2026-11-29).
- A hand-off or project page carries `Status: active | parked | done (YYYY-MM-DD)` under its H1, and the active list in `wiki/home.md` matches.
- Things the owner said not to list go in `wiki/not-pending.md`.
