# Passkey login for the site's admin pages

Status: active
Lead: Static site framework or CMS, since 2026-12-11 12:03
Goal: Puts the site's admin pages behind the self-hosted passkey login of [ADR-045](../decisions/ADR-045-passkey-login.md), in place of basic auth and the device login. All three pages are on it; the repo clean-up and Crew Call's header mode are left.

Done on the server on 2026-12-11: Pocket ID at `https://auth.hartrailroad.com`, branded from the site, with oauth2-proxy behind nginx and PKCE required; `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PK-1 | ADR-045, this page, the status portal's Sign out link and its "Signed out: reload" notice | claude | | #2234 | Landing |
| PK-2 | The `--portal` deploy guard accepts the passkey login, so the status portal copies again | claude | | #2232 | Merged 2026-12-11 |
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing | claude | | | Next |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call` | claude | | | Not started |
| PK-5 | The portal's Sign out returns to `/status/` (a new sign-in, passkey every time) instead of ending on Pocket ID's own sign-out page | claude | | | Open |
