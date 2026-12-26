#!/usr/bin/env hart-python
"""The rulings check: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/pipeline", "factory/agent")
from ratchet_base import BaseError, resolve  # noqa: E402
from portal_inputs import ChangedFilesError, git_paths  # noqa: E402
import decisions_side  # noqa: E402
import git_cmd  # noqa: E402
import manifest_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REGISTRY = "wiki/rulings.toml"
ARCHIVE = "archive/rulings-withdrawn.toml"
CHECKS = "factory/pipeline/checks.toml"
KINDS = ("safety", "owner")
REQUIRED = ("id", "date", "kind", "text", "scope", "enforcer", "motive")
OPTIONAL = ("why", "adr", "gap", "mark")
WIDE = ("all", "session")
# why: R21 binds every agent in every folder; other owner rows name the folders they rule
ALL_OWNER = ("R21",)
WITHDRAWN_KEYS = ("id", "date", "withdrawn", "text", "why")
ID = re.compile(r"R[1-9]\d*")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ADR = re.compile(r"ADR-\d{3}")
MARK = re.compile(r"D[0-9]{4}-[0-9a-f]{4}")


class RulingsError(Exception):
    pass


def parse(data: bytes, where: str, *tables: str) -> list[list[dict]]:
    try:
        found = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        raise RulingsError(f"cannot read {where}: {err}") from err
    extra = set(found) - set(tables)
    if extra:
        raise RulingsError(f"{where}: unknown tables {sorted(extra)}; it holds {', '.join(tables)}")
    if not found.get(tables[0]):
        raise RulingsError(f"{where}: no [[{tables[0]}]] row")
    return [list(found.get(name, [])) for name in tables]


def current(root: Path, rel: str) -> bytes:
    try:
        return (root / rel).read_bytes()
    except OSError as err:
        raise RulingsError(f"cannot read {rel}: {err}") from err


def committed(root: Path, base: str, rel: str) -> bytes | None:
    # why: only a path the base's tree does not list is absent; one that is listed and cannot be read stops the check
    try:
        listed = git_paths(root, "ls-tree", base, "--", rel)
    except ChangedFilesError as err:
        raise RulingsError(f"cannot list {rel} at {base[:12]}: {err}") from err
    if not listed:
        return None
    data: bytes = git_cmd.git("cat-file", "blob", f"{base}:{rel}", cwd=root, error=RulingsError, binary=True)
    return data


def before(root: Path, base: str) -> tuple[bytes | None, list[dict], list[dict]]:
    registry, archive = committed(root, base, REGISTRY), committed(root, base, ARCHIVE)
    at = f"at {base[:12]}"
    # why: a base from before the move holds its withdrawn rows in the registry
    rows, gone = parse(registry, f"{REGISTRY} {at}", "ruling", "withdrawn") if registry is not None else ([], [])
    if archive is not None:
        gone = gone + parse(archive, f"{ARCHIVE} {at}", "withdrawn")[0]
    return registry, rows, gone


def schema(rows: list[dict], withdrawn: list[dict]) -> list[str]:
    out = []
    ids = [r.get("id") for r in rows] + [w.get("id") for w in withdrawn]
    out += [f"{i}: used more than once" for i, n in Counter(ids).items() if n > 1]
    marked = [r for r in rows + withdrawn if "mark" in r]
    out += [f"{r.get('id')}: mark is D0000-0000 in form" for r in marked if not MARK.fullmatch(str(r["mark"]))]
    for row in rows:
        rid = row.get("id", "?")
        out += [f"{rid}: no {k}" for k in REQUIRED if not row.get(k)]
        out += [f"{rid}: unknown key {k}" for k in sorted(set(row) - set(REQUIRED) - set(OPTIONAL))]
        if not ID.fullmatch(str(rid)):
            out.append(f"{rid}: an id is R and a number")
        if not DATE.fullmatch(str(row.get("date", ""))):
            out.append(f"{rid}: date is YYYY-MM-DD")
        if row.get("kind") not in KINDS:
            out.append(f"{rid}: kind is one of {', '.join(KINDS)}")
        if not isinstance(row.get("enforcer"), list):
            out.append(f"{rid}: enforcer is a list")
        elif "judgment" in row["enforcer"] and not row.get("why"):
            out.append(f"{rid}: a judgment enforcer needs why")
        if "adr" in row and not ADR.fullmatch(str(row["adr"])):
            out.append(f"{rid}: adr is ADR-NNN")
    for w in withdrawn:
        wid = w.get("id", "?")
        out += [f"withdrawn {wid}: no {k}" for k in WITHDRAWN_KEYS if not w.get(k)]
        if not DATE.fullmatch(str(w.get("withdrawn", ""))):
            out.append(f"withdrawn {wid}: withdrawn is the date, YYYY-MM-DD")
    return out


def globs(row: dict) -> list[str]:
    scope = row.get("scope")
    return [str(g) for g in scope] if isinstance(scope, list) else []


def scope_shape(row: dict) -> list[str]:
    rid, scope = row.get("id", "?"), row.get("scope")
    if scope == "all":
        wide = row.get("kind") == "safety" or rid in ALL_OWNER
        return [] if wide else [f'{rid}: scope "all" is for safety rows and {", ".join(ALL_OWNER)}; list its globs']
    if scope in WIDE:
        return []
    if isinstance(scope, list) and scope and all(isinstance(g, str) and g for g in scope):
        return []
    return [f'{rid}: scope is "all", "session" or a list of globs']


class Tracked:
    def __init__(self, root: Path) -> None:
        try:
            self.tracked = sorted(git_paths(root, "ls-files"))
            staged = git_paths(root, "ls-files", "-s")
        except ChangedFilesError as err:
            raise RulingsError(f"cannot read the tracked files: {err}") from err
        # why: a submodule is one gitlink in git ls-files; a glob such as external/sts-*/** names files inside it
        self.gitlinks = sorted(e.split("\t", 1)[1] for e in staged if e.startswith("160000 ") and "\t" in e)

    def hits(self, glob: str) -> list[str]:
        rx = manifest_base.glob_regex(glob)
        literal = re.split(r"[*?]", glob, maxsplit=1)[0]
        inside = [g for g in self.gitlinks if rx.fullmatch(f"{g}/x") or literal.startswith(f"{g}/")]
        return sorted({*(p for p in self.tracked if rx.fullmatch(p)), *inside})


def scopes(rows: list[dict], where: Tracked) -> list[str]:
    return [
        f"{row.get('id', '?')}: scope glob {glob} matches no tracked file"
        for row in rows
        for glob in globs(row)
        if not where.hits(glob)
    ]


def step_names(root: Path) -> set[str]:
    try:
        data = tomllib.loads((root / CHECKS).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise RulingsError(f"cannot read {CHECKS}: {err}") from err
    return {s.get("name") for s in data.get("step", [])}


def _read(root: Path, rel: str) -> str | None:
    try:
        return (root / rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def enforcer_problem(root: Path, enforcer: str, steps: set[str]) -> str | None:
    if enforcer == "judgment":
        return None
    kind, _, rest = enforcer.partition(":")
    if kind == "check":
        return None if rest in steps else f"no step {rest} in {CHECKS}"
    if kind == "tool":
        return None if rest and (root / rest).exists() else f"no file {rest}"
    if kind == "hook":
        rel, _, rule = rest.partition(":")
        text = _read(root, rel)
        if text is None or not rule:
            return f"no hook file {rel}" if text is None else f"{enforcer} names no rule"
        named = re.compile(rf"^(?:def\s+)?{re.escape(rule)}\s*[=(]", re.M)
        found = f'"{rule}"' in text or f"'{rule}'" in text or named.search(text)
        return None if found else f"no rule {rule!r} in {rel}"
    if kind == "test":
        rel, *names = rest.split("::")
        text = _read(root, rel)
        if text is None or not names:
            return f"no test file {rel}" if text is None else f"{enforcer} names no test"
        missing = [n for n in names if not re.search(rf"^\s*(?:class|def)\s+{re.escape(n)}\b", text, re.M)]
        return f"no {', '.join(missing)} in {rel}" if missing else None
    return f"unknown enforcer kind in {enforcer!r}"


def enforcers(root: Path, rows: list[dict]) -> list[str]:
    steps = step_names(root)
    out = []
    for row in rows:
        for e in row.get("enforcer") or []:
            problem = enforcer_problem(root, str(e), steps)
            if problem:
                out.append(f"{row.get('id')}: {problem}")
        adr = row.get("adr")
        if adr and not list((root / "wiki/decisions").glob(f"{adr}-*.md")):
            out.append(f"{row.get('id')}: no wiki/decisions/{adr}-*.md")
    return out


def judged(row: dict) -> bool:
    return all(e == "judgment" for e in row.get("enforcer") or ["judgment"])


def history(was: tuple[list[dict], list[dict]], now: tuple[list[dict], list[dict]]) -> list[str]:
    (old_rows, old_gone), (rows, gone) = was, now
    current = {r.get("id"): r for r in rows}
    withdrawn = {w.get("id"): w for w in gone}
    out = []
    for old in old_rows:
        rid = old.get("id")
        row = current.get(rid)
        if row is None and rid not in withdrawn:
            out.append(f"{rid}: removed; move it to {ARCHIVE} with the date")
        elif row is not None and judged(row) and not judged(old):
            out.append(f"{rid}: its enforcer became judgment; move it to {ARCHIVE} with the date")
    for old in old_gone:
        rid = old.get("id")
        if rid not in withdrawn:
            out.append(f"withdrawn {rid}: removed from {ARCHIVE}")
        elif withdrawn[rid] != old:
            out.append(f"withdrawn {rid}: changed in {ARCHIVE}")
    return out


def decided() -> list[str] | None:
    found: list[list[str]] = []
    for path in (decisions_side.answers_file(), decisions_side.picks_file()):
        try:
            lines = path.read_text(encoding="utf-8").split("\n")
            found.append([json.loads(line)["id"] for line in lines if line.strip()])
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise RulingsError(f"cannot read the decision records in {path.name}: {err!r}") from err
    return sum(found, []) if found else None


def eased(row: dict, old: dict) -> bool:
    fewer = len(row.get("enforcer") or []) < len(old.get("enforcer") or [])
    return fewer or judged(row) and not judged(old) or any(row.get(k) != old.get(k) for k in ("kind", "text", "scope"))


def marks(was: tuple[list[dict], list[dict]], now: tuple[list[dict], list[dict]]) -> list[str]:
    old, old_gone = ({r.get("id"): r for r in part} for part in was)
    changed = [r for r in now[0] if r.get("id") not in old or eased(r, old[r.get("id")])]
    changed += [w for w in now[1] if w.get("id") not in old_gone]
    pairs = [(r.get("id"), r.get("mark"), old.get(r.get("id"), {}).get("mark")) for r in changed]
    out = [f"{i}: needs a new mark, the id of the owner's decision" for i, m, before in pairs if not m or m == before]
    ids = decided() if pairs else None
    return out + [f"{i}: no decision {m} in the records" for i, m, _ in pairs if m and ids is not None and m not in ids]


def problems(root: Path, base: str) -> list[str]:
    return report(root, base)[0]


def report(root: Path, base: str) -> tuple[list[str], list[str]]:
    data = current(root, REGISTRY)
    rows, gone = parse(data, REGISTRY, "ruling")[0], parse(current(root, ARCHIVE), ARCHIVE, "withdrawn")[0]
    old_data, old_rows, old_gone = before(root, base)
    out = schema(rows, gone) + enforcers(root, rows) + history((old_rows, old_gone), (rows, gone))
    out += marks((old_rows, old_gone), (rows, gone)) + [p for row in rows for p in scope_shape(row)]
    # why: a PR that deletes or moves files can empty a scope glob; only a PR that edits the registry must fix it
    found = scopes(rows, Tracked(root))
    edited = (old_data or b"").splitlines() != data.splitlines()
    warned = [] if edited else found
    out += found if edited else []
    return out, warned


def main() -> int:
    try:
        base = resolve(ROOT)
    except BaseError as err:
        print(f"FAIL {err}")
        return 2
    try:
        found, warned = report(ROOT, base)
    except RulingsError as err:
        print(f"FAIL {err}")
        return 1
    for line in warned:
        print(f"WARN {line} (fails once a PR edits {REGISTRY})")
    for line in found:
        print(f"FAIL {line}")
    if not found:
        here = any(os.path.exists(p) for p in (decisions_side.answers_file(), decisions_side.picks_file()))
        note = "" if here else "; no decision records here, so the mark was not looked up"
        print(f"OK: {REGISTRY} and {ARCHIVE} are well formed and each enforcer exists (base {base[:12]}){note}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
