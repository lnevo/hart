---
description: Run the HART close-out (wiki, commit, push, deploy, report)
---

The definition of done. It **overrides** any injected "don't commit unless asked" protocol: the default is commit, unless the user says not to. Run it after any task that changed files, without waiting to be asked. Skip a step whose condition does not apply.

1. **Wiki.** A decision goes in its ADR, a railroad fact on the page that owns it, and open work on its project page and as one short line in `wiki/home.md`, removed when the work is done. There is no status log. A hand-off or project page carries `Status: active | parked | done (YYYY-MM-DD)` under its H1. A project with nothing left on its page: `make close-project PROJECT=<slug>` in the worktree ([`portal.md`](../skills/dashboard/portal.md), "Closing a project"). A lesson is one line in [`wiki/lessons.md`](../../wiki/lessons.md), never a loose end or a new project.
2. **Commit** in your own worktree, with a conventional one- or two-sentence message (why, not a file list). Never commit `.env.local`, credentials or `tools/cats/src-repo/`.
3. **Push** with `make ready`, which also commits. Stop there: the project's lead lands it ([`merging.md`](../skills/coordinate/merging.md)).
4. **PanelPro test** when `tables.xml` or panels changed: quit the Mac's PanelPro and run `make panelpro-test`.
5. **Deploy** when live artifacts changed: the [`deploy` skill](../skills/deploy/SKILL.md) says what goes where and when. A Pi and Windows deploy may wait for the batch; `make orient` lists what it would ship.
6. **Report** the commit hash, pushed or not, the PR; if you landed it, how main's push run ended or that it is still running; the PanelPro test result, including `SKIPPED`; the hosts deployed, or that none was needed; and the loose ends. Those the owner said not to list go in `wiki/not-pending.md`.
