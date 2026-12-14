#!/usr/bin/env hart-python
"""No new railroad data typed into code (the owner's rule: anything kept by hand goes in a CSV read through hartlib).
Measured against the base commit (factory/audit/ratchet_base.py: CHECK_BASE, else the merge base with origin/main):

- a railroad table (below) may not be added: one that is not a railroad table of the same name in the same file at
  the base (the file's rename source when git pairs one) fails;
- a counted table (not setting, sentences or paths; railroad at the base stays railroad) may not grow: when the entries of
  all counted tables rise in total, each one that grew fails. Entries moved between files or tables pass, so one
  table may grow while another shrinks by as much: the rule is on the total by design (advisor, process-reset P-L2a).

    python3 factory/audit/check_hand_tables.py            # factory/check.sh runs it (job hand-tables)
    python3 factory/audit/check_hand_tables.py --list     # every table it finds, with its class and why

Exit 1 on a problem, 2 when it cannot run (no base commit, a master that cannot be read).

What it reads. Every tracked .py outside archive/, external/, reference/ and archive/code/parked/, and every
tracked .js under www/ (untracked files git does not ignore too, as absent at the base), less tests (a tests/ folder,
test_*.py) and minified or vendor files. A table is a top-level assignment of a dict, list, tuple or set literal
(also one wrapped in a call, such as frozenset({...})) with at least MIN_ENTRIES entries and MIN_LITERALS string or
number literals in it. Smaller lookups and tables inside functions are not seen. The base's tables are read from
the base's text of each changed file.

How it classes a table (classify):
- railroad: at least MIN_HITS different strings in it are railroad names or ids, as the data masters hold them
  (hartlib.hand_tables.railroad_names: the key and name columns of every CSV master in factory/data/entities.csv).
- sentences: values of MIN_VALUE_WORDS+ words (records: each string), MIN_WORDS+ at the median, <= MAX_NAME_LIKE Title Case names.
- setting: no railroad name, no number and no repo path (a string starting with a top folder of the repo and a
  slash), and every string in it is one word (no whitespace): column names, keywords, patterns, attribute names.
- paths: only tracked files or folders, no number. unclear: anything else (sentences, numbers by item, rows).
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import statistics
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Optional
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import hand_tables  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.layout import parked  # noqa: E402
from hartlib.core import files  # noqa: E402
from hartlib.hand_tables import HandTablesError  # noqa: E402

import ratchet_base  # noqa: E402

REPO = paths.REPO_ROOT
SCAN_GLOBS = ("**/*.py", "www/**/*.js")
# vendor and retired code, and the parked features' own folder (wiki/not-pending.md: parked code is not listed)
SKIP = ("archive/", "external/", "reference/", parked.FOLDER.relative_to(paths.REPO_ROOT).as_posix() + "/")
ENTITIES = "factory/data/entities.csv"
MIN_ENTRIES = 4
MIN_LITERALS = 8
MIN_HITS = 2
MIN_WORDS = 4
MIN_VALUE_WORDS = 2
MAX_NAME_LIKE = 1
ONE_WORD = re.compile(r"\S*")
EXEMPT = ("setting", "sentences", "paths")


@dataclass(frozen=True)
class Table:
    file: str
    name: str
    line: int
    entries: int
    strings: tuple[str, ...]  # every string literal in it, keys and values
    numbers: int  # how many number literals
    sentences: bool = False


Words = Optional[tuple[int, bool]]


def text_words(text: str) -> tuple[int, bool]:
    words = text.split()
    return len(words), 2 <= len(words) <= 3 and all(w[:1].isupper() for w in words)


def all_sentences(values: list[Words]) -> bool:
    known = [v for v in values if v is not None]
    counts = [n for n, _ in known]
    return (
        bool(values)
        and len(known) == len(values)
        and min(counts) >= MIN_VALUE_WORDS
        and statistics.median(counts) >= MIN_WORDS
        and sum(name for _, name in known) <= MAX_NAME_LIKE
    )


def py_text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else " {} " for v in node.values)
    return None


def py_words(node: ast.AST) -> Words:
    text = py_text(node)
    if text is not None:
        return text_words(text)
    if isinstance(node, ast.Call):
        fields = [py_text(a) for a in [*node.args, *(k.value for k in node.keywords)]]
        texts = [t for t in fields if t is not None]
        return (min(len(t.split()) for t in texts), False) if texts else None
    return None


def is_scanned(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return not (
        path.startswith(SKIP)
        or "/tests/" in f"/{path}"
        or name.startswith("test_")
        or name.endswith(".min.js")
        or "/vendor/" in f"/{path}"
    )


def untracked(root: Path = REPO) -> set[str]:
    """The scanned files git does not track and does not ignore (git ls-files -o --exclude-standard)."""
    try:
        done = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "-o",
                "--exclude-standard",
                "--",
                *(f":(glob){g}" for g in SCAN_GLOBS),
            ],
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise files.GitError(f"git ls-files -o could not run in {root}: {err}") from err
    if done.returncode != 0:
        raise files.GitError(f"git ls-files -o failed in {root}: {done.stderr.decode(errors='replace').strip()}")
    return {p for p in os.fsdecode(done.stdout).split("\0") if p and is_scanned(p)}


def scripts(root: Path = REPO) -> list[str]:
    """The scanned files: tracked ones, and untracked ones git does not ignore (a new script before it is staged)."""
    tracked = {p for g in SCAN_GLOBS for p in files.tracked_files(root, f":(glob){g}", submodules=False)}
    return sorted(p for p in tracked | untracked(root) if is_scanned(p) and (root / p).is_file())


# ---------------------------------------------------------------- Python


def py_tables(path: str, src: str) -> list[Table]:
    """The top-level tables of a Python script's text ([] when Python 3 cannot parse it: Jython is left out)."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):  # ValueError: a NUL byte, before Python 3.12
        return []
    out = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            name, value = node.target.id, node.value
        else:
            continue
        if isinstance(value, ast.Call) and len(value.args) == 1:
            value = value.args[0]
        if not isinstance(value, (ast.Dict, ast.List, ast.Tuple, ast.Set)):
            continue
        entries = len(value.keys) if isinstance(value, ast.Dict) else len(value.elts)
        consts = [c.value for c in ast.walk(value) if isinstance(c, ast.Constant)]
        strings = tuple(c for c in consts if isinstance(c, str))
        numbers = sum(1 for c in consts if isinstance(c, (int, float)) and not isinstance(c, bool))
        values = value.values if isinstance(value, ast.Dict) else value.elts
        sentences = all_sentences([py_words(v) for v in values])
        out.append(Table(path, name, node.lineno, entries, strings, numbers, sentences))
    return out


