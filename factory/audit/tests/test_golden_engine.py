"""The golden engine list names every file the golden build runs, except the files that only report."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/agent")
import snapshot_outputs as S  # noqa: E402

ENTRIES = ("factory/pipeline/snapshot_outputs.py", "factory/pipeline/snapshot_golden.py")
SEARCH = ("factory/pipeline", "factory/agent", "tools/hartlib/src")
REPORT_ONLY = (
    "factory/pipeline/golden_counts.py",
    "factory/pipeline/golden_fingerprint.py",
    "factory/pipeline/golden_renames.py",
    "factory/pipeline/timing_rows.py",
    "tools/hartlib/src/hartlib/__init__.py",
    "tools/hartlib/src/hartlib/core/__init__.py",
    "tools/hartlib/src/hartlib/core/errors.py",
    "tools/hartlib/src/hartlib/root.py",
)  # why: they explain or compare a build, find the repo or define exceptions; none writes a byte of a cached output


def module_file(name: str) -> str | None:
    for folder in SEARCH:
        base = ROOT / folder / Path(*name.split("."))
        for found in (base.with_suffix(".py"), base / "__init__.py"):
            if found.is_file():
                return found.relative_to(ROOT).as_posix()
    return None


def imports(rel: str) -> set[str]:
    found: set[str] = set()
    package = next(Path(rel).relative_to(f) for f in SEARCH if rel.startswith(f"{f}/")).parents
    for node in ast.walk(ast.parse((ROOT / rel).read_text())):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            above = package[node.level - 1].parts if node.level else ()
            module = ".".join((*above, *filter(None, [node.module])))
            names = [f"{module}.{a.name}" for a in node.names]
        else:
            continue
        for name in names:
            parts = name.split(".")
            found.update(f for i in range(len(parts)) if (f := module_file(".".join(parts[: i + 1]))))
    return found


def closure() -> set[str]:
    seen: set[str] = set()
    todo = list(ENTRIES)
    while todo:
        rel = todo.pop()
        if rel not in seen:
            seen.add(rel)
            todo.extend(imports(rel))
    return seen


class GoldenEngineTest(unittest.TestCase):
    def test_every_imported_file_is_in_engine(self) -> None:
        missing = sorted(closure() - set(S.ENGINE) - set(REPORT_ONLY))
        self.assertEqual([], missing, "imported by the golden build, so add to ENGINE in snapshot_outputs.py")
        self.assertIn(S.GOLDEN_TOML, S.ENGINE)

    def test_engine_and_report_only_name_real_files(self) -> None:
        self.assertEqual([], [p for p in (*S.ENGINE, *REPORT_ONLY) if not (ROOT / p).is_file()])


if __name__ == "__main__":
    unittest.main()
