# Passkey login for the site's admin pages

Status: active
Lead: Static site framework or CMS, since 2026-12-11 12:03
Goal: Puts the site's admin pages behind the self-hosted passkey login of [ADR-045](../decisions/ADR-045-passkey-login.md), in place of basic auth and the device login. All three pages are on it; the repo clean-up and Crew Call's header mode are left.

Done on the server on 2026-12-11: Pocket ID at `https://auth.hartrailroad.com`, branded from the site, with oauth2-proxy behind nginx and PKCE required; `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PK-1 | ADR-045, this page, the status portal's Sign out link and its "Signed out: reload" notice | claude | | #2234 | Merged 2026-12-11 |
| PK-2 | The `--portal` deploy guard accepts the passkey login, so the status portal copies again | claude | | #2232 | Merged 2026-12-11 |
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing; server side live, repo PR blocked (see Handoff) | claude | | | Blocked |
| PK-6 | Sign out on `/remote/admin/` (`www/remote/admin/`), the same `/oauth2/sign_out?rd=` pattern as PK-5, returning to `/remote/admin/`; the `/sessions/admin/` link needs Crew Call's configurable sign-out URL, so it goes with PK-4. With it, the code review of #2232, #2234, #2243 and the PK-3 branch (4 findings verified; the portal guard now pins `auth.hartrailroad.com`) | claude | | | In review |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call`; with it, the passkey Sign out on `/sessions/admin/` (from PK-6) | claude | | | Not started |
| PK-5 | The portal's Sign out returns to `/status/` (a new sign-in, passkey every time) instead of ending on Pocket ID's own sign-out page | claude | | #2243 | Merged 2026-12-11; owner checked it on the live site |

## Handoff (2026-12-11)

Moves to the process-followups session.

- **PK-3 (repo side), blocked:** the server side is live (device login off; `/device-login/` answers 302 to `/status/`). The repo change is committed on branch `agent/claude/pk3-device-login` (worktree `pk3-device-login`, not pushed): it deletes `www/device-login/` and `factory/audit/tests/test_device_login.py`, drops the deploy guard's device-login branch and its three tests, removes the page's pipeline-map node and inventory row, and updates ADR-045, the portal notes and this page. `make ready` stops on the test-count ratchet (19 tests fewer): `tests_held.deleted_with_code` excuses a deleted test only with the Python it imports, and these tests exercised a PHP page. The coverage record (`factory/ci/trim_coverage.py`, Mac-only, heavy) failed under load (10 of 14 suites) and is keyed to the base, which moved. Preferred way on (the desk, 13:30): once F1 #2244 has merged (it moves `make ready`'s checks to Windows when the Mac is busy), merge `origin/main` into the branch and run the coverage record and `make ready` on Windows (`make remote`), not under Mac load. R2 #2251 renames `factory/pipeline/map/website.toml` to `site.toml` (and other map files and domain ids); when PK-3 syncs with main, move its removal of the `www/device-login/device.php` node into `site.toml`. Other ways on: rerun the record on a quiet Mac at the branch's current base; or replace the three guard tests with passkey refusals (a `/device-login/` redirect, a plain-http `/authorize`, no `client_id`) and run the record for the PHP suite only; or a process lane that lets a test file go with the non-Python file it names.
- **Checked:** the owner signed in with the passkey on `/status/`, `/remote/admin/` and `/sessions/admin/` from the phone after the device login was retired (2026-12-11), so the server needs no way back.
- **After PK-3 merges:** the retired device-login files on the web server (moved aside, listed in the owner's private server notes) are to be deleted; the desk has the owner's answer. Look at the folder first and record what was removed.
- **Next: PK-6**, the owner's request (13:32): Sign out on `/remote/admin/` and `/sessions/admin/` like PK-5's on `/status/` (the client already asks for the passkey on every sign-in). On `/sessions/admin/` the link lives in Crew Call's own page; if it can't be added without PK-4's work there, it goes with PK-4.
- **Then PK-4**, Crew Call's trusted-header admin mode on `lnevo/crew-call`: a `header` mode beside the default `password` mode in `lib/api.php` (`is_admin()` and `whoami`), accepted only from the proxy (trusted address or a shared header nginx sets), a group check, CSRF kept on writes, a configurable sign-out URL; then HART's overlay turns it on and nginx passes the user header on `/sessions/api.php`.
- **Server facts** (the Pocket ID and oauth2-proxy services, the client's PKCE and re-authentication settings, backups, the recovery link) are in the owner's private server notes, not here.
