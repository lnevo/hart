# why: make ready's unit tests: the test files that use what the branch changed, directly or through imports, read from the code each run

from __future__ import annotations

import ast
import csv
import functools
import posixpath
import re
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from ship_base import PY, ShipError, clean_env, paths, say
from ship_tidy import SUBMODULES

RUNNER = "factory/agent/run_tests.py"
OPS_VENV = "ops/hart-ops/.venv"
SKIP = ("archive/", "external/", "reference/", "media/")
CODE = (".py", ".sh", ".js", ".mjs")
TOKEN = re.compile(r"[\w.\-]+(?:/[\w.\-]+)*")
TEST_FILE = re.compile(r"test_.*\.py")
DOCSTRING_OWNERS = (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)


def is_test(path: str) -> bool:
    return bool(TEST_FILE.fullmatch(posixpath.basename(path)))


class Import(NamedTuple):
    level: int
    module: str
    names: tuple[str, ...] = ()


class Facts(NamedTuple):
    imports: tuple[Import, ...]
    strings: tuple[str, ...]


def joined(node: ast.expr) -> str:
    # why: ROOT / "a" / "b.py" gives a/b.py
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = joined(node.left), joined(node.right)
        return posixpath.join(left, right) if left and right else right
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def import_call(node: ast.Call) -> str:
    called = getattr(node.func, "attr", getattr(node.func, "id", ""))
    return joined(node.args[0]) if called in ("import_module", "__import__") and node.args else ""


