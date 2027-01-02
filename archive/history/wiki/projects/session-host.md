# Session host: coordinating the people at an operating session

Status: done (2026-12-06): release 1 live at `/sessions/`; later releases wait on the owner's use of it.
Goal: Builds Crew Call, an app that coordinates the people at an operating session: sessions, answers by link, roster, contacts in groups and a sign-up page. Release 1 is live on the site; what comes next is decided from the owner's use of it.

The owner's ask (2026-12-04): the [remote dispatcher invite portal](../../../../wiki/projects/remote-dispatch.md) is one piece of a wider need. HART wants a site that coordinates the **people** at an operating session, as STS does the trains: make a session with a date and time, send the save-the-date and follow-up mail, keep contacts, and offer a sign-up page. It is built as a white-box app that HART runs, so other layouts can use it. The plan below is the agent's draft after a review by the advisor (Fable, 2026-12-04), which made it smaller and changed its order.

## What exists

- `/remote/`: the invite portal, live. Static pages, PHP for `/remote/api/` only, SQLite outside the docroot, admin behind the `/status/` login and a signing key in the owner's browser. Jobs are in `www/remote/jobs.json` (only `remote-dispatcher`).
- The invitation text: [`www/docs/Session_Invitation_Emails.md`](../../../../www/docs/Session_Invitation_Emails.md) and `www/data/invites.json`. Each has a session number, a date, three times (doors, briefings, trains), the island story, the jobs to cover and "let me know so I can ensure our coverage". The owner sends it from the owner's own mailbox and adds the address and phone by hand.
- Crew sheets (`www/crew/`), the New Operator Primer (`www/briefing/`), the Operations hub (`www/operators/`).
- `docs/ap/operations.log` (gitignored): the session log for the NMRA AP; only totals are published.
- `www/sessions/` is a "Moved" stub today, so the path is free.

## Crew Call, release 1 (2026-12-04)

