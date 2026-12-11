# Passkey login for the site's admin pages

Status: active
Lead: Static site framework or CMS, since 2026-12-11 12:03
Goal: Replace basic auth and the device login on the site's admin pages with the self-hosted passkey login of [ADR-045](../decisions/ADR-045-passkey-login.md).

## Done (2026-12-11)

- Pocket ID at `https://auth.hartrailroad.com`, branded from the site, and oauth2-proxy behind nginx; PKCE required.
- `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.
- The status portal's deploy guard accepts the passkey login ([#2232](https://github.com/lnevo/hart/pull/2232)); the portal has a Sign out link and says "Signed out: reload" when its cookie runs out.

## Left

| Item | Who |
|---|---|
| Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing | owner decides |
| Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic, default stays the password) | agent, on `lnevo/crew-call` |
