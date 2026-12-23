from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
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
ALBUM = "progress"
CREDIT = "HART layout photos"
SUFFIXES = {".jpg", ".jpeg", ".heic", ".png"}
EXIF_IFD, DATE_ORIGINAL, DATE_TIME, MODEL = 0x8769, 36867, 306, 272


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


def read_draft(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def insert_items(gallery: dict, photos: list[dict], srcs: dict[str, str]) -> None:
    items = gallery["items"]
    taken = {i.get("id") for i in items}
    for p in sorted(photos, key=lambda p: p["date"]):
        base = f"{ALBUM}-{slug(p['title'])}"
        uid, n = base, 2
        while uid in taken:
            uid, n = f"{base}-{n}", n + 1
        taken.add(uid)
        item = {"id": uid, "album": ALBUM, "src": srcs[p["file"]], "title": p["title"], "caption": p["caption"]}
        item |= {"date": p["date"], "credit": CREDIT}
        at = len(items)
        album = [k for k, i in enumerate(items) if i["album"] == ALBUM]
        if album:
            before = [k for k in album if str(items[k].get("date") or "") <= p["date"]]
            at = (before[-1] if before else album[0] - 1) + 1
        items.insert(at, item)
    for a in gallery["albums"]:
        a["count"] = sum(1 for i in items if i["album"] == a["id"])


def add(path: Path, folder: Path = INCOMING, photos_dir: Path = PHOTOS, gallery_path: Path = GALLERY) -> list[str]:
    photos = read_draft(path)
    gallery = json.loads(gallery_path.read_text(encoding="utf-8"))
    srcs, sources, done = {}, [], []
    today = date.today().isoformat()
    with tempfile.TemporaryDirectory() as tmp:
        for p in photos:
            src = folder / p["file"]
            jpeg = as_jpeg(src, Path(tmp))
            dest = photos_dir / f"{src.stem}.jpg"
            _day, model = exif_facts(jpeg)
            srcs[p["file"]] = f"../media/{photos_dir.name}/{dest.name}"
            camera = f" ({model})" if model else ""
            sources.append(f"{dest.name} <- media/incoming {src.name}{camera} | captured {p['date']} | added {today}")
            done.append((jpeg, dest, src))
        insert_items(gallery, photos, srcs)
        for jpeg, dest, _src in done:
            shutil.copy2(jpeg, dest)
    gallery_path.write_text(json.dumps(gallery, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (photos_dir / "SOURCES.txt").open("a", encoding="utf-8") as f:
        f.writelines(line + "\n" for line in sources)
    (folder / "added").mkdir(exist_ok=True)
    for _jpeg, _dest, src in done:
        src.rename(folder / "added" / src.name)
    return sources


def main(argv: list[str]) -> int:
    """`list [--draft FILE]` dates each incoming photo (writing a draft to fill in); `add DRAFT` adds the filled-in draft."""
    if argv[:1] == ["list"]:
        rows = draft()
        for r in rows:
            print(f"{r['file']}  {r['date'] or 'no date'}")
        if argv[1:2] == ["--draft"]:
            Path(argv[2]).write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        return 0
    if argv[:1] != ["add"] or len(argv) != 2:
        return sys.exit("usage: add_build_photos.py list [--draft FILE] | add FILE")
    lines = add(Path(argv[1]))
    print("\n".join(lines))
    print(f"added {len(lines)} photo(s) to {GALLERY.relative_to(ROOT)}; originals in media/incoming/added/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
