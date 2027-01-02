# Crew Call overlay for HART

HART's layout files for [Crew Call](../../archive/history/wiki/projects/session-host.md), the app that coordinates the people at an operating session. The app is its own repo, the submodule `external/crew-call`; this folder is laid on top of its `public/` folder.

- `config.json`: the jobs (from the crew sheets), the invitation text (from `www/docs/Session_Invitation_Emails.md`), the time zone and the default group.
- `theme.css`, `theme.js`: the site's CSS, header and footer. `theme.css` imports `site.css`, which the site build writes beside it from `www/astro/src/styles/site/`.

Names, addresses and answers are never here: they live in the app's private data folder, outside every repo (`--data` below).

Run it on the Mac from a built site, which holds `site.css` (`python3 www/scripts/prepare_site.py ~/.cache/hart/crew-site`; `CREWCALL_SRC` is the app's clone), then open `http://localhost:8090/sessions/admin/`. Build again after a change here.

```bash
$CREWCALL_SRC/tools/serve.sh --overlay ~/.cache/hart/crew-site/sessions --site ~/.cache/hart/crew-site --data ~/.local/share/crew-call/hart --port 8090
docker exec -it crew-call-dev php /app/bin/crewcall.php set-password   # once
```

On the website the site build lays this folder over the app into `/sessions/` (`www/scripts/portal_sessions.py`).
