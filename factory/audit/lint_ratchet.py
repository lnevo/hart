"""The code card's lint counts per file (wiki/report-cards.md); no check fails on a rise."""

from __future__ import annotations

import ast
import json
import subprocess
import tempfile
import warnings
from collections.abc import Iterable, Mapping
from pathlib import Path

import python_scope

RULES = ("C901", "PLR0912", "PLR0913", "PLR0915", "BLE001", "E722", "S110")
TIMEOUT = 120
EXCLUDED = ("archive/", "external/", "reference/", "tools/cats/src-repo/")


class LintError(Exception):
    pass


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
