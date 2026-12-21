"""A per-file result cache for the whole-repo scan checks (check_habits, check_boundaries).

    cache = ScanCache("habits", Path(__file__))
    value = cache.get(key) ; cache.put(key, value) ; cache.save()

An entry is a JSON value under a key the caller builds from the file's content (hartlib.core.fingerprint.key). The cache
file is named by a hash of the rule parts (the check's own source, the Python version), so a changed rule starts from
nothing. It lives under the build cache dir (HART_CACHE_DIR honoured). save() keeps only the keys used in this run and
drops cache files unused for 14 days.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from hartlib.core import fingerprint
from hartlib.core.paths import cache_dir

MAX_AGE_DAYS = 14


class ScanCache:
    def __init__(self, name: str, *rule_parts: Path | str, folder: Path | None = None) -> None:
        self.store = fingerprint.Cache(folder or cache_dir(f"scan-{name}"))
        self.name = fingerprint.key(sys.version, *rule_parts)
        self.entries: dict[str, object] = {}
        self.used: dict[str, object] = {}
        raw = self.store.get(self.name)
        try:
            loaded = json.loads(raw) if raw else {}
        except ValueError:
            loaded = {}
        if isinstance(loaded, dict):
            self.entries = loaded
        self.loaded = len(self.entries)

    def get(self, key: str) -> object | None:
        if key in self.entries:
            self.used[key] = self.entries[key]
            return self.entries[key]
        return None

    def put(self, key: str, value: object) -> None:
        self.entries[key] = value
        self.used[key] = value

    def save(self) -> None:
        try:
            if set(self.used) == set(self.entries) and self.loaded == len(self.used):
                os.utime(self.store.path(self.name))  # in use: keep it out of the age prune
                return
            self.store.put(self.name, json.dumps(self.used, separators=(",", ":")).encode())
            self.store.prune(MAX_AGE_DAYS)
        except OSError:
            return
