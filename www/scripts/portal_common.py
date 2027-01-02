"""What the parts of the site build share: the portal folder, the site URL and share text, the leak patterns,
and where a published file really lives (jmri/build/site/published-files.json).

The site build is prepare_site.py; it re-exports these names. SITE_URL is the one setting that changes
while it runs (main() sets it from --site-url), so the other parts read it as portal_common.SITE_URL, never as an
imported name.
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/site")
import site_sources  # noqa: E402

REPO_ROOT = hartlib.root.REPO_ROOT
PORTAL = REPO_ROOT / "www"
# The site's plain style sheets, which the Astro pages import too, in cascade order, for what is not an Astro page:
# fonts, tokens, element rules, header and shared parts (/sessions/), then the page rules (the share cards).
SHARED_SHEETS = tuple(f"astro/src/styles/site/{name}.css" for name in ("fonts", "tokens", "base", "header", "page"))
SITE_SHEETS = (*SHARED_SHEETS, "astro/src/styles/page-parts.css")
# Strings that mean a local host, port, or workspace path leaked into the public tree.
# why: the rules page shows verbatim a withdrawn rule saying the Pi hostname "counts like localhost"; only that phrase is exempt.
LEAK_PATTERNS = re.compile(
    r"(?<!counts like )localhost|127\.0\.0\.1|/Users/|external/sts-docker-data|\.\./media/|media/archive/|media/hart-research|media/photos-layout|media/dj-trains|ops/car-cards"
)
# The gitignored mirrors and source folders that data files point into with ../; the photo and logo stages copy
# from them, and the scrub stage drops any field still pointing there.
MIRROR_PREFIXES = ("../external/", "../media/", "../ops/", "../docs/")
# Share previews (Facebook, iMessage, …) read static tags only, so every page gets them at build time.
# The site is served at the domain root; override with --site-url or HART_SITE_URL.
SITE_URL = os.environ.get("HART_SITE_URL", "https://www.hartrailroad.com/")
SHARE_DESCRIPTION = (
    "Neville Island on the HART Railroad: the prototype's history and industries, "
    "operating sessions, and the layout build."
)


class PortalBuildError(Exception):
    """A public-site build stage found something it must not publish or cannot build; the message names the file."""


# the running build's site package folder; None outside a build
PACKAGE: Path | None = None


@contextlib.contextmanager
def packed() -> Iterator[Path]:
    """A package folder of this build's own, which _source() reads while it is open."""
    global PACKAGE
    with tempfile.TemporaryDirectory() as folder:
        PACKAGE = Path(folder).resolve()
        try:
            yield PACKAGE
        finally:
            PACKAGE = None


def page_source(rel: str | Path, www: Path | str = PORTAL) -> Path:
    """The file under `www` that holds a page: its HTML, else the Astro page that builds it."""
    page = Path(www) / rel
    astro = Path(www) / "astro/src/pages" / Path(rel).with_suffix(".astro")
    return astro if astro.is_file() and not page.is_file() else page


def _manifest() -> dict[str, str]:
    return site_sources.documents(PORTAL.parent)


def _source(rel: str) -> Path:
    """Where a site-relative file is read from: the package, its manifest source outside a build, or the site tree."""
    listed = _manifest()
    if PACKAGE and (name := site_sources.held(rel, listed)):
        return PACKAGE / name
    source = listed.get(rel)
    return PORTAL.parent / source if source else (PORTAL / rel).resolve()
