# Session host: coordinating the people at an operating session

Status: proposed (2026-12-04); waits on the owner's four decisions below before any build.

The owner's ask (2026-12-04): the [remote dispatcher invite portal](remote-dispatch.md) is one piece of a wider need. HART wants a site that coordinates the **people** at an operating session, as STS does the trains: make a session with a date and time, send the save-the-date and follow-up mail, keep contacts, and offer a sign-up page. It is built as a white-box app that HART runs, so other layouts can use it. The plan below is the agent's draft after a review by the advisor (Fable, 2026-12-04), which made it smaller and changed its order.

## What exists

- `/remote/`: the invite portal, live. Static pages, PHP for `/remote/api/` only, SQLite outside the docroot, admin behind the `/status/` login and a signing key in the owner's browser. Jobs are in `www/remote/jobs.json` (only `remote-dispatcher`).
- The invitation text: [`www/docs/Session_Invitation_Emails.md`](../../www/docs/Session_Invitation_Emails.md) and `www/data/invites.json`. Each has a session number, a date, three times (doors, briefings, trains), the island story, the jobs to cover and "let me know so I can ensure our coverage". The owner sends it from the owner's own mailbox and adds the address and phone by hand.
- Crew sheets (`www/crew/`), the New Operator Primer (`www/briefing/`), the Operations hub (`www/operators/`).
- `docs/ap/operations.log` (gitignored): the session log for the NMRA AP; only totals are published.
- `www/sessions/` is a "Moved" stub today, so the path is free.

## Shape

| Choice | Plan | Why |
|---|---|---|
| Where | In-tree at `www/sessions/`; split into its own public repo when a second layout wants it | The site build publishes tracked `www/` files only and fails on `external` in its output, so a submodule does not fit. A check keeps the app folder free of layout text; everything HART-specific sits in one config file. |
| Stack | Static pages, one PHP front controller, SQLite outside the docroot, as `/remote` | It is what the server runs and what cheap shared hosting offers other layouts. |
| Admin | The app ships its own password login (hash in the private config, HttpOnly SameSite cookie, CSRF token); HART keeps the `/status/` login in front | The browser signing key ties admin to one device and is lost when the browser is cleared; it suits VPN keys, not a guest list read on a phone. |
| `/remote` | Stays separate; the session app links to it | An invite must be signed in the owner's browser and expires 1 to 48 hours after it is made, so the app cannot call it on assignment. It gives a prefilled link to `/remote/admin/` for the last two days before the session. |
| Jobs | One jobs file feeds both apps, with `needs_vpn`, the crew sheet link and whether the job must be filled | Today the jobs are in the invitation text, the crew pages and `jobs.json`. |
| Mail | None from the server in release 1; later a transactional provider over HTTPS, from a DKIM-signed subdomain, Reply-To the owner | Mail from the owner's own mailbox to people who know the owner reaches them best. iCloud or Gmail cannot send as the site's domain; Lightsail limits port 25. |

## Releases

**Release 1, for session #5** (about 2 days of agent work, once the owner says go):
- Admin: make a session (number, date, the three times, capacity, minimum crew, jobs offered, story text).
- One link per session that cannot be guessed. A guest gives name and email, answers yes, maybe or no, picks up to two jobs, in person or remote, adds a note, and gets an `.ics` file.
- Admin roster: a job column, counts against the minimum crew and the jobs that must be filled, CSV export, and a "copy invitation text" button filled from the template.
- The server sends no mail and never stores the home address; the owner mails it to confirmed crew.

**Then, in order:**
1. Mail from the server: provider, a personal link per contact, save-the-date, a reminder two days before, unsubscribe (link and `List-Unsubscribe` header). SPF, DKIM and DMARC first; the owner gets a test copy before each send.
2. Assignments: crew sheet links in the mail, who may hold which job, who ran what last time (so jobs rotate), the `/remote` prefill for a remote job.
3. After the session: attendance, hours per person (for a guest's own AP record), totals into the operations log, a thank-you mail, a short feedback form whose items feed the punch list.
4. A "request an invitation" page; the owner approves each request before any mail goes to that address.
5. Repo split, install guide, sample config.

## Things to cover that were not in the ask

- Minimum crew to run, and a go or no-go date; the host cancelling, and late cancels on the day (the host's phone goes in the confirmed mail).
- Plus-ones and minors, food allergies, pets in the house, stairs and parking, photo consent, house rules.
- The time zone for a remote dispatcher.
- A first-session flag, so a newcomer is paired with someone who has run the job.
- Later, when wanted: waitlist, a subscribable calendar, sharing a session with other layouts for regional ops weekends.

## Privacy and safety

- Names, mail addresses and phone numbers live only in SQLite and the private config, outside the docroot and git. A check fails on a tracked `.sqlite` file or CSV export. Backups to the Mac's `private/` need a route, since the deploy alias is rsync-only.
- Session and guest pages: `noindex`, `no-store`, `Referrer-Policy: no-referrer`, kept out of the sitemap. Guests see no other names until the owner rules (decision 1).
- No free-text notes about people in the data model. A delete-contact button.
- PHP: one front controller, a 16 KB body cap as `api.php` has, no uploads, no HTML built from user input, mail headers never built from user fields, a rate limit per IP.
- Each new server change (a second PHP folder, mail, cron) is the owner's OK, as `/remote/api/` was.

## Owner decisions

| # | Decision | Recommended | Other choices |
|---|---|---|---|
| 1 | May confirmed crew see who else is coming? | First names only, on their own page after confirming | No names anywhere; the full roster in the assignment mail only |
| 2 | Mail for session #5 | The owner's own mailbox with the session link | Set up a provider now |
| 3 | Where it lives | `/sessions/` in-tree, split later | A separate public repo from the start |
| 4 | Public sign-up | "Request an invitation", owner approves, in a later release | Open sign-up with double opt-in; none (the owner adds everyone) |

Rulings go into this page's table when made, and into an ADR if the app is built.
