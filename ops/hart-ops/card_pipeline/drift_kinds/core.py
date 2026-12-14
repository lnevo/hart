"""make drift, the part every kind shares (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

# why: car_repo first, it puts tools/hartlib/src on sys.path and sets HART_CAR_CARDS_ROOT for the modules below
from car_repo import HART_ROOT

from car_compare import id_drift
from car_fields import field_diffs

# why: the report says where a snapshot copy comes from, so its drift can be traced to its writer
COPY_NOTES = {
    "ops/hart-ops/data/OperationsCarRoster.xml": (
        "written from the merged roster by bin/cars publish (export_operations_roster.py)"
    ),
}
Found = tuple[dict[str, dict[str, str]], list[str]]
# why: make drift LIVE=1 points copies at files fetched from the hosts (live.py); each kind reads its copy paths through copy_path
REDIRECTS: dict[Path, Path] = {}


@dataclass
class Side:
    kind: str
    name: str
    path: str
    compared: bool = True
    note: str = ""
    count: int = 0
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    mismatches: list[dict[str, str]] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)

    @property
    def drift(self) -> int:
        return len(self.missing) + len(self.extra) + len(self.mismatches) + len(self.duplicates)


@dataclass(frozen=True)
class Kind:
    name: str
    sides: Callable[[], list[Side]]


def rel(path: Path) -> str:
    try:
        return path.relative_to(HART_ROOT).as_posix()
    except ValueError:
        return str(path)


def compare(
    kind: str,
    name: str,
    path: Path,
    expected: Mapping[str, Mapping[str, str]],
    found: Found | None,
    fields: Mapping[str, str],
    master_ids: set[str] | None = None,
    blank_is_value: bool = False,
) -> Side:
    side = Side(kind, name, rel(path), note=COPY_NOTES.get(rel(path), ""))
    if found is None:
        side.compared = False
        side.note = "file is missing"
        return side
    tool, side.duplicates = found
    ids = set(expected) if master_ids is None else master_ids
    side.count = len(tool) + len(side.duplicates)
    side.missing, side.extra = id_drift(ids, set(), set(tool))
    side.mismatches = [d._asdict() for d in field_diffs(expected, tool, fields, blank_is_value)]
    return side


def attrs_by_id(path: Path, tag: str) -> Found | None:
    if not path.is_file():
        return None
    out: dict[str, dict[str, str]] = {}
    duplicates = []
    for element in ET.parse(path).getroot().iter(tag):
        key = element.get("id", "")
        if key in out or not key:
            duplicates.append(key or "(no id)")
        out.setdefault(key, dict(element.attrib))
    out.pop("", None)
    return out, sorted(duplicates)


def copy_path(path: Path) -> Path:
    return REDIRECTS.get(path, path)


@contextmanager
def redirected(paths: Mapping[Path, Path]) -> Iterator[None]:
    REDIRECTS.update(paths)
    try:
        yield
    finally:
        for path in paths:
            REDIRECTS.pop(path, None)
