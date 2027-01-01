#!/usr/bin/env hart-python
"""The files the website publishes that are built from their sources, not committed (ADR-036).

    python3 www/scripts/site_views.py           # (make site-data) build every view into www/, for a plain http.server
    python3 www/scripts/site_views.py --list    # the views' paths under www/, one a line

The views made from railroad data are the site package's (jmri/build/site/site_package.py); the rule page's data and
the pages filled from the package's values (FROM_VALUES) are built here. The site build (prepare_site.py, stage 1b) and the local preview (serve_portal.py) take the
package's files from its folder, site-package/; factory/check.sh builds each view in memory and runs its checks (its
own step in factory/pipeline/checks.toml).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/site", "factory/audit")
import site_package  # noqa: E402
from site_package import ViewError, write  # noqa: E402

PORTAL = Path(__file__).resolve().parent.parent


# why: the rule page's data carries rule text, so it sits under admin/, which the site serves only after sign-in
def _rulings_text() -> str:
    import check_rulings

    root = PORTAL.parent
    registry, archive = check_rulings.REGISTRY, check_rulings.ARCHIVE
    try:
        rows = check_rulings.parse(check_rulings.current(root, registry), registry, "ruling")[0]
        gone = check_rulings.parse(check_rulings.current(root, archive), archive, "withdrawn")[0]
    except check_rulings.RulingsError as err:
        raise ViewError(str(err)) from err
    return json.dumps({"ruling": rows, "withdrawn": gone}, ensure_ascii=False) + "\n"


def _layout_docs(package: Path | None = None) -> str:
    import build_layout_docs

    try:
        return build_layout_docs.view(package)
    except build_layout_docs.PageError as err:
        raise ViewError(str(err)) from err


# site path -> builder of its text from the values in a site package folder, or worked out now with no folder
FROM_VALUES = {"behind/layout-docs.html": _layout_docs}
# site path -> builder of its checked text
OWN = {"admin/data/rulings.json": _rulings_text, **FROM_VALUES}
VIEWS = {**OWN, **site_package.VIEWS}


def build(rel: str, make=None) -> str:
    return site_package.build(rel, VIEWS[rel] if make is None else make)


def refresh(root: Path = PORTAL, views: dict | None = None) -> list[str]:
    """Build every view into `root` (www/ by default). A view that cannot be built has its old copy removed, so
    nothing serves it stale; returns the error of each such view (empty when all were written)."""
    root = Path(root)
    if not root.is_dir():
        raise ViewError(f"{root} is not a folder")
    failed = []
    for rel, make in (VIEWS if views is None else views).items():
        out = root / rel
        try:
            write(out, build(rel, make))
        except ViewError as err:
            try:
                out.unlink(missing_ok=True)
            except OSError as gone:
                err = f"{err}\n(and cannot remove the old {out}: {gone.strerror or gone})"
            failed.append(str(err))
    return failed


def preview() -> list[str]:
    """What the local preview builds when it starts: the site package, and this module's own view into www/."""
    return site_package.build_folder()[1] + refresh(views=OWN)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the views' paths under www/ and build nothing")
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(f"www/{rel}" for rel in VIEWS))
        return 0
    failed = refresh()
    for rel in VIEWS:
        if (PORTAL / rel).is_file():
            print(f"wrote www/{rel}")
    if failed:
        print("\n".join(failed), file=sys.stderr)
        print(f"{len(failed)} of {len(VIEWS)} views not built; their local copies are removed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
