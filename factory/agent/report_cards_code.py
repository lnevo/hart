"""The code card: wiki/report-cards.md"""

from __future__ import annotations

import ast
import subprocess
import sys
import tomllib
import warnings
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import hartlib.root

hartlib.root.use("factory/audit", "factory/agent", "factory/status")

import cards_frozen  # noqa: E402
import check_ruff  # noqa: E402
import lint_ratchet  # noqa: E402
import python_scope  # noqa: E402
import report_cards_checks as checks  # noqa: E402
from git_cmd import git  # noqa: E402

RUBRIC = hartlib.root.REPO_ROOT / "factory/agent/report_cards_rubric.toml"
COMPONENTS = ("size", "habits", "untested", "longest_def", "untyped", "complex", "args", "swallowed")
Table = Sequence[Sequence[float]]
Measures = dict[str, float]


class MeasureError(Exception):
    pass


class Tree(NamedTuple):
    repo: Path  # why: holds the objects and the script's own ruff pin
    checkout: Path
    commit: str


def run(cmd: list[str], cwd: Path, timeout: int = 600) -> str:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    if done.returncode != 0:
        raise MeasureError(f"{' '.join(cmd[:3])}: exit {done.returncode}: {done.stderr.strip()[-200:]}")
    return done.stdout


def no_value(name: str, err: Exception) -> str:
    # why: the kept line may be shown on a page, and an error's text can hold a path or a host
    print(f"report cards: {name}: {err!r}", file=sys.stderr)
    return type(err).__name__


def gather(parts: Mapping[str, Callable[[], Measures]]) -> tuple[Measures, dict[str, Any]]:
    got: Measures = {}
    errors = {}
    for name, part in parts.items():
        try:
            got.update(part())
        except Exception as err:  # noqa: BLE001  # why: any failure of one measure leaves the others
            errors[name] = no_value(name, err)
    return got, {"errors": errors} if errors else {}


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
    return path.endswith(tuple(checks.LIMITS)) and checks.in_scope(path)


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
    got["habits"] = checks.count_file(path, text, True)
    got["stems"] = sorted(checks.imported_stems({path: text}))
    got["tests"] = len(checks.TEST_DEF.findall(text))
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


def commit_files(root: Path, ref: str, ruff: Path) -> dict[str, dict[str, Any]]:
    wanted = [e for e in tree(root, resolve(root, ref)) if in_scope(e.path)]
    texts = read_blobs(root, (e.blob for e in wanted))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        meas = {e.path: measure_text(e.path, texts[e.blob]) for e in wanted}
    lintable = {e.path: texts[e.blob] for e in wanted if meas[e.path].get("parsed") and not meas[e.path]["jython"]}
    try:
        for path, found in lint_ratchet.counts(ruff, lintable, lint_ratchet.RULES).items():
            meas[path]["ruff"] = found
    except lint_ratchet.LintError as err:
        raise MeasureError(str(err)) from err
    return dict(sorted(meas.items()))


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
    return not checks.is_test(path) and path not in rubric["code"]["parked_files"]


def file_penalties(
    path: str, m: Mapping[str, Any], seen: Mapping[str, set[str]], rubric: Mapping[str, Any]
) -> dict[str, float]:
    spec = rubric["code"]["file"]
    tables = spec["penalty_tables"]
    weights = spec["weights"]
    out = {"size": -interp(m["lines"] / checks.line_limit(path), tables["size_share"])}
    if m["kind"] != "py":
        return out
    habits = dict(m.get("habits", {}))
    if Path(path).stem not in seen["imported"]:
        habits.pop("import-exit", None)
    out["habits"] = min(weights["habit"] * sum(habits.values()), weights["habit_cap"])
    out["untested"] = weights["untested"] if checks.module_stem(path) not in seen["tested"] else 0.0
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


def stems_seen(meas: Mapping[str, Mapping[str, Any]]) -> dict[str, set[str]]:
    imported: set[str] = set()
    tested: set[str] = set()
    for path, m in meas.items():
        stems = set(m.get("stems", ()))
        imported |= stems - {Path(path).stem}
        if checks.is_test(path):
            tested |= stems
    return {"imported": imported, "tested": tested}


def code_card(meas: Mapping[str, Mapping[str, Any]], rubric: Mapping[str, Any]) -> dict[str, Any]:
    seen = stems_seen(meas)
    pens = {p: file_penalties(p, m, seen, rubric) for p, m in meas.items() if is_graded(p, rubric)}
    grades = {p: max(4.0 - sum(pen.values()), 0.0) for p, pen in pens.items()}
    lines = {p: max(meas[p]["lines"], 1) for p in grades}
    total = sum(lines.values())
    if not total:
        raise MeasureError("no file to grade")
    value = sum(grades[p] * lines[p] for p in grades) / total
    a_minus, b_minus = (cards_frozen.CUTOFFS[4][cards_frozen.LETTERS.index(g)] for g in ("A-", "B-"))
    return {
        "grade_point": round(value, 3),
        "measurements": {
            "files_graded": len(grades),
            "lines_graded": total,
            "c_and_d_files": sum(1 for g in grades.values() if g < b_minus),
            "a_range_files": sum(1 for g in grades.values() if g >= a_minus),
            "files_over_1000_lines": sum(1 for p in grades if meas[p]["lines"] > 1000),
            "test_functions": sum(m.get("tests", 0) for p, m in meas.items() if checks.is_test(p)),
            "clamped_files": sum(1 for pen in pens.values() if sum(pen.values()) > 4.0),
        },
        "costs": {k: round(sum(pens[p].get(k, 0.0) * lines[p] for p in pens) / total, 4) for k in COMPONENTS},
    }
