#!/usr/bin/env hart-python
"""The rulings check: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/pipeline")
from ratchet_base import BaseError, resolve, texts  # noqa: E402
from portal_inputs import ChangedFilesError, git_paths  # noqa: E402
import domains  # noqa: E402
import manifest_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REGISTRY = "wiki/rulings.toml"
CHECKS = "factory/pipeline/checks.toml"
KINDS = ("safety", "owner")
REQUIRED = ("id", "date", "kind", "text", "scope", "enforcer", "motive")
OPTIONAL = ("why", "adr", "gap", "superseded_by", "state", "carried_by")
DOMAINS = "factory/pipeline/map/domains.toml"
WIDE = ("all", "session")
# why: R21 binds every agent in every folder; other owner rows name the folders they rule
ALL_OWNER = ("R21",)
DORMANT = "dormant"
WITHDRAWN_KEYS = ("id", "date", "withdrawn", "text", "why")
ID = re.compile(r"R[1-9]\d*")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ADR = re.compile(r"ADR-\d{3}")
CITE = re.compile(r"(?<![\w-])R[1-9]\d*(?!\w)")


class RulingsError(Exception):
    pass


def parse(text: str, where: str) -> tuple[list[dict], list[dict]]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise RulingsError(f"{where}: {err}") from err
    extra = set(data) - {"ruling", "withdrawn"}
    if extra:
        raise RulingsError(f"{where}: unknown tables {sorted(extra)}")
    return list(data.get("ruling", [])), list(data.get("withdrawn", []))


def schema(rows: list[dict], withdrawn: list[dict]) -> list[str]:
    out = []
    ids = [r.get("id") for r in rows] + [w.get("id") for w in withdrawn]
    out += [f"{i}: used more than once" for i, n in Counter(ids).items() if n > 1]
    live = {r.get("id") for r in rows}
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
        sup = row.get("superseded_by")
        if sup is not None and (sup not in live or sup == rid):
            out.append(f"{rid}: superseded_by {sup} is no other ruling")
    for w in withdrawn:
        wid = w.get("id", "?")
        out += [f"withdrawn {wid}: no {k}" for k in WITHDRAWN_KEYS if not w.get(k)]
        if not DATE.fullmatch(str(w.get("withdrawn", ""))):
            out.append(f"withdrawn {wid}: withdrawn is the date, YYYY-MM-DD")
    return out


def globs(row: dict) -> list[str]:
    scope = row.get("scope")
    return [str(g) for g in scope] if isinstance(scope, list) else []


def active(row: dict) -> bool:
    return row.get("state") != DORMANT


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


def dormancy(root: Path, row: dict) -> list[str]:
    rid, state, carried = row.get("id", "?"), row.get("state"), row.get("carried_by")
    out = []
    if state is not None and state != DORMANT:
        out.append(f'{rid}: state is "{DORMANT}" or left out')
    if carried is not None and not (isinstance(carried, list) and carried and all(isinstance(c, str) for c in carried)):
        return [*out, f"{rid}: carried_by is a list of repo paths"]
    if state == DORMANT and judged(row) and not carried:
        out.append(f"{rid}: dormant needs an enforcer that stops the act or a carried_by file; it has neither")
    for rel in carried or []:
        text = _read(root, rel)
        if text is None:
            out.append(f"{rid}: carried_by {rel} is no file")
        elif rid not in CITE.findall(text):
            out.append(f"{rid}: carried_by {rel} does not name {rid}")
    return out


class Domains:
    def __init__(self, root: Path) -> None:
        try:
            self.manifest = domains.load(root / DOMAINS)
            self.tracked = sorted(git_paths(root, "ls-files"))
            staged = git_paths(root, "ls-files", "-s")
        except (domains.DomainsError, ChangedFilesError) as err:
            raise RulingsError(f"cannot read the domains: {err}") from err
        # why: a submodule is one gitlink in git ls-files; a glob such as external/sts-*/** names files inside it
        self.gitlinks = sorted(e.split("\t", 1)[1] for e in staged if e.startswith("160000 ") and "\t" in e)
        self._owner: dict[str, str] = {}

    def owner(self, path: str) -> str:
        if path not in self._owner:
            self._owner[path] = self.manifest.owner(path) or "?"
        return self._owner[path]

    def hits(self, glob: str) -> list[str]:
        rx = manifest_base.glob_regex(glob)
        literal = re.split(r"[*?]", glob, maxsplit=1)[0]
        inside = [g for g in self.gitlinks if rx.fullmatch(f"{g}/x") or literal.startswith(f"{g}/")]
        return sorted({*(p for p in self.tracked if rx.fullmatch(p)), *inside})

    def known(self, path: str) -> bool:
        if path in self.tracked or any(p.startswith(f"{path}/") for p in self.tracked):
            return True
        return any(path == g or path.startswith(f"{g}/") for g in self.gitlinks)

    def of(self, glob: str) -> set[str]:
        return {self.owner(p) for p in self.hits(glob)}

    def ids(self) -> list[str]:
        return [d.id for d in self.manifest.domains]

    def named(self, name: str) -> str | None:
        name = name.strip().lower()
        for d in self.manifest.domains:
            if name in (d.id.lower(), d.label.split(":")[0].strip().lower()):
                return str(d.id)
        return None


def scopes(rows: list[dict], where: Domains) -> list[str]:
    out = []
    for row in rows:
        rid = row.get("id", "?")
        for glob in globs(row):
            owners = where.of(glob)
            if not owners:
                out.append(f"{rid}: scope glob {glob} matches no tracked file")
            elif len(owners) > 1 or "?" in owners or domains.NO_DOMAIN in owners:
                out.append(f"{rid}: scope glob {glob} spans {', '.join(sorted(owners))}; give one glob per domain")
    return out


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


def history(before: tuple[list[dict], list[dict]], now: tuple[list[dict], list[dict]]) -> list[str]:
    (old_rows, old_gone), (rows, gone) = before, now
    current = {r.get("id"): r for r in rows}
    withdrawn = {w.get("id") for w in gone}
    out = []
    for old in old_rows:
        rid = old.get("id")
        row = current.get(rid)
        if row is None and rid not in withdrawn:
            out.append(f"{rid}: removed; move it to [[withdrawn]] with the date")
        elif row is not None and judged(row) and not judged(old):
            out.append(f"{rid}: its enforcer became judgment; move it to [[withdrawn]] with the date")
    out += [f"withdrawn {w.get('id')}: removed from [[withdrawn]]" for w in old_gone if w.get("id") not in withdrawn]
    return out


def problems(root: Path, base: str) -> list[str]:
    return report(root, base)[0]


def report(root: Path, base: str) -> tuple[list[str], list[str]]:
    text = _read(root, REGISTRY)
    if text is None:
        return [f"{REGISTRY} is missing"], []
    now = parse(text, REGISTRY)
    try:
        old_text = texts(root, base, [REGISTRY])[REGISTRY]
    except BaseError as err:
        raise RulingsError(str(err)) from err
    before = parse(old_text, f"{REGISTRY} at {base[:12]}") if old_text is not None else ([], [])
    out = schema(*now) + enforcers(root, now[0]) + history(before, now)
    out += [p for row in now[0] for p in scope_shape(row) + dormancy(root, row)]
    # why: a PR that deletes or moves files can empty a scope glob; only a PR that edits the registry must fix it
    found = scopes(now[0], Domains(root))
    warned = [] if old_text != text else found
    out += found if old_text != text else []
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
        print(f"OK: {REGISTRY} rows are well formed and each enforcer names a real file or rule (base {base[:12]})")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
