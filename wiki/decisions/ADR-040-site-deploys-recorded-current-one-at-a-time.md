# ADR-040 — Website deploys are recorded, current and one at a time

- **Status:** Accepted, amended 2026-11-30 (the status portal) and 2027-01-02 (work pages on admin)
- **Date:** 2026-11-25
- **Deciders:** lnevo
- **Related:** [ADR-036](ADR-036-generated-views-not-committed.md) (generated views are built, not committed)

## Context

`www/scripts/deploy_hartrailroad.sh` builds the site from the local working tree, on any branch, and copies it to the web server with `rsync --delete`, which replaces the whole site. On 2026-11-25 several agent sessions were merging into `main` at once, and a review of the deploy found:

- The only record of a deploy is `.deploy-manifest.json` in the main checkout, which held counts (files, archive items, logos, gallery and fleet items) and nothing about what was shipped. The last deploy that day could not be traced to a commit, branch or session. `make deploy-status` covers only the layout hosts.
- Nothing stopped a deploy from a worktree that lacked commits already on `origin/main`. Such a deploy takes another session's merged pages off the site, and nobody would see it.
- Nothing stopped two deploys at once.
- The 10% drop check counted archive items, logos, gallery and fleet items and all files. A lost page or share card was seen only if the total file count fell 10%.
- The script's header still named the old server.

## Decision

1. **Every deploy is recorded.** After the copy, the deploy adds a `deploy` object to `.deploy-manifest.json`: `commit`, `branch`, `dirty`, `worktree`, `started` and `finished` (UTC). `make orient` shows a `website:` line under its last deploys, with the number of `origin/main` commits under `www/` that the site lacks and a note when the deployed commit is not on `origin/main`. `deploy_hartrailroad.sh --status` prints the record. When the record cannot be written after the copy, the deploy says the site is live and the record is not.
2. **A deploy is never behind `origin/main`.** The deploy fetches `origin/main` and stops when `HEAD` does not contain it, naming how many missing commits touch `www/`. It also stops when the fetch fails. `--allow-behind` overrides both, for an owner's rollback or when GitHub is down. A deploy from a branch other than `main`, or with uncommitted changes, warns and goes ahead, since work-in-progress deploys stay allowed. The usual deploy, from the main checkout after pulling `main`, passes.
3. **One deploy at a time.** A lock directory, `hart-site-deploy.lock` in the shared git directory, covers every worktree. It is built under a private name with the owner's PID and checkout, then renamed into place, so it never exists without its PID. A second deploy stops while that PID is alive. When the PID is gone, the lock is renamed aside, checked to be the same stale lock, and taken. The lock is released on exit.
4. **The drop check counts pages and share cards.** The manifest adds `html_pages` and `share_cards` (`assets/share/*.jpg`). The deploy record is not a count, so the drop check skips it. A manifest written before this ADR lacks the new counts, so its first comparison checks only the old ones.
5. The script header names no server; server details live in the owner's private notes (gitignored).

Tests: `www/scripts/tests/test_deploy_script.py` runs the script in a throwaway repo with a stub build (behind, override, lock held, stale lock, `--status`). `test_deploy_guards.py` covers the counts.

### Under ADR-036, assigned to its session

