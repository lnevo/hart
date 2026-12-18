#!/usr/bin/env hart-python
"""The rulings check: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import re
import sys
import tomllib
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/pipeline")
from ratchet_base import BaseError, resolve, texts  # noqa: E402
from portal_inputs import ChangedFilesError, git_lines, git_paths  # noqa: E402
import domains  # noqa: E402
import manifest_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REGISTRY = "wiki/rulings.toml"
CHECKS = "factory/pipeline/checks.toml"
KINDS = ("safety", "owner")
REQUIRED = ("id", "date", "kind", "text", "scope", "enforcer", "motive")
OPTIONAL = ("why", "adr", "gap", "superseded_by", "state", "carried_by", "reviewed", "accepted")
# why: R76 and R77 bind rows recorded after them; the rows already here carry neither field
PROVENANCE = {
    "reviewed": "the model that reviewed it and did not draft it, R76",
    "accepted": "the owner's decision record, R77",
}
DOMAINS = "factory/pipeline/map/domains.toml"
WIDE = ("all", "session")
# why: R21, R42 and R54 bind every agent in every folder (repo-trim D1); other owner rows name the folders they rule
ALL_OWNER = ("R21", "R42", "R54")
DORMANT = "dormant"
WITHDRAWN_KEYS = ("id", "date", "withdrawn", "text", "why")
ID = re.compile(r"R[1-9]\d*")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ADR = re.compile(r"ADR-\d{3}")
CITE = re.compile(r"(?<![\w-])R[1-9]\d*(?!\w)")
MARK = re.compile(
    r"\bowner,?\s+\d{4}-\d{2}-\d{2}|\bowner(?:'s|’s)\s+(?:choice|ruling|call|decision)\b"
    r"|\bowner ruling\s+\d|\bthe owner said\b",
    re.I,
)
SCANNED = (".md", ".py", ".toml", ".json", ".csv")
EXEMPT = ("archive/",)
DONE = re.compile(r"^Status: done\b", re.M)
STRONG = ("check:", "test:")
NO_RULING = (
    "new owner mark without a ruling: a correction fixes the work, not the rules; a standing rule gets a "
    "row in wiki/rulings.toml"
)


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


def numbers(before: list[dict], rows: list[dict]) -> list[str]:
    old = {r.get("id"): r for r in before}
    out = []
    for row in rows:
        was = old.get(row.get("id"))
        if was and was.get("text") == row.get("text") and was.get("enforcer") == row.get("enforcer"):
            continue
        strong = any(str(e).startswith(STRONG) for e in row.get("enforcer") or [])
        # why: a cited ruling id such as R78 is a reference, not a number the rule sets
        if re.search(r"\d", CITE.sub("", str(row.get("text", "")))) and not strong:
            out.append(f"{row.get('id')}: its text holds a number, so a check or test enforces it")
    return out


def provenance(before: tuple[list[dict], list[dict]], rows: list[dict]) -> list[str]:
    # why: a row brought back from [[withdrawn]] is recorded again, so R76 and R77 apply to it as to a new row
    # why: a row whose text or enforcer changed from the base is a new wording, so it needs the review too
    old = {r.get("id"): r for r in before[0]}
    out = []
    for row in rows:
        rid = row.get("id", "?")
        was = old.get(rid)
        changed = was is not None and (was.get("text") != row.get("text") or was.get("enforcer") != row.get("enforcer"))
        for key, what in PROVENANCE.items():
            value = row.get(key)
            if value is None:
                if was is None:
                    out.append(f"{rid}: a new row needs {key} ({what})")
                elif changed:
                    out.append(f"{rid}: a reworded row needs {key} ({what})")
            elif not (isinstance(value, str) and value.strip()):
                out.append(f"{rid}: {key} is text ({what})")
            elif value.strip().upper().startswith("PENDING"):
                out.append(f"{rid}: {key} is a placeholder, not a record ({what})")
    return out


def scanned(rel: str, root: Path) -> bool:
    if not rel.endswith(SCANNED) or rel == REGISTRY or rel.startswith(EXEMPT):
        return False
    if re.fullmatch(r"wiki/projects/[^/]+\.md", rel):
        return not DONE.search((_read(root, rel) or "")[:2000])
    return True


C_ESCAPE = {b"a": b"\a", b"b": b"\b", b"t": b"\t", b"n": b"\n", b"v": b"\v", b"f": b"\f", b"r": b"\r"}


def new_path(field: str) -> str:
    field = field.rstrip("\t")
    if len(field) > 1 and field[0] == field[-1] == '"':
        raw = re.sub(
            rb"\\([0-7]{3}|.)",
            lambda m: bytes([int(m[1], 8)]) if len(m[1]) == 3 else C_ESCAPE.get(m[1], m[1]),
            field[1:-1].encode("utf-8"),
        )
        field = raw.decode("utf-8", "replace")
    return field[2:] if field.startswith("b/") else ""


def diff_lines(lines: Iterable[str]) -> Iterator[tuple[str, str, int, int, str]]:
    rel, hunk, n, header = "", 0, 0, False
    for line in lines:
        if line.startswith("diff --git "):
            rel, header = "", True
        elif header and line.startswith("+++ "):
            rel = new_path(line[4:])
        elif line.startswith("@@"):
            header = False
            hunk += 1
            m = re.search(r"\+(\d+)", line)
            n = int(m.group(1)) if m else 0
        elif not header and line[:1] == "+":
            yield "+", rel, hunk, n, line[1:]
            n += 1
        elif not header and line[:1] == "-":
            yield "-", rel, hunk, 0, line[1:]


def marks(lines: list[tuple[str, str, int, int, str]], root: Path, rows: list[dict]) -> list[str]:
    live = {r.get("id"): r for r in rows}
    removed_text = Counter(t.strip() for sign, _, _, _, t in lines if sign == "-")
    removed_marks = Counter(
        (rel, hunk, m.lower()) for sign, rel, hunk, _, t in lines if sign == "-" for m in MARK.findall(t)
    )
    out = []
    for sign, rel, hunk, n, text in lines:
        if sign != "+" or not rel or not scanned(rel, root):
            continue
        found = [m.lower() for m in MARK.findall(text)]
        if not found:
            continue
        if removed_text[text.strip()]:
            removed_text[text.strip()] -= 1
            continue
        if all(removed_marks[(rel, hunk, m)] for m in found):
            for m in found:
                removed_marks[(rel, hunk, m)] -= 1
            continue
        cited = [c for c in CITE.findall(text) if c in live]
        if any(not live[c].get("superseded_by") for c in cited):
            continue
        if cited:
            out.append(
                f"{rel}:{n}: cites {', '.join(cited)}, superseded; cite "
                f"{', '.join(str(live[c]['superseded_by']) for c in cited)}"
            )
        else:
            out.append(f"{rel}:{n}: {NO_RULING}")
    return out


def added(root: Path, base: str) -> list[tuple[str, str, int, int, str]]:
    specs = [f":(glob)**/*{ext}" for ext in SCANNED]
    try:
        out = git_lines(
            root,
            "-c",
            "core.quotePath=false",
            "diff",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            "--no-renames",
            "--ignore-submodules=all",
            base,
            "--",
            *specs,
        )
    except ChangedFilesError as err:
        raise RulingsError(f"cannot diff against {base[:12]}: {err}") from err
    return list(diff_lines(out))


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
    out = schema(*now) + enforcers(root, now[0]) + history(before, now) + numbers(before[0], now[0])
    out += provenance(before, now[0])
    out += [p for row in now[0] for p in scope_shape(row) + dormancy(root, row)]
    # why: a PR that deletes or moves files can empty a scope glob; only a PR that edits the registry must fix it
    found = scopes(now[0], Domains(root))
    warned = [] if old_text != text else found
    out += found if old_text != text else []
    return out + marks(added(root, base), root, now[0]), warned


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
        print(f"OK: {REGISTRY} rows are well formed and enforced; no new owner mark without a ruling since {base[:12]}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