The app is named **Crew Call** (named by the owner on 2026-12-04). Its repo is [`lnevo/crew-call`](https://github.com/lnevo/crew-call) (public since 2026-12-06), a submodule at `external/crew-call` as STS is; it is a module of static pages and one PHP file, not a Docker app. Docker only stands in for PHP on the Mac, which has none (owner: keep it for now). HART's overlay is [`ops/crew-call/`](../../../../ops/crew-call/README.md); the site build lays it over the app into `/sessions/`, and its README says how to run it on the Mac.

Built: sessions (number, date, the three times and an end, seats, minimum crew, jobs, story, state), one answer link per session with a calendar file, the roster (counts against the minimum crew, required jobs still open, job assignment, CSV, the invitation text filled in), contacts in groups with a BCC address list, the sign-up page with its open or closed setting (ruling 2), and a "make VPN invite" link to `/admin/vpn/` for a remote guest on a job that allows remote. Checked: 41 API tests, PHPStan level 5, and the whole flow in Chrome on the Mac with HART's header, nav and CSS.

On 2026-12-06 the owner approved the look, said go for the repo, the build stage and the server (PHP for `/sessions/api.php`, a private data folder, a daily backup), and ruled decisions 3 and 4. The code review found 10 items; the verified ones are fixed with the first-names rule in [lnevo/crew-call#1](https://github.com/lnevo/crew-call/pull/1), merged on the owner's go (`b4ce22a`), which the submodule follows.

## Closed (2026-12-06)

Release 1 is live at [`/sessions/`](https://www.hartrailroad.com/sessions/) with the app at `b4ce22a`: the review fixes and the first-names rule ([crew-call#1](https://github.com/lnevo/crew-call/pull/1)), PHPStan level 5 and the tests in the app's CI ([crew-call#2](https://github.com/lnevo/crew-call/pull/2)). The owner set the admin password and approved the pages; the password is kept on the Mac, as the private server notes say. A Crew Call card is in the site's take-home tools. The server keeps a daily backup (7 dailies, 4 weeklies). The owner closed the project to learn from using the app what it needs next; the releases below are candidates, not a plan, and the rulings go into an ADR if a second release starts.

## Lanes

| Lane | What | Who |
|------|------|-----|
| SH-L1 | Code review of the app: verified findings fixed (admin writes POST with CSRF, 409 on duplicates, atomic group change, session path) and the first-names rule, on `lnevo/crew-call` | agent |
| SH-L2 | The GitHub repo `lnevo/crew-call`, public (ruling 1) | hart session |
| SH-L3 | `external/crew-call` submodule and the site build stage (`www/scripts/portal_sessions.py`) that lays `ops/crew-call/` over the app's public folder into `sessions/`, code in `sessions/_app/` | hart session |
| SH-L4 | Server: PHP for `/sessions/api.php` only, `_app/` refused, a private data folder, the admin password, and a daily backup keeping 7 dailies and 4 weeklies on the server | hart session |
| SH-L5 | A Crew Call card in the site's take-home tools, linking the GitHub repo | site-builder |

## Shape

| Choice | Plan | Why |
|---|---|---|
| Where | Its own public repo, `crew-call`, a submodule under `external/` as STS is (ruling 1). HART keeps an overlay in `www/sessions/`: the config (layout name, jobs, groups, text) and a theme that takes `/css/ops.css` and the site nav, so the pages look like the rest of the site | The site build publishes tracked `www/` files only and fails on `external` in its output, so it needs a stage that copies the app's public files from the submodule into `sessions/` and lays the overlay on top. The app holds no layout text; a check in its repo keeps it so. |
| Stack | Static pages, one PHP front controller, SQLite outside the docroot, as `/remote` | It is what the server runs and what cheap shared hosting offers other layouts. |
| Admin | The app ships its own password login (hash in the private config, HttpOnly SameSite cookie, CSRF token); HART keeps the `/status/` login in front | The browser signing key ties admin to one device and is lost when the browser is cleared; it suits VPN keys, not a guest list read on a phone. |
| `/remote` | Stays separate; the session app links to it | An invite must be signed in the owner's browser and expires 1 to 48 hours after it is made, so the app cannot call it on assignment. It gives a prefilled link to `/admin/vpn/` for the last two days before the session. |
| Jobs | One jobs file feeds both apps, with `needs_vpn`, the crew sheet link and whether the job must be filled | Today the jobs are in the invitation text, the crew pages and `jobs.json`. |
| Mail | None from the server in release 1; later a transactional provider over HTTPS, from a DKIM-signed subdomain, Reply-To the owner | Mail from the owner's own mailbox to people who know the owner reaches them best. iCloud or Gmail cannot send as the site's domain; Lightsail limits port 25. |

## Releases

**Release 1, for session #5** (about 3 days of agent work with the new repo and the build stage, once the owner says go):
- Admin: make a session (number, date, the three times, capacity, minimum crew, jobs offered, story text).
- One link per session that cannot be guessed. A guest gives name and email, answers yes, maybe or no, picks up to two jobs, in person or remote, adds a note, and gets an `.ics` file.
- Contacts with groups (ruling 2): the owner makes groups (for example regulars, remote, Public) and invites a session by group; anyone who signs up joins the Public group.
- Admin roster: a job column, counts against the minimum crew and the jobs that must be filled, CSV export, and a "copy invitation text" button filled from the template.
- The server sends no mail and never stores the home address; the owner mails it to confirmed crew.

**Then, in order:**
1. Mail from the server: provider, a personal link per contact, save-the-date, a reminder two days before, unsubscribe (link and `List-Unsubscribe` header). SPF, DKIM and DMARC first; the owner gets a test copy before each send.
2. Assignments: crew sheet links in the mail, who may hold which job, who ran what last time (so jobs rotate), the `/remote` prefill for a remote job.
3. After the session: attendance, hours per person (for a guest's own AP record), totals into the operations log, a thank-you mail, a short feedback form whose items feed the punch list.
4. The public sign-up page, open or closed by a setting (ruling 2); a new contact lands in the Public group.
5. Repo split, install guide, sample config.

## Things to cover that were not in the ask

- Minimum crew to run, and a go or no-go date; the host cancelling, and late cancels on the day (the host's phone goes in the confirmed mail).
- Plus-ones and minors, food allergies, pets in the house, stairs and parking, photo consent, house rules.
- The time zone for a remote dispatcher.
- A first-session flag, so a newcomer is paired with someone who has run the job.
- Later, when wanted: waitlist, a subscribable calendar, sharing a session with other layouts for regional ops weekends.

## Privacy and safety

- Names, mail addresses and phone numbers live only in SQLite and the private config, outside the docroot and git. A check fails on a tracked `.sqlite` file or CSV export. Backups to the Mac's `private/` need a route, since the deploy alias is rsync-only.
- Session and guest pages: `noindex`, `no-store`, `Referrer-Policy: no-referrer`, kept out of the sitemap. Guests see no other names until the owner rules (decision 3).
- No free-text notes about people in the data model. A delete-contact button.
- PHP: one front controller, a 16 KB body cap as `api.php` has, no uploads, no HTML built from user input, mail headers never built from user fields, a rate limit per IP.
- Each new server change (a second PHP folder, mail, cron) is the owner's OK, as `/remote/api/` was.

## Owner decisions

### Rulings

| # | Ruling |
|---|--------|
| 1 | The app is its own repo, packaged as an external like STS, with a HART overlay; it takes its CSS from the HART site so it fits in (owner, 2026-12-04). |
| 2 | Sign-up is open or closed by a setting. The contact manager groups people; anyone who signs up joins a default Public group (owner, 2026-12-04). |
| 3 | Confirmed crew see the first names of the other confirmed crew, on their own page after confirming; no other names anywhere (decided by the owner on 2026-12-06). |
| 4 | Mail for session #5 goes from the owner's own mailbox with the session link; no mail provider yet (decided by the owner on 2026-12-06). |

Rulings go into an ADR when the app is built.
