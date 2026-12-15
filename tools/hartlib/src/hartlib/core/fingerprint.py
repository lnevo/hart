"""Fingerprints: one sha256 key for any inputs, a local content-addressed cache, and the committed sha256 list.

Rule (wiki/rulings.toml): a fingerprint is committed only when it proves a published output matches its inputs,
and is replaced only on republish. Every other fingerprint is a local speed cache under .cache/hart/<name>/; a miss
runs the real step and never fails a check.

fingerprint.key(b"x", Path("a.xml"), "text")   # sha256 hex over all parts
store = fingerprint.cache("portal_photos")     # Cache under core.paths.cache_dir
store.get(k); store.put(k, data); store.prune(30)
fingerprint.read_stamp(path); fingerprint.write_stamp(path, hashes, header)
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from .files import write_atomic
from .paths import cache_dir

Part = bytes | str | Path


def key(*parts: Part, crlf_as_lf: bool = False) -> str:
    """sha256 hex over the parts, each framed by its type and length so ("ab", "c") and ("a", "bc") differ.
    bytes are hashed as given, str as UTF-8, a Path as its file contents (CRLF read as LF only when ``crlf_as_lf``)."""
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
    """A content-addressed store in one folder. Safe to delete: a miss means run the real step."""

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
        """Delete entries not modified for ``max_age_days``; return how many went."""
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
    """The cache ``name`` under core.paths.cache_dir (.cache/hart/<name>/ unless HART_CACHE_DIR is set)."""
    return Cache(cache_dir(name, root))


def read_stamp(path: Path | str) -> list[str]:
    """The hashes of a committed sha256-list file: one per line, ``#`` comment and blank lines skipped.
    A line may carry text after the hash; only the first word is kept."""
    out: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line.split()[0])
    return out


def write_stamp(path: Path | str, hashes: list[str], header: str = "") -> None:
    """Write a committed sha256-list file: ``header`` lines as ``#`` comments, then one hash per line."""
    lines = [f"# {h}".rstrip() for h in header.splitlines()] + list(hashes)
    write_atomic(Path(path), "\n".join(lines) + "\n")