# ---------------------------------------------------------------- JavaScript

# a table: `const|let|var NAME = ` then `[` or `{`, or one wrapper call round it (Object.freeze, new Map, new Set)
JS_START = re.compile(
    r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
    r"(?:Object\.freeze\(|new\s+(?:Map|Set)\()?(?=[\[{])",
    re.M,
)
JS_TOKEN = re.compile(
    r"""(?P<skip>\s+|//[^\n]*|/\*.*?\*/)"""
    r"""|(?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)"""
    r"""|(?P<key>[A-Za-z_$][\w$]*)(?=\s*:)|(?P<num>\d+(?:\.\d+)?)(?![\w$])"""
    r"""|(?P<word>[A-Za-z_$][\w$]*)|(?P<op>[\[\]{}(),:]|=>|.)""",
    re.S,
)
# a regex literal, taken where the token before a `/` cannot end a value (so `/` is not division)
JS_REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
REGEX_AFTER = {"[", "(", ",", ":", "=", "!", "&", "|", "?", "{", ";", "=>", "return"}


def _unquote(tok: str) -> str:
    return re.sub(r"\\(.)", r"\1", tok[1:-1])


def js_tokens(src: str, pos: int) -> Iterator[tuple[str, str]]:
    """(kind, text) of the tokens of `src` from `pos`: str, key (a bare object key), num, word, op and regex, with
    whitespace and comments dropped."""
    prev = "="
    while pos < len(src):
        if src[pos] == "/" and prev in REGEX_AFTER:
            rx = JS_REGEX.match(src, pos)
            if rx:
                pos = rx.end()
                prev = "regex"
                yield "regex", rx.group()
                continue
        m = JS_TOKEN.match(src, pos)
        if m is None:
            return
        pos = m.end()
        kind = m.lastgroup or "op"
        if kind == "skip":
            continue
        prev = m.group() if kind in ("op", "word") else kind
        yield kind, m.group()


