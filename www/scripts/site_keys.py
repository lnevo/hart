# why: cache keys and the manifest for the incremental site build (JOB 32)

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

KEY_VERSION = "1"


def _bytes(value: bytes | Path) -> bytes:
    return value if isinstance(value, bytes) else value.read_bytes()


def output_key(inputs: Mapping[str, bytes | Path], code: Iterable[Path] = (), settings: str = "") -> str:
    # why: inputs are named, so the same bytes under another name is another key; a missing input file raises (a build
    # why: that cannot read its input must not be given a key that looks like a reusable one)
    h = hashlib.sha256(f"site-key|{KEY_VERSION}|{settings}|".encode())
    for name in sorted(inputs):
        data = _bytes(inputs[name])
        h.update(f"|in:{name}:{len(data)}|".encode())
        h.update(data)
    for path in sorted(code, key=lambda p: p.name):
        h.update(f"|code:{path.name}|".encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def _file_hash(path: Path) -> tuple[int, str]:
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


class Manifest:
    # why: {output path: [key, size, sha256 of the output]}, kept in one JSON file; an output is reused only when the
    # why: key matches and the file on disk is what was recorded, so a file changed behind the cache is rebuilt; a
    # why: manifest that is missing, unreadable or from another KEY_VERSION is empty (the build makes everything)

    def __init__(self, path: Path) -> None:
        self.path = path
        self.rows: dict[str, list] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") == KEY_VERSION and isinstance(data.get("outputs"), dict):
                self.rows = {k: v for k, v in data["outputs"].items() if isinstance(v, list) and len(v) == 3}
        except (OSError, ValueError, AttributeError):
            self.rows = {}

    def reusable(self, output: str, key: str, file: Path) -> bool:
        row = self.rows.get(output)
        if row is None or row[0] != key:
            return False
        try:
            return _file_hash(file) == (row[1], row[2])
        except OSError:
            return False

    def record(self, output: str, key: str, file: Path) -> None:
        size, digest = _file_hash(file)
        self.rows[output] = [key, size, digest]

    def forget(self, outputs: Iterable[str]) -> None:
        for name in outputs:
            self.rows.pop(name, None)

    def save(self) -> None:
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps({"version": KEY_VERSION, "outputs": self.rows}, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
