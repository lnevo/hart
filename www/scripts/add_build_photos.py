from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PIL import Image

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT as ROOT  # noqa: E402

INCOMING = ROOT / "media/incoming"
PHOTOS = ROOT / "media/photos-layout"
GALLERY = ROOT / "www/data/gallery.json"
TRASH = Path.home() / ".Trash"
ALBUM = "progress"
CREDIT = "HART layout photos"
SUFFIXES = {".jpg", ".jpeg", ".heic", ".png"}
EXIF_IFD, DATE_ORIGINAL, DATE_TIME, MODEL = 0x8769, 36867, 306, 272


@dataclass(frozen=True)
class Photo:
    file: str
    date: str
    title: str
    caption: str


def incoming(folder: Path = INCOMING) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES)


def as_jpeg(src: Path, work: Path) -> Path:
    if src.suffix.lower() in {".jpg", ".jpeg"}:
        return src
    out = work / f"{src.stem}.jpg"
    subprocess.run(["sips", "-s", "format", "jpeg", str(src), "--out", str(out)], check=True, capture_output=True)
    return out


def exif_facts(jpeg: Path) -> tuple[str, str]:
    with Image.open(jpeg) as im:
        exif = im.getexif()
    stamp = exif.get_ifd(EXIF_IFD).get(DATE_ORIGINAL) or exif.get(DATE_TIME) or ""
    day = stamp[:10].replace(":", "-") if re.match(r"\d{4}:\d\d:\d\d", stamp) else ""
    return day, str(exif.get(MODEL) or "").strip()


def draft(folder: Path = INCOMING) -> list[dict]:
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for src in incoming(folder):
            day, _model = exif_facts(as_jpeg(src, Path(tmp)))
            rows.append({"file": src.name, "date": day, "title": "", "caption": ""})
    return rows


def read_draft(path: Path, folder: Path = INCOMING) -> list[Photo]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    photos, bad = [], []
    for row in rows:
        p = Photo(**{k: str(row.get(k) or "").strip() for k in ("file", "date", "title", "caption")})
        if not (folder / p.file).is_file():
            bad.append(f"{p.file}: not in {folder}")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", p.date):
            bad.append(f"{p.file}: date must be YYYY-MM-DD")
        if not p.title or not p.caption:
            bad.append(f"{p.file}: needs a title and a caption")
        photos.append(p)
    if bad:
        raise ValueError("\n".join(bad))
    return photos


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def insert_items(gallery: dict, photos: list[Photo], srcs: dict[str, str]) -> None:
    items = gallery["items"]
    taken = {i.get("id") for i in items}
    for p in sorted(photos, key=lambda p: p.date):
        base = f"{ALBUM}-{slug(p.title)}"
        uid, n = base, 2
        while uid in taken:
            uid, n = f"{base}-{n}", n + 1
        taken.add(uid)
        item = {"id": uid, "album": ALBUM, "src": srcs[p.file], "title": p.title, "caption": p.caption}
        item |= {"date": p.date, "credit": CREDIT}
        if any(i["src"] == item["src"] for i in items):
            raise ValueError(f"{p.file}: {item['src']} is already in the gallery")
        at = len(items)
        album = [k for k, i in enumerate(items) if i["album"] == ALBUM]
        if album:
            before = [k for k in album if i_date(items[k]) <= p.date]
            at = (before[-1] if before else album[0] - 1) + 1
        items.insert(at, item)
    for a in gallery["albums"]:
        a["count"] = sum(1 for i in items if i["album"] == a["id"])


def i_date(item: dict) -> str:
    return str(item.get("date") or "")


def to_trash(src: Path, trash: Path) -> Path:
    dest, n = trash / src.name, 2
    while dest.exists():
        dest, n = trash / f"{src.stem} {n}{src.suffix}", n + 1
    src.rename(dest)
    return dest


def add(
    path: Path,
    folder: Path = INCOMING,
    photos_dir: Path = PHOTOS,
    gallery_path: Path = GALLERY,
    trash: Path = TRASH,
) -> list[str]:
    photos = read_draft(path, folder)
    gallery = json.loads(gallery_path.read_text(encoding="utf-8"))
    srcs, sources, done = {}, [], []
    today = date.today().isoformat()
    with tempfile.TemporaryDirectory() as tmp:
        for p in photos:
            src = folder / p.file
            jpeg = as_jpeg(src, Path(tmp))
            dest = photos_dir / f"{src.stem}.jpg"
            if dest.exists() and dest.read_bytes() != jpeg.read_bytes():
                raise ValueError(f"{dest.name}: a different photo of that name is already in {photos_dir}")
            _day, model = exif_facts(jpeg)
            srcs[p.file] = f"../media/{photos_dir.name}/{dest.name}"
            camera = f" ({model})" if model else ""
            sources.append(f"{dest.name} <- media/incoming {src.name}{camera} | captured {p.date} | added {today}")
            done.append((jpeg, dest, src))
        insert_items(gallery, photos, srcs)
        for jpeg, dest, _src in done:
            shutil.copy2(jpeg, dest)
    gallery_path.write_text(json.dumps(gallery, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (photos_dir / "SOURCES.txt").open("a", encoding="utf-8") as f:
        f.writelines(line + "\n" for line in sources)
    for _jpeg, _dest, src in done:
        to_trash(src, trash)
    return sources


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Add the photos in media/incoming to the build timeline (www/data/gallery.json, album progress).",
        epilog="list --draft FILE dates each photo from its EXIF and writes a draft; fill in title and caption (and fix "
        "a date if needed), then add FILE copies each photo to media/photos-layout as <stem>.jpg (HEIC through sips), "
        "logs it in SOURCES.txt, inserts it in date order, recounts the album and sends the original in "
        "media/incoming to the Trash.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="date each incoming photo")
    ls.add_argument("--draft", type=Path, help="write a draft to fill in")
    ad = sub.add_parser("add", help="add the photos a filled-in draft names")
    ad.add_argument("draft", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "list":
        rows = draft()
        for r in rows:
            print(f"{r['file']}  {r['date'] or 'no date'}")
        if args.draft:
            args.draft.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
            print(f"draft: {args.draft} (fill in title and caption, then: add {args.draft})")
        return 0
    try:
        lines = add(args.draft)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("\n".join(lines))
    print(f"added {len(lines)} photo(s) to {GALLERY.relative_to(ROOT)}; originals sent to the Trash")
    return 0


if __name__ == "__main__":
    sys.exit(main())