def js_words(item: list[tuple[str, str]]) -> Words:
    if len(item) == 3 and item[0][0] in ("str", "key") and item[1] == ("op", ":"):
        item = item[2:]
    return text_words(_unquote(item[0][1])) if len(item) == 1 and item[0][0] == "str" else None


def js_tables(path: str, src: str) -> list[Table]:
    """The tables of a script's text that start a line as JS_START. A lexical scan: strings, template strings,
    comments and regex literals are whole tokens, a bare object key counts as a string, and an entry is an item
    at depth 1 (a trailing comma adds none)."""
    out = []
    for m in JS_START.finditer(src):
        depth, entries, item, strings, numbers = 0, 0, False, [], 0
        cur: list[tuple[str, str]] = []
        verdicts: list[Words] = []
        for kind, t in js_tokens(src, m.end()):
            if depth >= 1 and not (depth == 1 and kind == "op" and t in ",]})"):
                cur.append((kind, t))
            if kind == "op" and t in "[{(":
                depth += 1
                item = item or depth == 2
            elif kind == "op" and t in "]})":
                depth -= 1
                if depth == 0:
                    break
            elif kind == "op" and t == "," and depth == 1:
                entries, item = entries + item, False
                verdicts += [js_words(cur)] if cur else []
                cur = []
            elif kind in ("str", "key"):
                strings.append(_unquote(t) if kind == "str" else t)
                item = item or depth == 1
            elif kind == "num":
                numbers += 1
                item = item or depth == 1
            elif depth == 1 and kind in ("word", "regex"):
                item = True
        entries += item
        verdicts += [js_words(cur)] if cur else []
        line = src.count("\n", 0, m.start()) + 1
        out.append(Table(path, m.group(1), line, entries, tuple(strings), numbers, all_sentences(verdicts)))
    return out


def tables_in(path: str, src: str) -> list[Table]:
    found = js_tables(path, src) if path.endswith(".js") else py_tables(path, src)
    return [t for t in found if t.entries >= MIN_ENTRIES and len(t.strings) + t.numbers >= MIN_LITERALS]


# ---------------------------------------------------------------- classes


def top_dirs(root: Path = REPO) -> frozenset[str]:
    """The top folders of the files git tracks at `root`."""
    return frozenset(p.split("/", 1)[0] for p in files.tracked_files(root, submodules=False) if "/" in p)


def tracked_paths(root: Path = REPO) -> frozenset[str]:
    out: set[str] = set()
    for path in files.tracked_files(root, submodules=False):
        parts = path.split("/")
        out.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    return frozenset(out)


def is_repo_path(s: str, tops: frozenset[str]) -> bool:
    """A string that starts with one of the top folders `tops` and a slash, such as factory/audit/."""
    head, sep, _ = s.lstrip("./").partition("/")
    return bool(sep) and head in tops


def classify(
    table: Table, names: dict[str, str], tops: frozenset[str] = frozenset(), known: frozenset[str] = frozenset()
) -> tuple[str, str]:
    """(railroad | sentences | paths | setting | unclear, why) of a table, against `names` (railroad_names), the
    checkout's top folders `tops` (top_dirs) and its tracked paths `known` (tracked_paths)."""
    hits = sorted({s for s in table.strings if s in names})
    if len(hits) >= MIN_HITS:
        # kinds, not the names: a reason that copied them would be one more hand copy (check_name_copies)
        kinds = sorted({names[h].split(" (")[0] for h in hits})
        return "railroad", f"{len(hits)} railroad names ({', '.join(kinds)})"
    if table.sentences:
        return (
            "sentences",
            f"every value is a sentence of {MIN_VALUE_WORDS}+ words, {MIN_WORDS}+ at the median, or a record of them",
        )
    if table.strings and not table.numbers and all(s.removeprefix("./").rstrip("/") in known for s in table.strings):
        return "paths", "every string names a tracked file or folder"
    if any(is_repo_path(s, tops) for s in table.strings):
        return "unclear", "names repo files: an exception list?"
    if table.strings and not table.numbers and all(ONE_WORD.fullmatch(s) for s in table.strings):
        return "setting", "one-word strings only: no railroad name, number or repo path"
    if any(len(s.split()) >= 4 for s in table.strings):
        return "unclear", "holds sentences: page or card text?"
    if table.numbers >= table.entries:
        return "unclear", "numbers by item: per-item tweaks or code constants?"
    return "unclear", "rows of values the rule cannot place"


