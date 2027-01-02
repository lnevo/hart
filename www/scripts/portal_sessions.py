"""Site build stage: Crew Call at /sessions/ (archive/history/wiki/projects/session-host.md)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from portal_common import PORTAL, SHARED_SHEETS, PortalBuildError

MOUNT = Path("sessions")
APP_DIR = MOUNT / "_app"
OVERLAY_SKIP = {"README.md"}
IGNORE = shutil.ignore_patterns(".DS_Store")
SITE_THEME = '<script src="/js/theme.js"></script>'
# ops/crew-call/theme.css imports it: the site's fonts, tokens, element rules, header, menu, search and footer
SITE_CSS = "site.css"


def sessions_stage(dest: Path, repo: Path, *, strict: bool) -> bool:
    app, overlay = repo / "external" / "crew-call", repo / "ops" / "crew-call"
    out = dest / MOUNT
    if out.exists():
        shutil.rmtree(out)
    if not (app / "public" / "api.php").is_file():
        msg = "external/crew-call is not checked out (git submodule update --init external/crew-call)"
        if strict:
            raise PortalBuildError(f"Refusing to build: {msg}; /sessions/ would vanish from the site.")
        print(f"Skipped /sessions/: {msg}")
        return False
    if not (overlay / "config.json").is_file():
        raise PortalBuildError("ops/crew-call/config.json is missing")
    shutil.copytree(app / "public", out, ignore=IGNORE)
    for src in overlay.iterdir():
        if src.is_file() and src.name not in OVERLAY_SKIP:
            shutil.copy2(src, out / src.name)
    json.loads((out / "config.json").read_text(encoding="utf-8"))
    css = "".join((PORTAL / name).read_text(encoding="utf-8") for name in SHARED_SHEETS)
    (out / SITE_CSS).write_text(css, encoding="utf-8")
    for page in out.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        if "<head>" not in text:
            raise PortalBuildError(f"{page.relative_to(dest)}: no <head> for the site's theme script")
        page.write_text(text.replace("<head>", f"<head>\n  {SITE_THEME}", 1), encoding="utf-8")
    for part in ("lib", "bin"):
        shutil.copytree(app / part, dest / APP_DIR / part, ignore=IGNORE)
    print(f"Built {MOUNT}/ (Crew Call {_version(app)})")
    return True


def _version(app: Path) -> str:
    run = subprocess.run(["git", "-C", str(app), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return run.stdout.strip() or "unknown"