def python_facts(tree: ast.Module) -> Facts:
    nodes = list(ast.walk(tree))
    bodies = [n.body for n in nodes if isinstance(n, DOCSTRING_OWNERS) and n.body]
    docs = {id(b[0].value) for b in bodies if isinstance(b[0], ast.Expr)}
    imports: list[Import] = []
    strings: list[str] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            imports += [Import(0, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports.append(Import(node.level, node.module or "", tuple(a.name for a in node.names)))
        elif isinstance(node, ast.Call) and (name := import_call(node)):
            imports.append(Import(0, name))
        elif isinstance(node, (ast.BinOp, ast.Constant)) and id(node) not in docs and (text := joined(node)):
            strings.append(text)
    return Facts(tuple(imports), tuple(strings))


def closure(start: str, step: Callable[[str], Iterable[str]]) -> set[str]:
    seen, todo = {start}, [start]
    while todo:
        new = set(step(todo.pop())) - seen
        seen |= new
        todo += new
    return seen


class Graph:
    def __init__(self, repo: Path, changed: Iterable[str]) -> None:
        self.repo = repo
        # why: mode 100...: no links or submodule pins; a deleted file stays findable, so a test that names it is chosen
        listed = [e.split("\t", 1) for e in paths(repo, "ls-files", "-s")]
        self.files = {p for meta, p in listed if meta.startswith("100") and not p.startswith(SKIP)}
        self.known = self.files | {p for p in changed if not p.startswith(SKIP)}
        self.by_name: defaultdict[str, list[str]] = defaultdict(list)
        self.by_module: defaultdict[str, list[str]] = defaultdict(list)
        for p in sorted(self.known):
            self.by_name[posixpath.basename(p)].append(p)
            if p.endswith(".py"):
                parts = p.removesuffix(".py").removesuffix("/__init__").split("/")
                for i in range(len(parts)):
                    self.by_module[".".join(parts[i:])].append(p)
        self.facts = functools.cache(self._facts)
        self.imports = functools.cache(self._imports)
        self.names = functools.cache(self._names)

    def tests(self) -> list[str]:
        with (self.repo / "factory/ci/unit_folders.csv").open(encoding="utf-8", newline="") as f:
            folders = {row["folder"] for row in csv.DictReader(f)}
        return sorted(p for p in self.files if posixpath.dirname(p) in folders and is_test(p))

    def _facts(self, path: str) -> Facts:
        if path not in self.files or not path.endswith(CODE):
            return Facts((), ())
        text = (self.repo / path).read_text(encoding="utf-8", errors="replace")
        try:
            return python_facts(ast.parse(text)) if path.endswith(".py") else Facts((), (text,))
        except SyntaxError:
            return Facts((), (text,))

    def modules(self, name: str, here: str) -> set[str]:
        found = self.by_module.get(name, [])
        near = [p for p in found if posixpath.dirname(p) == posixpath.dirname(here)]
        return set(near or found)

    def _imports(self, path: str) -> set[str]:
        out: set[str] = set()
        for level, module, names in self.facts(path).imports:
            if level:
                base = posixpath.normpath(posixpath.join(posixpath.dirname(path), *[".."] * (level - 1)))
                base = posixpath.join(base, module.replace(".", "/")) if module else base
                stems = [base, *(f"{base}/{n}" for n in names)]
                out |= {f for s in stems for f in (f"{s}.py", f"{s}/__init__.py")} & self.known
                continue
            parts = module.split(".")
            if len(parts) > 1:
                out |= {p for p in self.modules(parts[0], path) if p.endswith("/__init__.py")}
            for i in range(min(2, len(parts)), len(parts) + 1):
                out |= self.modules(".".join(parts[:i]), path)
            out |= {p for n in names for p in self.by_module.get(f"{module}.{n}", ())}
        return out - {path}

    def _names(self, path: str) -> set[str]:
        # why: the repo files a file names by path, by the end of a path, or by a bare file name
        found = {t for s in self.facts(path).strings for t in TOKEN.findall(s)}
        tokens = {t.lstrip("./") if t.startswith(("./", "../")) else t for t in found}
        out: set[str] = set()
        for token in tokens:
            base = posixpath.basename(token)
            same = self.by_name.get(base, [])
            if token in self.known:
                out.add(token)
            elif "." not in base and base != "Makefile":
                continue
            elif "/" in token:
                out |= {p for p in same if p.endswith("/" + token)}
            elif len(same) == 1:
                out |= set(same)
            else:  # why: several files share the name: the one whose folder is named too, or the one beside it
                out |= {p for p in same if posixpath.dirname(p) in tokens | {posixpath.dirname(path)}}
        return out - {path}

    def used_by(self, path: str) -> set[str]:
        return self.imports(path) | self.names(path)

    def helpers(self, path: str) -> set[str]:
        near = self.imports(path) | {p for p in self.names(path) if p.endswith(CODE)}
        return {p for p in near if "/tests/" in p and not is_test(p)}

    def uses(self, test: str) -> set[str]:
        # why: past the test and its helpers only imports count: following names too joins most of the repo together
        own = closure(test, self.helpers)
        near = own.union(*(self.used_by(p) for p in own))
        return near.union(*(closure(p, lambda f: () if is_test(f) else self.imports(f)) for p in near - own))


def changed_files(repo: Path, base: str) -> set[str]:
    return set(paths(repo, "diff", "--name-only", "--no-renames", base, "HEAD"))


def docs_only(changed: set[str]) -> bool:
    return all(p.endswith(".md") for p in changed)


def chosen_tests(repo: Path, base: str) -> list[str]:
    changed = changed_files(repo, base)
    if docs_only(changed):
        return []
    graph = Graph(repo, changed)
    return [t for t in graph.tests() if graph.uses(t) & changed]


def nearby_tests(repo: Path, base: str) -> list[str]:
    # why: the fallback reads no code: the nearest folder up with a tests/ folder, else the whole top-level folder
    changed = changed_files(repo, base)
    if docs_only(changed):
        return []
    listed = [p for p in paths(repo, "ls-files") if not p.startswith(SKIP) and is_test(p)]
    tests = [p for p in listed if posixpath.basename(posixpath.dirname(p)) == "tests"]
    owners = {posixpath.dirname(posixpath.dirname(p)) for p in tests}
    areas: set[str] = set()
    for path in changed:
        ups = [p.as_posix() for p in PurePosixPath(path).parents][:-1]
        if ups:
            areas.add(next((up for up in ups if up in owners), ups[-1]))
    return [p for p in tests if any(p.startswith(f"{area}/") for area in areas)]


def no_submodule(repo: Path) -> list[str]:
    return [rel for rel in SUBMODULES if not (repo / rel / ".git").exists()]


def lacking(repo: Path, tests: list[str]) -> str:
    # why: every chosen test runs; which ones need the submodule or the ops packages is not guessed
    build = {rel: "make wt-submodules" for rel in no_submodule(repo)}
    if any(t.startswith("ops/hart-ops/tests/") for t in tests) and not (repo / OPS_VENV / "bin/python").is_file():
        pip = f"{OPS_VENV}/bin/pip install -r ops/hart-ops/requirements.txt"
        build[OPS_VENV] = f"python3 -m venv {OPS_VENV} && {pip}"
    return "".join(f"\n{rel} is missing here and may be why: {command}" for rel, command in build.items())


def run_files(repo: Path, tests: list[str]) -> int:
    return subprocess.run([PY, RUNNER, *tests], cwd=repo, env=clean_env()).returncode


def unit_tests(repo: Path, base: str, init: Callable[[], None]) -> None:
    why_run = "use what this change touches, directly or through imports"
    try:
        tests = chosen_tests(repo, base)
    except Exception as exc:  # why: a fault in the choice never stops a ship; a failing test does
        fault = f"{type(exc).__name__}: {exc}"
        try:
            tests = nearby_tests(repo, base)
        except Exception as again:
            say(f"warning: unit tests: could not choose them, so none ran ({fault}; {type(again).__name__}: {again})")
            return
        say(f"warning: unit tests: the choice failed ({fault}); falling back to the tests/ folders near the change")
        why_run = "are in the tests/ folders near the change (fallback)"
    if not tests:
        say("unit tests: none to run for this change")
        return
    try:
        init()
    except Exception as exc:
        say(f"warning: unit tests: could not prepare the checkout, so none ran ({type(exc).__name__}: {exc})")
        return
    say(f"unit tests: {len(tests)} file(s) {why_run}")
    began = time.monotonic()
    code = run_files(repo, tests)
    if code == 1:
        why = lacking(repo, tests)
        raise ShipError(f"unit tests: failed, so nothing was pushed; the files and the rerun command are above{why}")
    if code:
        raise ShipError(f"unit tests: the run did not finish (exit {code}), so nothing was pushed")
    say(f"unit tests: passed in {time.monotonic() - began:.0f} s")