- `www/data/wiring-inventory.json` (`build_wiring_json.py`) is built by the site build and the local preview, not committed.
- `www/exam/answers.html` and `www/play/answers.html` stay committed static files until the cards change, with no build step and no check job (owner, 2026-11-25, in the ADR-036 session; that session's follow-up adds it to ADR-036). Rerun `build_exam_answers.js` or `build_play_answers.js` by hand after changing `run.js` or `runs.js`. Since the move to Astro (2027-01-02) the committed files are their data, `www/astro/src/data/*-answers.json`, and the site build lays the pages out.

### Later, after that follow-up merges

- Done: the site build is now `prepare_site.py`; the old name predated the move off GitHub Pages.
- `prepare_site.py` (1,484 lines) is the next script for the "leave it safer" rule in `AGENTS.md`: split it the next time a change touches it.

Kept as they are: `www/assets/share/` (the cards need a renderer, and `share_cards.py` checks them on every build) and `www/data/speedmatch/` (exported run data, not a rebuildable view).

## Consequences

- A deploy from a stale worktree stops before the build. The fix is to merge `origin/main`, not to pass `--allow-behind`.
- Every deploy needs network access to GitHub as well as to the web server.
- `make orient` tells sessions what the site is running, so a session can see a deploy is owed after a merge under `www/`.

## Amendment 2026-11-30: the status portal

Folded in here rather than a new ADR (the process budget's one in, one out); it adds a second kind of deploy to the same server.

### Context

Wave dashboards, the report-card master page and the network pages were claude.ai artifacts. Every row, event and sample on a wave dashboard was typed by the coordinator through `tools/agent/dash_rows.py`, applied by a steward with version pins, and synced against GitHub every 10 minutes; the master page was rebuilt from dumps. The network pages were built by the separate network project on the Mac every 5 minutes, but a Claude session had to republish them, and that project carried the portal and website code as well as the network work. The owner (2026-11-30): "a lot of overhead for the coordinator"; the pages should build themselves from standard logs, and the network project should not have to deal with portal or website work.

### Decision

1. **One portal at `https://www.hartrailroad.com/status/`**, behind HTTP basic auth and `noindex` (it shows LAN addresses and device names): `/status/` home, `/status/net/` network, `/status/work/` waves, lanes, PRs, merges, deploys, host load and report cards.
2. **HART owns every page and the one deploy.** The page source lives in this repo and holds code only: no addresses, no network names, no data. `www/scripts/deploy_hartrailroad.sh --status` builds the portal from `origin/main` and rsyncs only `status/`, with the site deploy's key and lock. A site deploy never deletes `status/`.
3. **The network project only writes data**: one `netdata.json` with a `schema` number. Its field names are the contract with `/status/net/`; a schema the page does not know shows a message, not a blank page. The network project reads nothing from HART and builds no pages.
4. **The work page is built from logs, not typed.** Tools append one JSON line per event (merge, deploy, remote run, worktree, claim, hook block, sample) to the day's file under `~/.cache/hart/events/`, through one helper that stamps the time. Lanes come from branch names (`agent/claude/w<wave>-L<n>-<topic>`), with a `Lane:` line in the PR body as the override. A coordinator types only a blocker, with `make blocked`.
5. **Updates every minute** from a cron line on the Mac, with no Claude session. The network data still changes every 5 minutes. A page whose data is over 5 minutes old says so.
6. The claude.ai dashboards, master page and network pages are retired: left as they are, no longer republished.

### Consequences

- The coordinator's dashboard work is naming lanes in branches and the odd `make blocked`; no steward, ledger or version pins.
- When the Mac is asleep the portal goes stale and says so.
- `dash_rows.py`, the dashboard steward and the claude.ai master-page refresh are removed once `/status/work/` is live.
- Portal cron = data only, pages with deploys (2026-12-18): the minute run copies `status/data/*.json` and nothing else; the pages from `factory/status/site/` go up only with `deploy_hartrailroad.sh --portal-pages`, run by hand after they change on `origin/main`. The host-load samples have their own `data/samples.json`, written once; a project page picks its span from it. The site deploy still never deletes `status/`.

## Amendment 2026-12-26: the status pages go live by themselves

This replaces "Portal cron = data only, pages with deploys (2026-12-18)" above. Commit 2f3948b36 of 2026-12-18 changed the code.

- **Who and when:** the minute cron run of `deploy_hartrailroad.sh --portal` on the Mac sends the pages too, when they differ from its last upload. It builds them from `origin/main`, so a page change normally goes live within about 3 minutes of the merge while the Mac is awake. The landing itself starts no portal upload.
- **Order:** the pages go up before the data, so a page that reads a new data field is live before the data that has it. The login check comes before both.
- **When it fails:** it is tried again at the next eligible run if the page is still changed. If the page stays old, read the cron log and fix the cause it names (the login check, the host key file or the copy).
- **By hand:** `--portal-pages` sends the pages alone, with the same checks. Nothing starts it. It is for when cron is stopped, or the live pages are wrong though the log shows no error. Agents leave it to the owner, at all times, because its build reads the Pi over ssh (and sometimes the Windows box); an agent that finds either case reads the cron log and tells the owner.

## Amendment 2027-01-02: the work pages are the admin's; `/status/` is the house's

This replaces `/status/work/` in point 1 of the 2026-11-30 amendment.

- **Work:** projects, lanes, pull requests, deploys, host load, news and report cards are on `/admin/super/`, one project at `/admin/super/project.html?id=`. The old `/status/work/` addresses redirect there.
- **House:** `/status/` is the network's front page and `/status/net/`, with a menu of its own. Pages for the house (home automation, lighting) go beside them.
- **On its own:** `/status/` loads nothing from outside its folder but web fonts and holds no work data, so a second site can serve the same folder. The build copies into it the files it shares with the site.
- **Data:** `status/data/` holds `netdata.json` only; the work files go to `admin/data/`.
