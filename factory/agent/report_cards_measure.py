"""Report card measurements per file, cached by blob hash: wiki/report-cards.md."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hartlib.root

hartlib.root.use("factory/audit", "factory/agent")

import check_habits  # noqa: E402
from git_cmd import git  # noqa: E402
import check_py_sizes  # noqa: E402
import check_ruff  # noqa: E402
import lint_ratchet  # noqa: E402
import python_scope  # noqa: E402
import tests_held  # noqa: E402

CACHE = Path(os.environ.get("HART_REPORT_CARDS_CACHE") or Path.home() / ".cache" / "hart" / "report-cards")
KINDS = (".py", ".js", ".sh")
RUFF_RULES = lint_ratchet.RULES
TEST_DEF = tests_held.TEST_DEF
# why: a Python test names a shell script as a quoted path, the way FILE_NAME finds name.py; prose mentions do not count
SH_NAME = re.compile(r"[\"'/\\]((?:[\w.-]+/)*[\w.-]+\.sh)[\"']")
# why: the same rule for a .js file, which no Python test imports
JS_NAME = re.compile(r"[\"'/\\]((?:[\w.-]+/)*[\w.-]+\.js)[\"']")


class MeasureError(Exception):
    pass


@dataclass(frozen=True)
class Entry:
    path: str
    blob: str


def resolve(root: Path, ref: str) -> str:
    return (
        git("rev-parse", "--verify", f"{ref}^{{commit}}", cwd=root, error=MeasureError, binary=True, timeout=None)
        .decode()
        .strip()
    )


def tree(root: Path, commit: str) -> list[Entry]:
    out = git("ls-tree", "-r", "-z", "--full-tree", commit, cwd=root, error=MeasureError, binary=True, timeout=None)
    entries = []
    for rec in out.split(b"\0"):
        if not rec:
            continue
        meta, path = rec.split(b"\t", 1)
        mode, kind, blob = meta.decode().split(" ")
        if kind == "blob" and mode in ("100644", "100755"):
            entries.append(Entry(path.decode(errors="replace"), blob))
    return entries


def read_blobs(root: Path, blobs: Iterable[str]) -> dict[str, str]:
    wanted = sorted(set(blobs))
    if not wanted:
        return {}
    out = git(
        "cat-file",
        "--batch",
        data="".join(f"{b}\n" for b in wanted).encode(),
        cwd=root,
        error=MeasureError,
        binary=True,
        timeout=None,
    )
    texts: dict[str, str] = {}
    pos = 0
    for blob in wanted:
        end = out.index(b"\n", pos)
        header = out[pos:end].decode().split(" ")
        if len(header) != 3:
            raise MeasureError(f"git cat-file answered {header!r} for {blob}")
        size = int(header[2])
        texts[blob] = out[end + 1 : end + 1 + size].decode("utf-8", errors="replace")
        pos = end + 1 + size + 1
    return texts


def in_scope(path: str) -> bool:
    return path.endswith(KINDS) and check_py_sizes.in_scope(path)


def line_count(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def _untyped(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    args = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
    if args and args[0].arg in ("self", "cls"):
        args = args[1:]
    extra = [a for a in (fn.args.vararg, fn.args.kwarg) if a is not None]
    if any(a.annotation is None for a in [*args, *extra]):
        return True
    return fn.returns is None and fn.name != "__init__"


def measure_text(path: str, text: str) -> dict[str, Any]:
    got: dict[str, Any] = {"lines": line_count(text), "kind": Path(path).suffix.lstrip(".")}
    if not path.endswith(".py"):
        return got
    got["jython"] = python_scope.is_jython(text)
    got["habits"] = check_habits.count_file(path, text, True)
    got["stems"] = sorted(check_habits.imported_stems({path: text}))
    got["tests"] = len(TEST_DEF.findall(text))
    if check_habits.is_test(path):
        got["sh_names"] = sorted({re.sub(r"^(\.\.?/)+", "", n) for n in SH_NAME.findall(text)})
        got["js_names"] = sorted({re.sub(r"^(\.\.?/)+", "", n) for n in JS_NAME.findall(text)})
    try:
        parsed = ast.parse(text)
    except SyntaxError:  # why: Python 2 (Jython) files get lines and habits only
        got["parsed"] = False
        return got
    defs = [n for n in ast.walk(parsed) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    got["parsed"] = True
    got["defs"] = len(defs)
    got["untyped"] = sum(1 for fn in defs if _untyped(fn))
    got["longest_def"] = max(((fn.end_lineno or fn.lineno) - fn.lineno + 1 for fn in defs), default=0)
    return got


def ruff_binary(root: Path) -> Path:
    try:
        return check_ruff.find_ruff(check_ruff.pinned_version(root), check_ruff.candidates(root))
    except check_ruff.RuffSetupError as err:
        raise MeasureError(str(err)) from err


def ruff_counts(ruff: Path, texts: Mapping[str, str]) -> dict[str, dict[str, int]]:
    try:
        return lint_ratchet.counts(ruff, texts, RUFF_RULES)
    except lint_ratchet.LintError as err:
        raise MeasureError(str(err)) from err


def code_version() -> str:
    # why: a change to any code that measures a file, or to the ruff rules, must miss the old cache entries
    digest = hashlib.sha1(" ".join(RUFF_RULES).encode(), usedforsecurity=False)
    for module in (check_habits, check_py_sizes, python_scope, lint_ratchet, tests_held):
        digest.update(Path(module.__file__).read_bytes())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()[:12]


def cache_dir(ruff_version: str, base: Path = CACHE) -> Path:
    return base / "files" / f"code{code_version()}-ruff{ruff_version}"


def cache_name(entry: Entry) -> str:
    return f"{entry.blob}-{hashlib.sha1(entry.path.encode(), usedforsecurity=False).hexdigest()[:10]}.json"


def measure_tree(
    root: Path, entries: Iterable[Entry], ruff: Path | None, folder: Path
) -> tuple[dict[str, dict[str, Any]], int]:
    wanted = [e for e in entries if in_scope(e.path)]
    out: dict[str, dict[str, Any]] = {}
    missing: list[Entry] = []
    for entry in wanted:
        hit = folder / cache_name(entry)
        try:
            out[entry.path] = json.loads(hit.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            missing.append(entry)
    texts = read_blobs(root, (e.blob for e in missing))
    fresh = {e.path: measure_text(e.path, texts[e.blob]) for e in missing}
    lintable = {e.path: texts[e.blob] for e in missing if fresh[e.path].get("parsed") and not fresh[e.path]["jython"]}
    if lintable and ruff is not None:
        for path, found in ruff_counts(ruff, lintable).items():
            fresh[path]["ruff"] = found
    folder.mkdir(parents=True, exist_ok=True)
    for entry in missing:
        # why: the PR gate measures base and head at once; a rename keeps a reader from seeing half a file
        tmp = folder / f"{cache_name(entry)}.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps(fresh[entry.path], sort_keys=True), encoding="utf-8")
        os.replace(tmp, folder / cache_name(entry))
    out.update(fresh)
    return dict(sorted(out.items())), len(missing)
