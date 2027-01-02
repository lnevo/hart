# ADR-045 — The site's admin pages use a self-hosted passkey login

- **Status:** Accepted 2026-12-11
- **Date:** 2026-12-11
- **Deciders:** lnevo
- **Related:** replaces the login of the [ADR-040 amendment of 2026-11-30](ADR-040-site-deploys-recorded-current-one-at-a-time.md) (basic auth, then the remembered-device login of 2026-12-09); project [passkey-login](../../archive/history/wiki/projects/passkey-login.md); [session-host](../../archive/history/wiki/projects/session-host.md) (Crew Call)

## Context

`/status/`, `/remote/admin/` and `/sessions/admin/` were behind HTTP basic auth, and from 2026-12-09 behind a remembered-device cookie that still asked for that password once per device. The owner wanted a better login with no passwords to manage and no third-party sign-in service. Admin here is a few people, and except for Crew Call it is read-only.

Options weighed on 2026-12-11: Authelia (built around a password per user), Authentik or Keycloak (too large for a few users), client certificates (awkward on phones), the VPN alone (no user name), our own PHP passkeys (security code to own), and Pocket ID with oauth2-proxy.

## Decision

1. **Pocket ID** (self-hosted OIDC provider, passkeys only, pinned to v3) runs at `https://auth.hartrailroad.com`. Public sign-up is off; users are added by the admin with a setup link. Only the group `admins` may sign in to the site.
2. **oauth2-proxy** (self-hosted) sits behind nginx: `auth_request` guards `/status/`, `/admin/vpn/` (moved from `/remote/admin/` on 2026-12-18) and `/sessions/admin/`; a visitor without the cookie is sent to Pocket ID. The OIDC client is confidential and requires PKCE (S256).
3. **Branding** comes from the site: the HART logo, Barlow Condensed for titles, the site's teal, and a toned Neville Island photo. The sign-in reads "Sign in to HART Railroad".
4. **Behind the gate nothing changed**: Crew Call keeps its own admin password and `/remote` its browser signing key until Crew Call gets a trusted-header mode. Guest answer links stay unauthenticated by design.
5. The status portal has a Sign out link that ends the site's session and returns to `/status/`; the client requires re-authentication, so every sign-in to the site asks for the passkey even while Pocket ID's own session lasts. Re-authentication is a setting of the Pocket ID client, not a parameter of the sign-in redirect, so no repo check can see it; the owner checked it on the live site (2026-12-11). Its deploy guard copies only when `/status/` redirects to the sign-in and the sign-in hands over to `https://auth.hartrailroad.com/authorize`.

## Consequences

- No passwords: passkeys sync through the owner's iCloud Keychain; a lost device is fixed with a new setup link, made in the admin page or on the server.
- Two small services to keep up (pinned versions; back up Pocket ID's data and its encryption key before an upgrade).
- The remembered-device login (`www/device-login/`) was retired on 2026-12-11 (lane PK-3 of the [project page](../../archive/history/wiki/projects/passkey-login.md)); old links to `/device-login/` land on `/status/`.
- Server specifics (paths, files, rollback) are in the owner's private server notes, not here (R26).
