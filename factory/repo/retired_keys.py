"""Retired keys are never given again (ADR-039 decision 4; factory/data/README.md, Retiring a key)."""

from __future__ import annotations

import csv
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402
from hartlib.core import paths  # noqa: E402

root.use("factory/repo", "factory/audit")
import check_data as C  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = paths.REPO_ROOT
RETIRED = "factory/data/retired_keys.csv"
ENTITIES = "factory/data/entities.csv"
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


def shapes(side: str) -> tuple[list[str], list[str]]:
    p = Path(side)
    base = (p.parent / p.name[: -len(C.SUFFIX)]).as_posix()
    return [f"{base}.csv"], [f"{base}_{s}.csv" for s in C.PAIR]


def _base_files(side: str, texts: dict[str, str | None]) -> list[str] | None:
    for files in shapes(side):
        if all(texts.get(p) is not None for p in files):
            return files
    return None


def _base_keys(tmp: Path, side: str, files: list[str], texts: dict[str, str | None], root: Path, m: Master) -> set[str]:
    side_text = texts.get(side)
    if side_text is None:
        side_text = (root / side).read_text(encoding="utf-8")
    for p, text in ((side, side_text), *((f, texts[f] or "") for f in files)):
        (tmp / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp / p).write_text(text, encoding="utf-8")
    _, head, rows, _ = C.Checker().master(tmp / side)
    return keys_of(rows, key_columns(m.key_cells, C.read_sidecar(tmp / side)), head)


def _by_key(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {(r["kind"], r["old_key"]): r for r in rows}


def register_problems(
    was: list[dict[str, str]], now: list[dict[str, str]], held: dict[str, set[str]], base: str
) -> list[str]:
    rows = _by_key(now)
    problems = []
    for (kind, old), row in _by_key(was).items():
        new = row["new_key"]
        if (kind, old) in rows:
            if rows[(kind, old)]["new_key"] != new:
                problems.append(
                    f"{RETIRED}: {kind} {old!r} had new_key {new!r} at {base[:12]}; a row's new_key does not change"
                )
            continue
        keys = held.get(kind, set())
        if not (new and old in keys and new not in keys and (kind, new) in rows):
            problems.append(
                f"{RETIRED}: the {kind} row for {old!r} was there at {base[:12]} and is gone; a row goes only when "
                f"the key comes back to its record (new_key {new!r}) and a row retires that new_key"
            )
    return problems


def history_problems(root: Path = ROOT) -> tuple[list[str], str]:
    try:
        base = ratchet_base.resolve(root)
        masters = read_masters(root)
        files = {s: [f.relative_to(root).as_posix() for f in C.master_files(root / s)] for s in masters}
        either = {s: [p for fs in shapes(s) for p in fs] for s in masters}
        changed = set(ratchet_base.changed(root, base, RETIRED, *(p for s in masters for p in (s, *either[s]))))
        todo = [s for s in masters if changed & {s, *either[s]}]
        # why: a master or the register moved since the base is read at its old path, so a move is checked too
        moved = ratchet_base.sources(root, base)
        wanted = [RETIRED, *(p for s in todo for p in (s, *either[s]))]
        got = ratchet_base.texts(root, base, [moved.get(p, p) for p in wanted])
        texts = {p: got[moved.get(p, p)] for p in wanted}
    except ratchet_base.BaseError as exc:
        # why: only a tree with no git at all may skip; a bad CHECK_BASE or a git failure must not pass green
        if os.environ.get("CHECK_BASE") or (root / ".git").exists():
            raise
        return [], f"history check skipped ({exc})"
    now_rows = read_retired(root)
    retired: dict[str, set[str]] = {}
    for row in now_rows:
        retired.setdefault(row["kind"], set()).add(row["old_key"])
    problems: list[str] = []
    skipped: list[str] = []
    held: dict[str, set[str]] = {}
    now = C.Checker()
    with tempfile.TemporaryDirectory() as tmp:
        for n, side in enumerate(todo):
            m = masters[side]
            keys = master_keys(now, root / side, m.key_cells)
            held.update(dict.fromkeys(m.kinds, keys))
            was_files = _base_files(side, texts)
            if was_files is None:
                if any(texts.get(p) is not None for p in either[side]):
                    skipped.append(f"{side} (only part of a pair at the base)")
                continue  # why: with no master file at the base the master is new
            try:
                was = _base_keys(Path(tmp) / str(n), side, was_files, texts, root, m)
            except C.DataError as exc:
                skipped.append(f"{side} (the base copy does not read: {exc})")
                continue
            gone = was - keys - set().union(*(retired.get(k, set()) for k in m.kinds))
            problems += [
                f"{files[side][0]}: key {key!r} was there at {base[:12]} and is gone; add a {RETIRED} row "
                f"(kind {m.kinds[0]!r}, old_key {key!r}) so it is not given again"
                for key in sorted(gone)
            ]
    if RETIRED in changed:
        was_rows = list(csv.DictReader((texts.get(RETIRED) or "").splitlines()))
        by_kind = {k: m for m in masters.values() for k in m.kinds}
        for kind in ({r["kind"] for r in was_rows} - set(held)) & set(by_kind):
            held[kind] = master_keys(now, root / by_kind[kind].sidecar, by_kind[kind].key_cells)
        problems += register_problems(was_rows, now_rows, held, base)
    note = f"history checked against {base[:12]}, {len(todo)} changed master(s)"
    if skipped:
        note += f"; {len(skipped)} not checked: " + "; ".join(skipped)
    return problems, note
