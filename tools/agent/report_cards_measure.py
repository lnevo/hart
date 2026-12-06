"""Report card measurements per file, cached by blob hash: wiki/report-cards.md."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hartlib.root

hartlib.root.use("tools/audit")

import check_habits  # noqa: E402
import check_py_sizes  # noqa: E402
import check_ruff  # noqa: E402
import python_scope  # noqa: E402

CACHE = Path(os.environ.get("HART_REPORT_CARDS_CACHE") or Path.home() / ".cache" / "hart" / "report-cards")
KINDS = (".py", ".js", ".sh")
RUFF_RULES = ("C901", "PLR0912", "PLR0913", "PLR0915", "BLE001", "E722", "S110")
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test_", re.M)


class MeasureError(Exception):
    pass


@dataclass(frozen=True)
class Entry:
    path: str
    blob: str


def git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    done = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, check=False)
    if done.returncode != 0:
        raise MeasureError(f"git {' '.join(args)}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def resolve(root: Path, ref: str) -> str:
    return git(root, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()


def tree(root: Path, commit: str) -> list[Entry]:
    out = git(root, "ls-tree", "-r", "-z", "--full-tree", commit)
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
    out = git(root, "cat-file", "--batch", data="".join(f"{b}\n" for b in wanted).encode())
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
    counts: dict[str, dict[str, int]] = {key: {} for key in texts}
    if not texts:
        return counts
    with tempfile.TemporaryDirectory(prefix="report-cards-") as tmp:
        names = {}
        for n, (key, text) in enumerate(texts.items()):
            name = Path(tmp) / f"f{n}.py"
            name.write_text(text, encoding="utf-8")
            names[str(name)] = key
        argv = [str(ruff), "check", "--isolated", "--no-cache", "--exit-zero", "--output-format", "json"]
        argv += ["--target-version", "py313", "--select", ",".join(RUFF_RULES), tmp]
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise MeasureError(f"ruff answered {done.returncode}: {done.stderr.strip()[:400]}")
        for item in json.loads(done.stdout or "[]"):
            code = item.get("code")
            found = names.get(item.get("filename", ""))
            if code in RUFF_RULES and found is not None:
                counts[found][code] = counts[found].get(code, 0) + 1
    return counts


def code_version() -> str:
    # why: a change to any code that measures a file, or to the ruff rules, must miss the old cache entries
    digest = hashlib.sha1(" ".join(RUFF_RULES).encode())
    for module in (check_habits, check_py_sizes, python_scope):
        digest.update(Path(module.__file__).read_bytes())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()[:12]


def cache_dir(ruff_version: str, base: Path = CACHE) -> Path:
    return base / "files" / f"code{code_version()}-ruff{ruff_version}"


def cache_name(entry: Entry) -> str:
    return f"{entry.blob}-{hashlib.sha1(entry.path.encode()).hexdigest()[:10]}.json"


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
        (folder / cache_name(entry)).write_text(json.dumps(fresh[entry.path], sort_keys=True), encoding="utf-8")
    out.update(fresh)
    return dict(sorted(out.items())), len(missing)
