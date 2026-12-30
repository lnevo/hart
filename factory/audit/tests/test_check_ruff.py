"""ruff.toml's target versions cover the files the hooks and the Windows apply run on an older Python."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_ruff as cr  # noqa: E402


class TargetVersionTests(unittest.TestCase):
    def test_cpython_the_windows_apply_runs_targets_its_python_312_or_older(self) -> None:
        import re
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        script = (ROOT / "tools/hosts/windows/apply_hart_package_local.ps1").read_text(encoding="utf-8")
        names = set(re.findall(r"([A-Za-z_]\w*\.py)\b", script))
        live = [
            line.strip()
            for line in (ROOT / "tools/hosts/live_paths.txt").read_text(encoding="utf-8").splitlines()
            if line.strip().endswith(".py")
        ]
        shipped = [p for p in cr.python_scope.cpython_files(ROOT, live) if Path(p).name in names]
        self.assertTrue(shipped)
        for path in shipped:
            with self.subTest(path=path):
                self.assertIn(targets.get(path), ("py39", "py310", "py311", "py312"))
        self.assertEqual(targets["tools/hartlib/**"], "py39")

    def test_what_the_hooks_run_or_load_targets_python_39_and_imports_nothing_newer_at_load(self) -> None:
        import ast
        import fnmatch
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        hooks = sorted(str(p.relative_to(ROOT)) for p in (ROOT / ".claude/hooks").glob("*.py"))
        hook_text = "".join((ROOT / h).read_text(encoding="utf-8") for h in hooks)
        run = ["factory/agent/worktree_mirrors.py", "factory/repo/orient.py"]
        run += ["ops/hart-ops/card_pipeline/private_name.py"]
        for path in run:
            self.assertIn(Path(path).stem, hook_text)
        search = [
            "factory/audit",
            "tools/hartlib/src",
            "factory/agent",
            "tools/ops",
            "factory",
            "factory/pipeline",
            ".claude/hooks",
        ]
        seen: set[str] = set()
        todo = hooks + run
        while todo:
            rel = todo.pop()
            if rel in seen:
                continue
            seen.add(rel)
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Import | ast.ImportFrom):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    with self.subTest(path=rel):
                        self.assertFalse({"tomllib"} & {n.split(".")[0] for n in names})
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
                elif isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                else:
                    continue
                for name in names:
                    for folder in [str(Path(rel).parent), *search]:
                        for cand in (
                            f"{folder}/{name.replace('.', '/')}.py",
                            f"{folder}/{name.replace('.', '/')}/__init__.py",
                        ):
                            if (ROOT / cand).is_file():
                                todo.append(cand)
        self.assertIn("factory/agent/worktree_list.py", seen)
        for rel in sorted(seen):
            with self.subTest(path=rel):
                self.assertTrue(any(fnmatch.fnmatch(rel, g) and v == "py39" for g, v in targets.items()))

    def test_no_factory_file_for_python_39_works_out_a_type_union_at_run_time(self) -> None:
        import ast
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        globs = [g for g, v in targets.items() if v == "py39" and g.startswith("factory/")]
        types = {"None", "bool", "bytes", "dict", "float", "int", "list", "set", "str", "tuple"}
        for path in sorted({p for g in globs for p in ROOT.glob(g)}):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            nodes = list(ast.walk(tree))
            notes = [n for node in nodes for n in (getattr(node, "annotation", None), getattr(node, "returns", None))]
            lazy = {id(n) for note in notes if note for n in ast.walk(note)}
            unions = [
                n for n in nodes if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) and id(n) not in lazy
            ]
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual([], [n.lineno for n in unions if {ast.unparse(n.left), ast.unparse(n.right)} & types])


if __name__ == "__main__":
    unittest.main()