def found_tables(root: Path = REPO) -> list[Table]:
    out = []
    for path in scripts(root):
        src = (root / path).read_text(encoding="utf-8", errors="replace")
        out += tables_in(path, src)
    return out


def base_tables(root: Path, base: str, now: list[Table]) -> list[Table]:
    """The tables at the base commit: those of files unchanged since it, and those read from its text of the rest.
    An untracked file counts as changed, so its tables are absent at the base unless the base has the path."""
    changed = {p for p in ratchet_base.changed(root, base, *SCAN_GLOBS) if is_scanned(p)} | untracked(root)
    out = [t for t in now if t.file not in changed]
    for path, src in ratchet_base.texts(root, base, sorted(changed)).items():
        if src is not None:
            out += tables_in(path, src)
    return out


def entries(
    tables: list[Table],
    names: dict[str, str],
    tops: frozenset[str],
    railroad: frozenset[tuple[str, str]] = frozenset(),
    known: frozenset[str] = frozenset(),
) -> dict[str, int]:
    """{"file table": entries} of the counted tables: not exempt (EXEMPT), or in `railroad` (file, name)."""
    out: dict[str, int] = {}
    for t in tables:
        if (t.file, t.name) in railroad or classify(t, names, tops, known)[0] not in EXEMPT:
            key = f"{t.file} {t.name}"
            out[key] = max(out.get(key, 0), t.entries)
    return out


def railroad_at_base(
    now: list[Table], was: list[Table], names: dict[str, str], tops: frozenset[str], source: dict[str, str]
) -> frozenset[tuple[str, str]]:
    then = {(t.file, t.name) for t in was if classify(t, names, tops)[0] == "railroad"}
    return frozenset((t.file, t.name) for t in now if (source.get(t.file, t.file), t.name) in then)


def problems(
    now: list[Table],
    was: list[Table],
    names: dict[str, str],
    tops: frozenset[str] = frozenset(),
    renamed: dict[str, str] | None = None,
    known: frozenset[str] = frozenset(),
) -> list[str]:
    """What fails, `now` against `was` (the base's tables); `renamed` maps a file to its rename source."""
    kept = railroad_at_base(now, was, names, tops, renamed or {})
    out = []
    for t in now:
        cls, why = classify(t, names, tops, known)
        if cls == "railroad" and (t.file, t.name) not in kept:
            out.append(
                f"{t.file}:{t.line}: {t.name} is a new railroad table ({why}): railroad data goes in a CSV "
                "read through hartlib"
            )
    lines = {f"{t.file} {t.name}": t.line for t in now}
    for key, (a, b) in ratchet_base.rises(
        entries(now, names, tops, kept, known), entries(was, names, tops, known=known)
    ).items():
        path, name = key.split(" ", 1)
        out.append(
            f"{path}:{lines[key]}: {name} has {b} entries, {a} at the base: a table in code may not grow; "
            "put the new entries in a CSV"
        )
    return out


def main(argv: list[str] | None = None, root: Path = REPO) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--list", action="store_true", help="print every table found, with its class and why")
    args = ap.parse_args(argv)
    try:
        names = hand_tables.railroad_names(root / ENTITIES, root)
        tables = found_tables(root)
        tops = top_dirs(root)
        known = tracked_paths(root)
        if args.list:
            for t in tables:
                cls, why = classify(t, names, tops, known)
                print(f"{t.file}:{t.line}\t{t.name}\t{cls}\t{why}")
            return 0
        base = ratchet_base.resolve(root)
        was = base_tables(root, base, tables)
        renamed = ratchet_base.sources(root, base)
    except (HandTablesError, files.GitError, ratchet_base.BaseError) as exc:
        print(f"check_hand_tables: {exc}", file=sys.stderr)
        return 2
    found = problems(tables, was, names, tops, renamed, known)
    for line in found:
        print(line)
    counted = sum(entries(tables, names, tops, railroad_at_base(tables, was, names, tops, renamed), known).values())
    print(
        f"check_hand_tables: {len(tables)} tables, {counted} counted entries; {len(found)} problems against {base[:12]}"
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
