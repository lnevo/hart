# Passkey login for the site's admin pages

Status: active
Lead: Static site framework or CMS, since 2026-12-11 12:03
Goal: Replace basic auth and the device login on the site's admin pages with the self-hosted passkey login of [ADR-045](../decisions/ADR-045-passkey-login.md).

Done on the server on 2026-12-11: Pocket ID at `https://auth.hartrailroad.com`, branded from the site, with oauth2-proxy behind nginx and PKCE required; `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PK-1 | ADR-045, this page, the status portal's Sign out link and its "Signed out: reload" notice | claude | | #2234 | Merged 2026-12-11 |
| PK-2 | The `--portal` deploy guard accepts the passkey login, so the status portal copies again | claude | | #2232 | Merged 2026-12-11 |
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing; server side live 2026-12-11, retired files kept on the server until the passkey is confirmed on all three paths | claude | | | Server done; PR open |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call` | claude | | | Not started |

## Handoff (2026-12-11)

Moves to the process-followups session after this PR lands.

- **Next: PK-4**, Crew Call's trusted-header admin mode on `lnevo/crew-call`: a `header` mode beside the default `password` mode in `lib/api.php` (`is_admin()` and `whoami`), accepted only from the proxy (trusted address or a shared header nginx sets), a group check, CSRF kept on writes, a configurable sign-out URL. Then HART's overlay turns it on and nginx passes the user header on `/sessions/api.php`.
- **PK-3:** the server side is live (device login off; `/device-login/` answers 302 to `/status/`). This PR is the repo side. The next site deploy takes `www/device-login/device.php` off the docroot.
- **Held:** the retired device-login files are still on the web server (moved, not deleted) with a rollback in the owner's private server notes. Deleting them waits for the owner's answer through the desk.
- **Server facts** (Pocket ID and oauth2-proxy services, the client's PKCE and re-authentication settings, backups, recovery link) are in the owner's private server notes, not here.
