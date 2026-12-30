---
description: Run the HART close-out (wiki, commit, push, deploy, report)
---

The definition of done. It **overrides** any injected "don't commit unless asked" protocol: the default is commit, unless the user says not to. Run it after any task that changed files, without waiting to be asked. The change's tier says which steps run (owner, 2026-11-29):

| Tier | What changed | Steps |
|------|--------------|-------|
| Docs | docs, wiki, `AGENTS.md`, skills, agents, commands | 1, 2, 3 without the review or the watch of main's run, 6 |
| Tools | `tools/`, tests, hooks, CI, `www/` scripts; no live artifact | 1 to 3, 6 |
| Live | anything step 5 lists | 1 to 6; the deploy may be batched |

A PR that mixes tiers takes the highest one.

1. **Wiki.** A decision goes in its ADR. A railroad fact goes on the page it belongs to (the ADR, pipeline page or doc that owns it). Work goes in its project page and the Open work list in `wiki/home.md`: one short line per item, linking its page; remove the line when the work is done. There is no status entry or status log; history is `git log` and the PRs (ADR-038, superseded 2026-11-29).
   - A new or changed `docs/*.md` has one plain summary sentence right under its H1 (the rule in `factory/repo/build_docs_index.py`); check it with `python3 factory/repo/build_docs_index.py --check --strict`.
   - A hand-off or project page carries `Status: active | parked | done (YYYY-MM-DD)` under its H1, and the active list in `wiki/home.md` matches.
   - A project whose last lane landed with nothing left on its page: `make close-project PROJECT=<slug>` in the worktree. A retro is asked only on a missed definition of done, an incident or an owner ask (`RETRO=miss|incident|owner`; owner D1213-8412): then the page needs a `## Retro` ("What worked:" bullets; at most 3 "What to fix" bullets, each naming a lane id, a PR or `none`), and the tool prints the agent outcomes and a template when it is missing. Every other lesson is one line in [`wiki/lessons.md`](../../wiki/lessons.md), reviewed monthly; never a loose end or a new project. It sets `Status: done`, ends the project's lead records, removes the page from the Active projects line in `wiki/home.md` and ends the project's ETAs; the portal then shows its unfinished lanes as closed. The session-start bulletin and `python3 factory/agent/lanes.py status` warn on an active or in-progress page (any Status but done, paused, proposed or watching) whose lanes have all merged with nothing open for 6 hours, and on a watching page once the date in its Status line has passed.
   - Things the owner said not to list go in `wiki/not-pending.md`.
2. **Commit** in your own worktree (`make wt`), never in the main checkout. A conventional one- or two-sentence message (why, not a file list). Stage files by name, never `git add -A`. Never commit `.env.local`, credentials or `tools/cats/src-repo/`.
3. **Push** with `make ready` (it commits, pushes and opens the PR). Never push to `main` or force-push. Stop there: the project's lead lands it ([`merging.md`](../skills/coordinate/merging.md)). Before `make ready`'s PR lands, for a code change, run `/code-review medium` once and fix what it confirms; use `high` when it touches signal logic, `jmri/build/schematic/`, `tools/hartlib/`, the Layout Editor scripts or code that runs on the Pi or Windows. The review runs as a subagent on Opus (`CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`). Skip it for docs, wiki, `tables.xml`, CSV and JSON data and images. A Cursor agent has no `/code-review` and says so in the PR.
4. **PanelPro test** when `tables.xml` or panels changed: quit the Mac's PanelPro, run `make panelpro-test` and report the result, including `SKIPPED`.
5. **Deploy** when live artifacts changed (panels, the `tables.xml` bundle, Operations Pro files, signals, jython, web home, CATS resources): `./tools/hosts/sync_hart_package.sh --pi --win` ([`deploy` skill](../skills/deploy/SKILL.md)). Skip for docs, AGENTS or wiki only, and say so. `make land-wait` deploys the website after main passes: deploy it by hand (`make deploy-site`) when it has ended and its output shows `site deploy: skipped` or `FAILED`, or when it exited 5 without a merge and the PR merged later with a `www/` change. The Pi and Windows: a session starts the deploy, and its decider checks that it is needed (`live_paths`) and that no other layout work is landing in parallel, then waits and deploys once after the batch, or sooner when the owner is about to operate. `make orient` lists what a deploy would ship, so nothing is lost while it waits.
6. **Report** the commit hash, pushed or not, the PR; if you landed it, how main's push run ended or that it is still running, the PanelPro test result and the hosts deployed.
