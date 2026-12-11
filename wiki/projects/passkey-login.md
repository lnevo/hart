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
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing; server side live 2026-12-11, retired files kept on the server until the passkey is confirmed on all three paths | claude | F1 started | | Server done; PR waits |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call` | claude | | | Not started |
