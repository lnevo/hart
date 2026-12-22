# why: what the head and provenance stages read from a page's text, kept by the text's hash (JOB 32 step 2)
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path

VERSION = "1"


class FactStore:
    # why: {sha256 of a page's text: its facts}, saved beside the photo cache. The file holds the code key of the parsers
    # why: that made the facts, so an edit to them (or VERSION) drops every entry; a missing or unreadable file is empty,
    # why: (reuse=False, the --full build, reads none of them), and save() keeps only the entries this run used, so deleted pages do not pile up
    def __init__(self, path: Path | None, code: bytes, reuse: bool = True) -> None:
        self.path = path
        self.key = hashlib.sha256(VERSION.encode() + code).hexdigest()
        self.rows: dict[str, list] = {}
        self.used: dict[str, list] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path else {}
            if reuse and data.get("code") == self.key and isinstance(data.get("facts"), dict):
                self.rows = data["facts"]
        except (OSError, ValueError, AttributeError):
            self.rows = {}

    def get(self, text: str, compute: Callable[[str], list]) -> list:
        digest = hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()
        if digest not in self.used:
            row = self.rows.get(digest)
            self.used[digest] = row if isinstance(row, list) else compute(text)
        return self.used[digest]

    def save(self) -> None:
        if self.path is None or self.used == self.rows:
            return
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps({"code": self.key, "facts": self.used}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass
        finally:
            tmp.unlink(missing_ok=True)
