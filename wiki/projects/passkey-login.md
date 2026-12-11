# Passkey login for the site's admin pages

Status: active
Lead: Telling the dispatcher, since 2026-12-11 13:57
Goal: Puts the site's admin pages behind the self-hosted passkey login of [ADR-045](../decisions/ADR-045-passkey-login.md), in place of basic auth and the device login. All three pages are on it; the repo clean-up and Crew Call's header mode are left.

Done on the server on 2026-12-11: Pocket ID at `https://auth.hartrailroad.com`, branded from the site, with oauth2-proxy behind nginx and PKCE required; `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PK-1 | ADR-045, this page, the status portal's Sign out link and its "Signed out: reload" notice | claude | | #2234 | Merged 2026-12-11 |
| PK-2 | The `--portal` deploy guard accepts the passkey login, so the status portal copies again | claude | | #2232 | Merged 2026-12-11 |
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing; server side live 2026-12-11, repo side in #2268 | claude | | #2268 | Merged 2026-12-11; retired server files deleted the same day |
| PK-3p | The test-count ratchet excuses a test deleted with the non-Python file it names (`factory/audit/tests_held.py`), so PK-3 could drop the PHP page's tests | process-engineer | | #2262 | Merged 2026-12-11 |
| PK-6 | Sign out on `/remote/admin/` (`www/remote/admin/`), the same `/oauth2/sign_out?rd=` pattern as PK-5, returning to `/remote/admin/`; the `/sessions/admin/` link needs Crew Call's configurable sign-out URL, so it goes with PK-4. With it, the code review of #2232, #2234, #2243 and the PK-3 branch (4 findings verified; the portal guard now pins `auth.hartrailroad.com`) | claude | | #2253 | Merged 2026-12-11; live on the site |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call`; with it, the passkey Sign out on `/sessions/admin/` (from PK-6) | claude | | | Next |
| PK-5 | The portal's Sign out returns to `/status/` (a new sign-in, passkey every time) instead of ending on Pocket ID's own sign-out page | claude | | #2243 | Merged 2026-12-11; owner checked it on the live site |

## Handoff (2026-12-11)

Moves to the process-followups session.

- **Checked:** the owner signed in with the passkey on `/status/`, `/remote/admin/` and `/sessions/admin/` from the phone after the device login was retired (2026-12-11), so the server needs no way back.
- **Done 2026-12-11:** the code review of #2232, #2234, #2243 and PK-3 (#2253); PK-6 on `/remote/admin/` (#2253); PK-3 (#2268) with PK-3p (#2262); the retired device-login files on the web server deleted after PK-3's deploy (recorded in the owner's private server notes).
- **Next: PK-4**, Crew Call's trusted-header admin mode on `lnevo/crew-call`: a `header` mode beside the default `password` mode in `lib/api.php` (`is_admin()` and `whoami`), accepted only from the proxy (trusted address or a shared header nginx sets), a group check, CSRF kept on writes, a configurable sign-out URL; then HART's overlay turns it on and nginx passes the user header on `/sessions/api.php`.
- **Server facts** (the Pocket ID and oauth2-proxy services, the client's PKCE and re-authentication settings, backups, the recovery link) are in the owner's private server notes, not here.
