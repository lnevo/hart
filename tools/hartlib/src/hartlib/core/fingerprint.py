from __future__ import annotations

import hashlib
import time
from pathlib import Path

from .files import write_atomic
from .paths import cache_dir

Part = bytes | str | Path


def key(*parts: Part, crlf_as_lf: bool = False) -> str:
    h = hashlib.sha256()
    for part in parts:
        if isinstance(part, Path):
            data = part.read_bytes()
            if crlf_as_lf:
                data = data.replace(b"\r\n", b"\n")
            tag = b"f"
        elif isinstance(part, str):
            data, tag = part.encode("utf-8"), b"s"
        else:
            data, tag = bytes(part), b"b"
        h.update(tag + str(len(data)).encode() + b":" + data)
    return h.hexdigest()


class Cache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, k: str) -> Path:
        return self.folder / k

    def get(self, k: str) -> bytes | None:
        try:
            return self.path(k).read_bytes()
        except OSError:
            return None

    def put(self, k: str, data: bytes) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.path(k)
        write_atomic(target, data)
        return target

    def prune(self, max_age_days: float, now: float | None = None) -> int:
        if not self.folder.is_dir():
            return 0
        cutoff = (time.time() if now is None else now) - max_age_days * 86400
        gone = 0
        for entry in self.folder.iterdir():
            try:
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink()
                    gone += 1
            except OSError:
                continue
        return gone


def cache(name: str, root: Path | None = None) -> Cache:
    return Cache(cache_dir(name, root))


def read_stamp(path: Path | str) -> list[str]:
    out: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line.split()[0])
    return out


def write_stamp(path: Path | str, hashes: list[str], header: str = "") -> None:
    lines = [f"# {h}".rstrip() for h in header.splitlines()] + list(hashes)
    write_atomic(Path(path), "\n".join(lines) + "\n")
