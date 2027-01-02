#!/usr/bin/env hart-python
"""Write the tables file page and its browser data from the JMRI tables file.

    python3 www/scripts/build_tables_browser.py          # write both
    python3 www/scripts/build_tables_browser.py --check  # exit 1 if the page is stale or the data fails a check

Writes www/data/tables-browser.json (the browser's rows, jmri/build/site/tables_data.py) and fills the marked
regions of www/behind/tables-file.html (its numbers, version and excerpts; see
tables_page.py). prepare_site.py runs the same fill on every site build.

The page is committed; the JSON is not (ADR-036): the site package holds it for the site build and the local
preview, and --check builds it in memory and checks it (problems()).
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import paths  # noqa: E402

hartlib.root.use("jmri/build/site", "www/scripts")
import page_values  # noqa: E402
from portal_common import page_source  # noqa: E402
import tables_facts  # noqa: E402
import tables_page  # noqa: E402
from tables_data import OUT_REL, SRC, BrowserDataError, build, data_text, load, problems, view  # noqa: E402, F401

PAGE_REL = Path("behind/tables-file.html")
WWW = paths.REPO_ROOT / "www"


def page_text(raw: bytes, root: ET.Element, www: Path | str = WWW) -> str:
    """The tables file page in `www` with its marked regions filled from the tables file. BrowserDataError when the
    page and the file disagree (tables_facts.PageError)."""
    return _filled(www, lambda: tables_facts.facts(raw, root))


def _filled(www: Path | str, values: Callable[[], tables_facts.Facts]) -> str:
    try:
        return tables_page.fill(page_source(PAGE_REL, www).read_text(encoding="utf-8"), values())
    except tables_facts.PageError as exc:
        raise BrowserDataError(str(exc)) from exc


def outputs(www: Path | str = WWW, src: Path | str = SRC) -> dict[Path, str]:
    """{path under www: text} for the browser data and the filled page, read from `www`."""
    raw, root = load(src)
    return {OUT_REL: data_text(root), PAGE_REL: page_text(raw, root, www)}


def stale(www: Path | str = WWW, src: Path | str = SRC) -> list[Path]:
    """The committed page under `www` when its text differs from what the tables file gives (the data is not
    committed, so it is never stale: data_text() builds and checks it)."""
    raw, root = load(src)
    data_text(root)
    page = page_source(PAGE_REL, www)
    return [] if page.is_file() and page.read_text(encoding="utf-8") == page_text(raw, root, www) else [PAGE_REL]


def write(www: Path | str = WWW, src: Path | str = SRC) -> dict[Path, str]:
    out = outputs(www, src)
    for rel, text in out.items():
        path = page_source(rel, www)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return out


def write_page(www: Path | str, package: Path | None = None) -> None:
    """Fill the tables file page in `www` (the site build's copy) with the values the site package holds."""
    text = _filled(www, lambda: page_values.get("tables-file", BrowserDataError, package))
    page_source(PAGE_REL, www).write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write www/%s and www/%s from the tables file." % (PAGE_REL, OUT_REL))
    parser.add_argument(
        "--check", action="store_true", help="exit 1 when the page is stale or the data fails a check; write nothing"
    )
    args = parser.parse_args(argv)  # an unknown argument is a usage error (exit 2), never a write run
    if not args.check:
        paths.exit_if_overridden(Path(__file__).name)
    try:
        if args.check:
            if stale():
                print(
                    "www/%s is stale; run python3 www/scripts/build_tables_browser.py and commit it" % PAGE_REL,
                    file=sys.stderr,
                )
                return 1
            print("tables-file.html is current and tables-browser.json builds and passes its checks")
            return 0
        done = write()
    except BrowserDataError as err:
        print(err, file=sys.stderr)
        return 1
    for rel, text in done.items():
        print("wrote www/%s (%d bytes)" % (rel, len(text.encode())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
