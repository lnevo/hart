"""The code card's lint counts per file (wiki/report-cards.md), held to the base commit by check_ruff.py."""

from __future__ import annotations

import ast
import json
import subprocess
import tempfile
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import python_scope
import ratchet_base

RULES = ("C901", "PLR0912", "PLR0913", "PLR0915", "BLE001", "E722", "S110")
FIXES = {
    "C901": "too complex: split the function",
    "PLR0912": "too many branches: split the function or use a table",
    "PLR0913": "too many arguments: pass a dataclass or fewer values",
    "PLR0915": "too many statements: split the function",
    "BLE001": "blind except: catch the exceptions the code raises",
    "E722": "bare except: catch the exceptions the code raises",
    "S110": "except that passes: handle or re-raise the error",
}
TIMEOUT = 120
EXCLUDED = ("archive/", "external/", "reference/", "tools/cats/src-repo/")


class LintError(Exception):
    pass


@dataclass(frozen=True)
class Rise:
    path: str
    rule: str
    before: int
    after: int

    def message(self) -> str:
        return (
            f"{self.path}: {self.rule} findings rose from {self.before} at the base to {self.after} "
            f"({FIXES[self.rule]}; a new file starts at 0)"
        )


def graded(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    is_test = name.startswith("test_") or "/tests/" in f"/{path}"
    return path.endswith(".py") and not path.startswith(EXCLUDED) and not is_test


def lintable(text: str) -> bool:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            ast.parse(text)
    except SyntaxError:
        return False
    return not python_scope.is_jython(text)


def counts(ruff: Path, texts: Mapping[str, str], rules: Iterable[str] = RULES) -> dict[str, dict[str, int]]:
    rules = tuple(rules)
    found: dict[str, dict[str, int]] = {key: {} for key in texts}
    if not texts:
        return found
    with tempfile.TemporaryDirectory(prefix="lint-ratchet-") as tmp:
        names = {}
        for n, (key, text) in enumerate(texts.items()):
            name = Path(tmp) / f"f{n}.py"
            name.write_text(text, encoding="utf-8")
            names[str(name)] = key
        argv = [str(ruff), "check", "--isolated", "--no-cache", "--exit-zero", "--output-format", "json"]
        argv += ["--target-version", "py313", "--select", ",".join(rules), tmp]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError) as err:
            raise LintError(f"{ruff} could not run: {err}") from err
        if done.returncode != 0:
            raise LintError(f"ruff answered {done.returncode}: {done.stderr.strip()[:400]}")
        tally(done.stdout, names, rules, found)
    return found


def tally(out: str, names: Mapping[str, str], rules: tuple[str, ...], found: dict[str, dict[str, int]]) -> None:
    try:
        for item in json.loads(out or "[]"):
            code = item.get("code")
            owner = names.get(item.get("filename", ""))
            if code in rules and owner is not None:
                found[owner][code] = found[owner].get(code, 0) + 1
    except (ValueError, AttributeError, TypeError) as err:
        raise LintError(f"ruff's JSON could not be read: {err}: {out.strip()[:200]!r}") from err


def rises(ruff: Path, now: Mapping[str, str], was: Mapping[str, str | None]) -> list[Rise]:
    unreadable = {p for p, t in was.items() if t is not None and not lintable(t)}
    head = counts(ruff, {p: t for p, t in now.items() if lintable(t) and p not in unreadable})
    base = counts(ruff, {p: t for p, t in was.items() if t is not None and lintable(t)})
    out = []
    for path in sorted(head):
        for rule in RULES:
            before, after = base.get(path, {}).get(rule, 0), head[path].get(rule, 0)
            if after > before:
                out.append(Rise(path, rule, before, after))
    return out


def held(root: Path, ruff: Path, base: str, files: Iterable[str]) -> list[Rise]:
    names = [p for p in files if graded(p) and (root / p).is_file()]
    if not names:
        return []
    source = ratchet_base.sources(root, base)
    old = ratchet_base.texts(root, base, [source.get(p, p) for p in names])
    now = {p: (root / p).read_text(encoding="utf-8", errors="replace") for p in names}
    return rises(ruff, now, {p: old.get(source.get(p, p)) for p in names})


def check(root: Path, ruff: Path) -> list[Rise]:
    base = ratchet_base.resolve(root)
    return held(root, ruff, base, ratchet_base.changed(root, base, "*.py"))
