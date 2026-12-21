from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

from hartlib.core import fingerprint
from hartlib.core.paths import cache_dir


# why: one cache file per check, named by a hash of the Python version, this file and the rule parts, so a changed rule starts empty
class ScanCache:
    def __init__(self, name: str, *rule_parts: Path | str, folder: Path | None = None) -> None:
        self.store = fingerprint.Cache(folder or cache_dir(f"scan-{name}"))
        self.name = fingerprint.key(sys.version, Path(__file__), *rule_parts)
        try:
            loaded = json.loads(self.store.get(self.name) or "{}")
        except ValueError:
            loaded = {}
        self.entries: dict[str, dict] = loaded if isinstance(loaded, dict) else {}
        self.used: dict[str, dict] = {}
        self.loaded = len(self.entries)

    def compute(self, key: str, make: Callable[[], dict], need: tuple[str, ...] = ()) -> dict:
        hit = self.entries.get(key)
        if not isinstance(hit, dict) or any(k not in hit for k in need):
            hit = make()
        self.used[key] = hit
        return hit

    def save(self) -> None:
        if self.used != self.entries:
            self.store.put(self.name, json.dumps(self.used, separators=(",", ":")).encode())
            self.store.prune(14)
