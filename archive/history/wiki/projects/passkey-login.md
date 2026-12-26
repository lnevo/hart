# Passkey login for the site's admin pages

Status: done (2026-12-11)
Goal: Puts the site's admin pages behind the self-hosted passkey login of [ADR-045](../../../../wiki/decisions/ADR-045-passkey-login.md), in place of basic auth and the device login. All three pages are on it; the repo clean-up and Crew Call's header mode are left.

Done on the server on 2026-12-11: Pocket ID at `https://auth.hartrailroad.com`, branded from the site, with oauth2-proxy behind nginx and PKCE required; `/status/`, `/remote/admin/` and `/sessions/admin/` on the passkey login.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PK-1 | ADR-045, this page, the status portal's Sign out link and its "Signed out: reload" notice | claude | | #2234 | Merged 2026-12-11 |
| PK-2 | The `--portal` deploy guard accepts the passkey login, so the status portal copies again | claude | | #2232 | Merged 2026-12-11 |
| PK-3 | Remove the device login (`www/device-login/`, its nginx blocks, test and data) now that it guards nothing; server side live 2026-12-11, repo side in #2268 | claude | | #2268 | Merged 2026-12-11; retired server files deleted the same day |
| PK-3p | The test-count ratchet excuses a test deleted with the non-Python file it names (`factory/audit/tests_held.py`), so PK-3 could drop the PHP page's tests | process-engineer | | #2262 | Merged 2026-12-11 |
| PK-6 | Sign out on `/remote/admin/` (`www/remote/admin/`), the same `/oauth2/sign_out?rd=` pattern as PK-5, returning to `/remote/admin/`; the `/sessions/admin/` link needs Crew Call's configurable sign-out URL, so it goes with PK-4. With it, the code review of #2232, #2234, #2243 and the PK-3 branch (4 findings verified; the portal guard now pins `auth.hartrailroad.com`) | claude | | #2253 | Merged 2026-12-11; live on the site |
| PK-4 | Crew Call: a trusted-header admin mode so the passkey login replaces its password (generic; the default stays the password), on `lnevo/crew-call`; with it, the passkey Sign out on `/sessions/admin/` (from PK-6) | claude | | lnevo/crew-call#3, #2278 | Merged and live 2026-12-11; owner checked sign-in and Log out on `/sessions/admin/` |
| PK-5 | The portal's Sign out returns to `/status/` (a new sign-in, passkey every time) instead of ending on Pocket ID's own sign-out page | claude | | #2243 | Merged 2026-12-11; owner checked it on the live site |

## Handoff (2026-12-11)

Moves to the process-followups session.

- **Checked:** the owner signed in with the passkey on `/status/`, `/remote/admin/` and `/sessions/admin/` from the phone after the device login was retired (2026-12-11), so the server needs no way back.
- **Done 2026-12-11:** the code review of #2232, #2234, #2243 and PK-3 (#2253); PK-6 on `/remote/admin/` (#2253); PK-3 (#2268) with PK-3p (#2262); the retired device-login files on the web server deleted after PK-3's deploy (recorded in the owner's private server notes).
- **PK-4 done 2026-12-11:** Crew Call's trusted-header mode (lnevo/crew-call#3, submodule bump #2278) is on for HART. The proxy passes the signed-in user, the group and a shared secret on `/sessions/api.php`, and guests fall back to the same PHP without them. The server details and rollback are in the owner's private server notes.
- **Server facts** (the Pocket ID and oauth2-proxy services, the client's PKCE and re-authentication settings, backups, the recovery link) are in the owner's private server notes, not here.

## Retro

Agent outcomes: 106 lane PRs merged in the span (counted by time, not project), first-time share 1.0; 21 review findings, 15 confirmed by finding-verifier.

What worked:

- The passkey login replaced basic auth and the device login on all three admin pages in one day, and the owner checked each on the phone (PK-1 to PK-6).
- The code review after the fact (#2253) found one real gap: the deploy guard accepted any provider host. finding-verifier kept the fixes to what was confirmed.
- PK-3p (#2262) made the test-count rule handle tests of non-Python pages, so PK-3 shipped without the broken coverage record.

What to fix, each a lane, a PR or none:

- #2253: PK-1, PK-2 and PK-5 merged with no code review; the owner called that a mistake. #2253 was the review after the fact; lead PRs get `/code-review` before `make land` as lanes do.
- #2262: its review left `factory/ci/trim_coverage.py --fewer` without the new file rule, and the coverage record fails on the Mac under load and on Windows (9 of 14 suites, no `coverage` in the ops venv); repo-trim's T1c takes both.
- Lead tracking by session name broke when this session was renamed mid-project, so the desk queued a fix with process-followups: none.
