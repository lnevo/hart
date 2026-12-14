"""The code card: per-file measurements cached by blob hash and the line-weighted grade point (wiki/report-cards.md)."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import threading
import tomllib
import warnings
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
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
import report_cards_page  # noqa: E402
import tests_held  # noqa: E402

RUBRIC = hartlib.root.REPO_ROOT / "factory/agent/report_cards_rubric.toml"
CACHE = Path(os.environ.get("HART_REPORT_CARDS_CACHE") or Path.home() / ".cache" / "hart" / "report-cards")
KINDS = (".py", ".js", ".sh")
RUFF_RULES = lint_ratchet.RULES
TEST_DEF = tests_held.TEST_DEF
# why: a Python test names a shell script as a quoted path, the way FILE_NAME finds name.py; prose mentions do not count
SH_NAME = re.compile(r"[\"'/\\]((?:[\w.-]+/)*[\w.-]+\.sh)[\"']")
# why: the same rule for a .js file, which no Python test imports
JS_NAME = re.compile(r"[\"'/\\]((?:[\w.-]+/)*[\w.-]+\.js)[\"']")
COMPONENTS = ("size", "habits", "untested", "longest_def", "untyped", "complex", "args", "swallowed")
Table = Sequence[Sequence[float]]
# why: the gate's cache line in CI (check.yml's report-cards jobs): lookups the restored cache answered, files measured
TALLY: Counter[str] = Counter()
# why: entries this process wrote (a later side reading one is no restored hit) and every entry it read or wrote
WRITTEN: set[Path] = set()
TOUCHED: set[Path] = set()
_TALLY_LOCK = threading.Lock()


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
    restored = 0
    for entry in wanted:
        hit = folder / cache_name(entry)
        try:
            out[entry.path] = json.loads(hit.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            missing.append(entry)
            continue
        with _TALLY_LOCK:
            TOUCHED.add(hit)
            restored += hit not in WRITTEN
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
        with _TALLY_LOCK:
            WRITTEN.add(folder / cache_name(entry))
            TOUCHED.add(folder / cache_name(entry))
        os.replace(tmp, folder / cache_name(entry))
    out.update(fresh)
    with _TALLY_LOCK:
        TALLY["cached"] += restored
        TALLY["measured"] += len(missing)
    return dict(sorted(out.items())), len(missing)


def cache_line() -> str:
    # why: a hit means the cache held entries before this run; entries one side wrote and another read do not count
    with _TALLY_LOCK:
        cached, measured = TALLY["cached"], TALLY["measured"]
    return f"cache {'hit' if cached else 'miss'}, {measured} blobs measured ({cached} read from the cache)"


def prune(base: Path = CACHE) -> int:
    # why: check.yml's push run saves only what this run read or wrote, so restore-keys carry no old code version
    with _TALLY_LOCK:
        if not TOUCHED:
            return 0  # why: a run that read and wrote nothing (a failed measure) keeps the cache it was given
    gone = 0
    for path in (base / "files").glob("*/*"):
        if path.is_file() and path not in TOUCHED:
            path.unlink()
            gone += 1
    for folder in (base / "files").glob("*"):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    return gone


def commit_files(root: Path, ref: str, ruff: Path | None, cache: Path = CACHE) -> dict[str, dict[str, Any]]:
    version = check_ruff.version_of(ruff) if ruff else "none"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        meas, _ = measure_tree(root, tree(root, resolve(root, ref)), ruff, cache_dir(version, cache))
    return meas


def load_rubric(path: Path = RUBRIC) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise MeasureError(f"cannot read the rubric {path}: {err}") from err


def interp(x: float, table: Table, flat_start: bool = True) -> float:
    # why: a penalty is flat before its first point; a score table goes on past both ends, so better scores higher
    pts = sorted((float(a), float(b)) for a, b in table)
    if len(pts) == 1 or (flat_start and x <= pts[0][0]):
        return pts[0][1]
    if x <= pts[0][0]:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    return y1 + (y1 - y0) * (x - x1) / (x1 - x0)


def is_graded(path: str, rubric: Mapping[str, Any]) -> bool:
    return not check_habits.is_test(path) and path not in rubric["code"]["parked_files"]


def file_penalties(
    path: str, m: Mapping[str, Any], seen: Mapping[str, set[str]], rubric: Mapping[str, Any]
) -> dict[str, float]:
    spec = rubric["code"]["file"]
    tables = spec["penalty_tables"]
    weights = spec["weights"]
    out = {"size": -interp(m["lines"] / check_py_sizes.line_limit(path), tables["size_share"])}
    if m["kind"] != "py":
        return out
    habits = dict(m.get("habits", {}))
    if Path(path).stem not in seen["imported"]:
        habits.pop("import-exit", None)
    out["habits"] = min(weights["habit"] * sum(habits.values()), weights["habit_cap"])
    out["untested"] = weights["untested"] if tests_held.module_stem(path) not in seen["tested"] else 0.0
    if m.get("parsed"):
        out["longest_def"] = -interp(m.get("longest_def", 0), tables["longest_def"])
        out["untyped"] = weights["untyped_share"] * m["untyped"] / m["defs"] if m.get("defs") else 0.0
        ruff = m.get("ruff", {})
        lint = {
            "complex": weights["complex"] * sum(ruff.get(c, 0) for c in ("C901", "PLR0912", "PLR0915")),
            "args": weights["args"] * ruff.get("PLR0913", 0),
            "swallowed": weights["swallowed"] * sum(ruff.get(c, 0) for c in ("BLE001", "E722", "S110")),
        }
        total = sum(lint.values())
        share = min(total, weights["lint_cap"]) / total if total else 0.0
        out.update({k: v * share for k, v in lint.items()})
    return out


def file_grade(path: str, m: Mapping[str, Any], seen: Mapping[str, set[str]], rubric: Mapping[str, Any]) -> float:
    return max(4.0 - sum(file_penalties(path, m, seen, rubric).values()), 0.0)


def _named_by_tests(meas: Mapping[str, Mapping[str, Any]], key: str, suffix: str) -> set[str]:
    named: set[str] = set()
    for path, m in meas.items():
        if check_habits.is_test(path):
            named |= set(m.get(key, ()))
    names = Counter(Path(p).name for p in meas if p.endswith(suffix))
    return {n for n in named if "/" in n or names[n] < 2}


def stems_seen(meas: Mapping[str, Mapping[str, Any]]) -> dict[str, set[str]]:
    imported: set[str] = set()
    tested: set[str] = set()
    for path, m in meas.items():
        stems = set(m.get("stems", ()))
        imported |= stems - {Path(path).stem}
        if check_habits.is_test(path):
            tested |= stems
    return {
        "imported": imported,
        "tested": tested,
        "tested_sh": _named_by_tests(meas, "sh_names", ".sh"),
        "tested_js": _named_by_tests(meas, "js_names", ".js"),
    }


def is_tested(path: str, seen: Mapping[str, set[str]]) -> bool:
    if Path(path).stem in seen["tested"]:
        return True
    for suffix, key in ((".sh", "tested_sh"), (".js", "tested_js")):
        if path.endswith(suffix) and any(path == n or path.endswith("/" + n) for n in seen.get(key, ())):
            return True
    return False


def code_card(meas: Mapping[str, Mapping[str, Any]], rubric: Mapping[str, Any]) -> dict[str, Any]:
    seen = stems_seen(meas)
    pens = {p: file_penalties(p, m, seen, rubric) for p, m in meas.items() if is_graded(p, rubric)}
    grades = {p: max(4.0 - sum(pen.values()), 0.0) for p, pen in pens.items()}
    lines = {p: max(meas[p]["lines"], 1) for p in grades}
    total = sum(lines.values())
    value = sum(grades[p] * lines[p] for p in grades) / total if total else 0.0
    a_minus, b_minus = (report_cards_page.CUTOFFS[4][report_cards_page.LETTERS.index(g)] for g in ("A-", "B-"))
    return {
        "scale": 10,
        "value": round(value * 2.5, 2),
        "grade_point": round(value, 3),
        "measurements": {
            "files_graded": len(grades),
            "lines_graded": total,
            "c_and_d_files": sum(1 for g in grades.values() if g < b_minus),
            "a_range_files": sum(1 for g in grades.values() if g >= a_minus),
            "files_over_1000_lines": sum(1 for p in grades if meas[p]["lines"] > 1000),
            "test_functions": sum(m.get("tests", 0) for p, m in meas.items() if check_habits.is_test(p)),
            "clamped_files": sum(1 for pen in pens.values() if sum(pen.values()) > 4.0),
        },
        "costs": {k: round(sum(pens[p].get(k, 0.0) * lines[p] for p in pens) / max(total, 1), 4) for k in COMPONENTS},
    }
