"""Retired keys are never given again (ADR-039 decision 4; docs/data/README.md, Retiring a key)."""

from __future__ import annotations

import csv
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import paths, root  # noqa: E402

root.use("tools/ops", "tools/audit")
import check_data as C  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = paths.REPO_ROOT
RETIRED = "docs/data/retired_keys.csv"
ENTITIES = "docs/data/entities.csv"
PAIR_SUFFIXES = ("_field", "_generated")
BRACKETS = re.compile(r"\([^)]*\)")
KeyGroups = list[tuple[str, list[str]]]


@dataclass(frozen=True)
class Master:
    sidecar: str
    kinds: tuple[str, ...]
    key_cells: tuple[str, ...]


def _sidecar_of(master: str, root: Path) -> str | None:
    p = Path(master)
    if not p.name.endswith(".csv"):
        return None
    stem = p.name[: -len(".csv")]
    for base in (stem, *(stem[: -len(s)] for s in PAIR_SUFFIXES if stem.endswith(s))):
        side = p.parent / f"{base}{C.SUFFIX}"
        if (root / side).is_file():
            return side.as_posix()
    return None


def read_masters(root: Path = ROOT) -> dict[str, Master]:
    found: dict[str, list[tuple[str, str]]] = {}
    with (root / ENTITIES).open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            first = re.split(r"[\s;]", row["master"].strip(), maxsplit=1)[0]
            side = _sidecar_of(first, root)
            if side and first != RETIRED:
                found.setdefault(side, []).append((row["kind"], row["key"]))
    return {s: Master(s, tuple(k for k, _ in kinds), tuple(c for _, c in kinds)) for s, kinds in found.items()}


def key_columns(key_cells: tuple[str, ...], spec: list[dict[str, str]]) -> KeyGroups:
    names = [r["column"] for r in spec]
    for cell in key_cells:
        parts = [p.strip() for p in BRACKETS.sub("", cell).split("+")]
        if all(p in names for p in parts):
            return [("yes", parts)]
    return list(C._key_groups(spec).items())


def keys_of(rows: list[dict[str, str]], groups: KeyGroups, names: list[str]) -> set[str]:
    out = set()
    for cell, cols in groups:
        cond = C.parse_condition(cell, names, ",".join(cols))
        out |= {"/".join(r[c] for c in cols) for r in rows if C._holds(cond, r) and any(r[c] for c in cols)}
    return out


def master_keys(checker: C.Checker, sidecar: Path, key_cells: tuple[str, ...]) -> set[str]:
    _, head, rows, _ = checker.master(sidecar)
    return keys_of(rows, key_columns(key_cells, C.read_sidecar(sidecar)), head)


def read_retired(root: Path = ROOT) -> list[dict[str, str]]:
    with (root / RETIRED).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def live_problems(root: Path = ROOT, checker: C.Checker | None = None) -> list[str]:
    checker = checker or C.Checker()
    by_kind = {k: m for m in read_masters(root).values() for k in m.kinds}
    held: dict[str, set[str]] = {}
    problems = []
    for line, row in enumerate(read_retired(root), 2):
        m = by_kind.get(row["kind"])
        if m is None:
            problems.append(f"{RETIRED} line {line}: kind {row['kind']!r} has no master with a sidecar")
            continue
        if m.sidecar not in held:
            held[m.sidecar] = master_keys(checker, root / m.sidecar, m.key_cells)
        if row["old_key"] in held[m.sidecar]:
            problems.append(
                f"{RETIRED} line {line}: {row['kind']} key {row['old_key']!r} is retired, but the master of "
                f"{m.sidecar} holds it"
            )
    return problems


def _base_keys(
    tmp: Path, side: str, files: list[str], texts: dict[str, str | None], key_cells: tuple[str, ...]
) -> set[str]:
    for p in (side, *files):
        (tmp / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp / p).write_text(texts[p] or "", encoding="utf-8")
    _, head, rows, _ = C.Checker().master(tmp / side)
    groups = key_columns(key_cells, C.read_sidecar(tmp / side))
    return keys_of(rows, groups, head)


def history_problems(root: Path = ROOT) -> tuple[list[str], str]:
    try:
        base = ratchet_base.resolve(root)
        masters = read_masters(root)
        files = {s: [f.relative_to(root).as_posix() for f in C.master_files(root / s)] for s in masters}
        changed = set(ratchet_base.changed(root, base, *(p for s, fs in files.items() for p in (s, *fs))))
        todo = [s for s in masters if changed & {s, *files[s]}]
        texts = ratchet_base.texts(root, base, (p for s in todo for p in (s, *files[s])))
    except ratchet_base.BaseError as exc:
        return [], f"history check skipped ({exc})"
    retired: dict[str, set[str]] = {}
    for row in read_retired(root):
        retired.setdefault(row["kind"], set()).add(row["old_key"])
    problems = []
    now = C.Checker()
    with tempfile.TemporaryDirectory() as tmp:
        for side in todo:
            if any(texts.get(p) is None for p in (side, *files[side])):
                continue
            m = masters[side]
            try:
                was = _base_keys(Path(tmp), side, files[side], texts, m.key_cells)
            except C.DataError:
                continue
            gone = was - master_keys(now, root / side, m.key_cells)
            gone -= set().union(*(retired.get(k, set()) for k in m.kinds))
            problems += [
                f"{files[side][0]}: key {key!r} was there at {base[:12]} and is gone; add a {RETIRED} row "
                f"(kind {m.kinds[0]!r}, old_key {key!r}) so it is not given again"
                for key in sorted(gone)
            ]
    return problems, f"history checked against {base[:12]}, {len(todo)} changed master(s)"
