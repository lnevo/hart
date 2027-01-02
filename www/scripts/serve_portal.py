#!/usr/bin/env hart-python
"""Serve the website tree + archive and gallery edit APIs, local only.

The site package (jmri/build/site/site_package.py: the files made from railroad data) is built at start and served
from its folder, and the rule page's data is built into www/, so the preview never shows a missing or stale one; one
that cannot be built is removed and named, with why; fix the source and restart the preview. Restart it too to
see an edit of a file the package also holds (data/publications.json, a crew map page, a logo), or of the
repository guide, whose filled copy is written into the package folder. The documents
published-files.json lists are served from their sources, so an edit to one shows at once.
The gitignored build-times feed is copied in at start too (build_times_last.place).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, UTC
from http.server import HTTPServer, SimpleHTTPRequestHandler
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "jmri/build/site")
import astro_site  # noqa: E402
import site_package  # noqa: E402
import archive_catalogue  # noqa: E402  (the master that archive.json copies credits and paths from, ADR-039)
import site_sources  # noqa: E402
import site_views  # noqa: E402
import build_times_last  # noqa: E402
import repo_guide_page  # noqa: E402
import prototype_sources_page  # noqa: E402
import portal_nojs_pages  # noqa: E402
from hartlib.core import paths  # noqa: E402

ROOT = paths.REPO_ROOT
ARCHIVE_PATH = ROOT / "www/data/archive.json"
ARCHIVE_LOG = ROOT / "www/review-data/archive_review_log.jsonl"
CATALOGUE_PATH = archive_catalogue.CATALOGUE
API_ARCHIVE = "/api/archive/item"
API_ARCHIVE_PING = "/api/archive/ping"
API_ARCHIVE_TO_LAYOUT = "/api/archive/to-layout"
API_GALLERY = "/api/gallery/item"
API_GALLERY_PING = "/api/gallery/ping"
GALLERY_PATH = ROOT / "www/data/gallery.json"
ARCHIVE_BUCKETS = {"curated", "review", "discard"}
ARCHIVE_KINDS = {"photo", "ad", "clipping", "map", "document", "graphic"}
ARCHIVE_CONFIDENCE = {"verified", "likely", "none"}
ARCHIVE_TEXT_FIELDS = ("title", "caption", "date", "credit", "source_url", "reason", "rights")
LOCAL_NAMES = {"127.0.0.1", "localhost", "[::1]"}
PUBLISHED = site_sources.documents(ROOT)
SERVED_ROOTS = {"www", "external", "media", "ops", "docs"}


class PortalHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def translate_path(self, path: str) -> str:
        """Serve manifest entries from their source and the package's other files from its folder, as the deployed
        site would."""
        asked = unquote(urlsplit(path).path)
        rel = asked.removeprefix("/www/")
        if asked.startswith("/www/"):
            page = f"{rel}index.html" if rel.endswith("/") else rel
            held = Path(os.path.normpath(site_package.FOLDER / page))
            inside = held.is_relative_to(site_package.FOLDER)
            if page.startswith("_astro/") and ".." not in page:  # the Astro pages' style sheets
                return str(astro_site.build(tree=site_package.FOLDER) / page)
            built = page in {**site_package.VIEWS, **site_package.FILLED}
            if inside and (built or (page not in PUBLISHED and held.is_file())):
                return str(held)
        elif (logo := site_sources.held(f"..{asked}", {})) and (site_package.FOLDER / logo).is_file():
            return str(site_package.FOLDER / logo)
        source = PUBLISHED.get(rel)
        return str(ROOT / source) if source else super().translate_path(path)

    def _servable_path(self) -> bool:
        """Serve only the website and its media; the repo root holds .env.local and .git."""
        parts = [p for p in unquote(urlsplit(self.path).path).split("/") if p]
        if not parts or parts[0] not in SERVED_ROOTS or any(p.startswith(".") for p in parts):
            self.send_error(404, "Not found")
            return False
        return True

    def _local_host(self) -> bool:
        """Refuse requests whose Host is not this machine (DNS rebinding reads the whole tree)."""
        host = (self.headers.get("Host") or "").strip().lower()
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]", 1)[0] + "]"
        if name in LOCAL_NAMES:
            return True
        self.send_error(403, "Local requests only")
        return False

    def _same_origin_json(self) -> bool:
        """Edits must come from a portal page here: JSON body and a local Origin.

        Requiring application/json forces a CORS preflight that this server never
        answers, so another site open in the browser cannot post edits.
        """
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            self.send_error(415, "Expected application/json")
            return False
        origin = urlsplit(self.headers.get("Origin") or "")
        if origin.scheme != "http" or (origin.hostname or "") not in LOCAL_NAMES:
            self.send_error(403, "Cross-origin edits refused")
            return False
        return True

    def do_HEAD(self) -> None:
        if self._local_host() and self._servable_path():
            super().do_HEAD()

    def do_GET(self) -> None:
        if not self._local_host():
            return
        # The edit pages ask "can I save here?" with a ping. Answer it before the
        # file check, which only serves www/, media/ and the like and would 404 it.
        route = self.path.split("?", 1)[0]
        if route in (API_ARCHIVE_PING, API_GALLERY_PING):
            self._send_json(200, {"ok": True})
            return
        if not self._servable_path():
            return
        super().do_GET()

    def send_head(self):
        """Render the lineage pages from source on each preview request."""
        route = unquote(urlsplit(self.path).path)
        if route.startswith("/www/"):
            rel = Path(route.removeprefix("/www/") + ("index.html" if route.endswith("/") else ""))
            if rel.as_posix() in astro_site.pages() and not (site_package.FOLDER / rel).is_file():
                try:
                    content = astro_site.built_page(astro_site.build(tree=site_package.FOLDER), rel.as_posix()).encode(
                        "utf-8"
                    )
                except (astro_site.PortalBuildError, OSError) as e:
                    self.send_error(500, "Cannot build the page", str(e))
                    return None
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                return BytesIO(content)
            if data_rel := portal_nojs_pages.LINEAGE.get(rel):
                portal = ROOT / "www"
                try:
                    source = (portal / rel).read_text(encoding="utf-8")
                    data = json.loads((portal / data_rel).read_text(encoding="utf-8"))
                    page = portal_nojs_pages.render_lineage(source, data)
                except (OSError, ValueError, KeyError):
                    page = None
                if page is None:
                    self.send_error(500, "Cannot render the lineage page")
                    return None
                content = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                return BytesIO(content)
        return super().send_head()

    def _read_body(self) -> dict | None:
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            self.send_error(400, "Empty body")
            return None
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_error(400, "Invalid JSON")
            return None
        if not isinstance(body, dict):
            self.send_error(400, "Expected a JSON object")
            return None
        return body

    def do_POST(self) -> None:
        if not (self._local_host() and self._same_origin_json()):
            return
        route = self.path.split("?", 1)[0]
        if route == API_ARCHIVE:
            body = self._read_body()
            if body is not None:
                code, payload = _update_archive_item(body)
                self._send_json(code, payload)
            return
        if route == API_GALLERY:
            body = self._read_body()
            if body is not None:
                code, payload = _update_gallery_item(body)
                self._send_json(code, payload)
            return
        if route == API_ARCHIVE_TO_LAYOUT:
            body = self._read_body()
            if body is not None:
                code, payload = _move_archive_item_to_layout(body)
                self._send_json(code, payload)
            return
        self.send_error(404)

    def _send_json(self, code: int, payload: object) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        req = args[0] if args else ""
        if "/api/archive/" in str(req):
            return
        super().log_message(format, *args)


Reply = tuple[int, dict]
ARCHIVE_ENUMS = (
    ("bucket", ARCHIVE_BUCKETS, "bucket must be curated, review, or discard"),
    ("kind", ARCHIVE_KINDS, "unknown kind"),
    ("credit_confidence", ARCHIVE_CONFIDENCE, "credit_confidence must be verified, likely, or none"),
)


def _log_archive(entry: dict) -> None:
    ARCHIVE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with ARCHIVE_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": datetime.now(UTC).isoformat(), **entry}, ensure_ascii=False) + "\n")


def _archive_changes(body: dict) -> tuple[dict, Reply | None]:
    changes: dict = {}
    for field, allowed, message in ARCHIVE_ENUMS:
        if field in body:
            if body[field] not in allowed:
                return {}, (400, {"error": message})
            changes[field] = body[field]
    for field in ARCHIVE_TEXT_FIELDS:
        if field in body:
            changes[field] = str(body[field] or "").strip()
    url = changes.get("source_url")
    if url and urlsplit(url).scheme not in ("http", "https"):
        return {}, (400, {"error": "source_url must be an http(s) link"})
    if "tags" in body:
        tags = body["tags"]
        if isinstance(tags, str):
            tags = tags.split(",")
        changes["tags"] = [str(t).strip() for t in tags if str(t).strip()]
    if not changes:
        return {}, (400, {"error": "nothing to change"})
    return changes, None


def _update_archive_item(body: dict) -> Reply:
    """Apply an owner edit (bucket move, caption fix) to data/archive.json and log it."""
    item_id = str(body.get("id") or "")
    if not item_id:
        return 400, {"error": "id required"}
    changes, refusal = _archive_changes(body)
    if refusal:
        return refusal

    # HTTPServer is single-threaded, so read-modify-write here cannot interleave.
    data = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    item = next((it for it in data.get("items", []) if it.get("id") == item_id), None)
    if item is None:
        return 404, {"error": f"no archive item {item_id}"}
    before = {k: item.get(k) for k in changes}
    item.update(changes)
    # a credit, link or rights fix belongs to the catalogue: both are checked, then written master first
    refused = _save_archive(lambda rows: archive_catalogue.synced(rows, item), data)
    if refused:
        return refused
    _log_archive({"id": item_id, "before": before, "after": changes})
    return 200, {"item": item}


def _save_archive(
    change: Callable[[list[dict]], list[dict]], data: dict, also: dict[Path, object] | None = None
) -> Reply | None:
    """archive_catalogue.save of `change`(catalogue rows), `data` and `also`: None when saved, else a 409 refusal."""
    try:
        rows = change(archive_catalogue.read(CATALOGUE_PATH))
    except archive_catalogue.IdClash as exc:
        return 409, {"error": f"not saved: {exc}"}
    problems = archive_catalogue.save(rows, data, CATALOGUE_PATH, ARCHIVE_PATH, also)
    if problems:
        return 409, {"error": "not saved: the catalogue check failed", "problems": problems}
    return None


def _write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _gallery_id(album: str, title: str, taken: set) -> str:
    """Stable id for a gallery item (photos/#layout/<id> and site search): album and title as a slug,
    numbered when another item already has it. Existing ids never change, so a title edit keeps the link."""
    base = re.sub(r"[^a-z0-9]+", "-", f"{album} {title}".lower()).strip("-") or "photo"
    new, n = base, 2
    while new in taken:
        new, n = f"{base}-{n}", n + 1
    return new


def _move_archive_item_to_layout(body: dict) -> Reply:
    """Move an archive item into the Layout photos gallery (data/gallery.json, album "layout")."""
    item_id = str(body.get("id") or "")
    if not item_id:
        return 400, {"error": "id required"}
    data = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    items = data.get("items", [])
    item = next((it for it in items if it.get("id") == item_id), None)
    if item is None:
        return 404, {"error": f"no archive item {item_id}"}
    gallery = json.loads(GALLERY_PATH.read_text(encoding="utf-8"))
    g_items = gallery.setdefault("items", [])
    if not any(g.get("src") == item.get("src") for g in g_items):
        g_items.append(
            {
                "id": _gallery_id("layout", item.get("title") or "", {g.get("id") for g in g_items}),
                "album": "layout",
                "src": item.get("src"),
                "title": item.get("title") or "",
                "caption": item.get("caption") or "",
                "credit": item.get("credit") or "HART layout photos",
            }
        )
    _count_albums(gallery)
    data["items"] = [it for it in items if it.get("id") != item_id]
    refused = _save_archive(lambda rows: archive_catalogue.dropped(rows, item_id), data, {GALLERY_PATH: gallery})
    if refused:
        return refused
    _log_archive({"id": item_id, "before": {"bucket": item.get("bucket")}, "after": {"moved_to": "layout-photos"}})
    return 200, {"moved": item_id}


def _count_albums(gallery: dict) -> None:
    items = gallery.get("items", [])
    for album in gallery.get("albums", []):
        album["count"] = sum(1 for g in items if g.get("album") == album.get("id"))


def _send_back_to_archive(gallery: dict, idx: int, src: str) -> tuple[dict, str]:
    items = gallery["items"]
    item = items[idx]
    data = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    # why: the id must be new to the catalogue too, where logo rows share the id space with archive items
    ids = {it.get("id") for it in data.get("items", [])} | {r["id"] for r in archive_catalogue.read(CATALOGUE_PATH)}
    base = "layout-" + "".join(c if c.isalnum() else "-" for c in Path(src).stem.lower()).strip("-")
    new_id, n = base, 2
    while new_id in ids:
        new_id, n = f"{base}-{n}", n + 1
    data.setdefault("items", []).append(
        {
            "id": new_id,
            "src": src,
            "bucket": "review",
            "kind": "photo",
            "title": item.get("title") or "",
            "caption": item.get("caption") or "",
            "date": "",
            "tags": [],
            "credit": item.get("credit") or "",
            "source_url": "",
            "credit_confidence": "none",
            "rights": "",
            "reason": "Sent back from the layout room gallery.",
        }
    )
    del items[idx]
    return data, new_id


def _edit_gallery_item(body: dict, gallery: dict, idx: int) -> tuple[dict, Reply | None]:
    items = gallery["items"]
    item = items[idx]
    after: dict = {}
    albums = {a.get("id") for a in gallery.get("albums", [])}
    if "album" in body:
        if body["album"] not in albums:
            return {}, (400, {"error": "unknown album"})
        item["album"] = after["album"] = body["album"]
    for field in ("title", "caption"):
        if field in body:
            item[field] = after[field] = str(body[field] or "").strip()
    move = body.get("move")
    if move in ("up", "down"):
        # Swap with the neighbouring item in the same album.
        same = [i for i, it in enumerate(items) if it.get("album") == item.get("album")]
        pos = same.index(idx)
        other = pos - 1 if move == "up" else pos + 1
        if 0 <= other < len(same):
            j = same[other]
            items[idx], items[j] = items[j], items[idx]
        after["move"] = move
    if not after:
        return {}, (400, {"error": "nothing to change"})
    return after, None


def _update_gallery_item(body: dict) -> Reply:
    """Curate the layout-room gallery (data/gallery.json): album, text, order, or send back to Photos."""
    src = str(body.get("src") or "")
    if not src:
        return 400, {"error": "src required"}
    gallery = json.loads(GALLERY_PATH.read_text(encoding="utf-8"))
    items = gallery.setdefault("items", [])
    idx = next((i for i, it in enumerate(items) if it.get("src") == src), None)
    if idx is None:
        return 404, {"error": f"no gallery item {src}"}
    before = {k: items[idx].get(k) for k in ("album", "title", "caption")}

    if body.get("to_archive"):
        # Back to the Photos archive's To review tab, where it can be curated or discarded.
        data, new_id = _send_back_to_archive(gallery, idx, src)
        after = {"moved_to": "photos-review", "id": new_id}
    else:
        after, refusal = _edit_gallery_item(body, gallery, idx)
        if refusal:
            return refusal

    _count_albums(gallery)
    if body.get("to_archive"):
        new_item = data["items"][-1]
        refused = _save_archive(lambda rows: archive_catalogue.synced(rows, new_item), data, {GALLERY_PATH: gallery})
        if refused:
            return refused
    else:
        _write_json_atomic(GALLERY_PATH, gallery)
    _log_archive({"gallery_src": src, "before": before, "after": after})
    return 200, {"gallery": gallery}


def _fill_guide() -> list[str]:
    """Write the repository guide and the history sources page, filled, into the package folder, which is served
    ahead of the committed pages; the reasons when one cannot be filled."""
    failed = []
    for rel, write in (
        (repo_guide_page.PAGE_REL, lambda: repo_guide_page.write(site_package.FOLDER, site_package.FOLDER)),
        (prototype_sources_page.PAGE_REL, lambda: prototype_sources_page.write(site_package.FOLDER)),
    ):
        out = site_package.FOLDER / rel
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            if rel in astro_site.pages():
                out.write_text(astro_site.built_page(astro_site.build(tree=site_package.FOLDER), rel), encoding="utf-8")
            else:
                shutil.copyfile(ROOT / "www" / rel, out)
            write()
        except (
            repo_guide_page.PageError,
            prototype_sources_page.PageError,
            subprocess.CalledProcessError,
            OSError,
            ValueError,
        ) as e:
            out.unlink(missing_ok=True)
            failed.append(f"Cannot fill {rel}: {e}")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?", type=int, default=8760, help="port on 127.0.0.1 (default %(default)s)")
    port = parser.parse_args().port
    failed = site_views.preview() + _fill_guide()
    built = [*site_views.VIEWS, *site_package.FILLED]
    if failed:
        print("\n".join(failed), file=sys.stderr)
        print(
            f"NOT SERVED: {len(failed)} of {len(built)} built files (pages that read them show an "
            f"error); fix the source and restart the preview",
            file=sys.stderr,
            flush=True,
        )
    else:
        print(f"built {len(built)} files and folders the site build takes: " + ", ".join(built), flush=True)
    print(build_times_last.place(build_times_last.PORTAL, build_times_last.PORTAL), flush=True)
    server = HTTPServer(("127.0.0.1", port), PortalHandler)
    print(f"HART portal → http://127.0.0.1:{port}/www/", flush=True)
    print(
        f"Archive → http://127.0.0.1:{port}/www/photos/index.html#historical (edits save to data/archive.json)",
        flush=True,
    )
    print("(Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
