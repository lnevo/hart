---
name: owner-preview
description: Use when the owner asks to see a page or mockup, or is on the phone. Use when the owner asks to see, open, link or "open me a copy" of a page, mockup, sheet or unmerged site change, says they are on the phone or away from the Mac, or asks where a screenshot is.
---

# Showing work to the owner

The owner looks at the real page in a browser, not at PNGs. Screenshots are for your own checks. Panels, desks and published looks also follow the panel-approval skill.

## At the Mac

Open the page in the owner's browser: a built site page from the worktree's output served on 127.0.0.1, a status portal page as the dashboard skill says. Give the URL in one line.

## On the phone, at home or away

The owner's phone reaches the house network over the VPN, so the Mac's default LAN address works at home and away; always use it. Serve the worktree read-only on the Mac's LAN address and send that link:

1. `ipconfig getifaddr "$(route -n get default | awk '/interface:/{print $2}')"` for the address (the default route's interface; on this Mac it is not always en0).
2. From the folder to show, holding nothing private (a worktree's `www/`, or a scratchpad folder with only the sheet; never a worktree or repo root, or `private/`): `python3 -m http.server <port> --bind <address>` in the background; any free port from 8790.
3. `curl -sI` the page once, then send `http://<address>:<port>/<page>`. A `#id` deep link works.

Never open `serve_portal.py` to the LAN: it carries edit APIs. Photos can be missing in a worktree (no media); say so if the page needs them. LAN addresses stay out of the repo and published text.

## If the link does not load

The VPN may be off on the phone. Ask the owner to turn it on, offer a private artifact (claude-artifacts) for a one-off page or sheet, or wait for the merge and deploy if it is a site change.

## After

Stop the server by its PID once the owner has looked or the change is merged. Tell the owner what is shown, not how it was served.
