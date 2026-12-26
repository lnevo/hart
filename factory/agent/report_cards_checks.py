"""What the code grader reads, as at 91d292562^: wiki/report-cards.md"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

EXCLUDED = ("archive/", "external/", "reference/", "tools/cats/src-repo/")
Habit = Literal["lost-cause", "dated-note", "source-asserts", "import-exit", "exec-parts", "root-climb", "path-edit"]
PATH_HELPER = "tools/hartlib/src/hartlib/root.py"
JYTHON = {"jmri", "java", "javax"}
STANDARD_LINE = ast.unparse(
    ast.parse(
        'sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents '
        'if (p / "tools/hartlib/src").is_dir()][:1] '
        'or sys.exit(f"no tools/hartlib/src above {__file__}")'
    )
)
DATED_NOTE = re.compile(r"owner,?\s*20\d\d-\d\d-\d\d", re.I)
PY2_LOST_CAUSE = re.compile(r"\braise\b[^\n]*\b(?:str\(\w+\)|\{\w+[^}]*\})[^\n]*\bfrom\s+None\b")
PY2_EXEC = re.compile(r"^\s*(?:exec\b|.*\bglobals\(\)\.update\()", re.M)
IMPORT_NAME = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+(\([^)]*\)|[\w., \t*]+)|import\s+([\w., ]+))", re.M)
FILE_NAME = re.compile(r"""["'/\\]([A-Za-z_]\w*)\.py["']""")


def _names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def lost_causes(tree: ast.AST) -> int:
    found: set[int] = set()
    for handler in ast.walk(tree):
        if not isinstance(handler, ast.ExceptHandler) or not handler.name:
            continue
        for node in (n for stmt in handler.body for n in ast.walk(stmt)):
            if (
                isinstance(node, ast.Raise)
                and isinstance(node.cause, ast.Constant)
                and node.cause.value is None
                and node.exc is not None
                and handler.name in _names(node.exc)
            ):
                found.add(id(node))
    return len(found)


def dated_notes(text: str) -> int:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return len(DATED_NOTE.findall(text))
    kinds = {
        tokenize.COMMENT,
        tokenize.STRING,
        *([tokenize.FSTRING_MIDDLE] if hasattr(tokenize, "FSTRING_MIDDLE") else []),
    }
    return sum(len(DATED_NOTE.findall(t.string)) for t in tokens if t.type in kinds)


def is_test(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("test_") or "/tests/" in f"/{rel}"


READERS = ("read_text", "read", "source", "getsource")


def _source_vars(tree: ast.Module) -> set[str]:
    py_names = {
        t.id
        for node in tree.body
        if isinstance(node, ast.Assign) and ".py" in ast.unparse(node.value)
        for t in node.targets
        if isinstance(t, ast.Name)
    }
    funcs: set[str] = set()

    def is_source(expr: ast.AST) -> bool:
        calls = [c for c in ast.walk(expr) if isinstance(c, ast.Call)]
        called = {c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "") for c in calls}
        if called & funcs:
            return True
        return bool(called & set(READERS)) and (".py" in ast.unparse(expr) or bool(_names(expr) & py_names))

    defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for _ in range(2):
        funcs |= {
            d.name
            for d in defs
            if any(isinstance(r, ast.Return) and r.value is not None and is_source(r.value) for r in ast.walk(d))
        }
    found: set[str] = set(funcs)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and is_source(node.value):
            for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(t, ast.Name):
                    found.add(t.id)
                elif isinstance(t, ast.Attribute):
                    found.add(t.attr)
    return found


def _refers(node: ast.AST, names: set[str]) -> bool:
    return any(
        (isinstance(n, ast.Name) and n.id in names) or (isinstance(n, ast.Attribute) and n.attr in names)
        for n in ast.walk(node)
    )


def source_asserts(tree: ast.Module) -> int:
    sources = _source_vars(tree)
    total = text_checks = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith("assert"):
            total += 1
            if node.func.attr in ("assertIn", "assertNotIn") and len(node.args) >= 2 and _refers(node.args[1], sources):
                text_checks += 1
        elif isinstance(node, ast.Assert):
            total += 1
            test = node.test.operand if isinstance(node.test, ast.UnaryOp) else node.test
            if (
                isinstance(test, ast.Compare)
                and any(isinstance(op, (ast.In, ast.NotIn)) for op in test.ops)
                and any(_refers(c, sources) for c in test.comparators)
            ):
                text_checks += 1
    return text_checks if sources and text_checks * 2 > total else 0


def _is_main_guard(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and "__name__" in _names(node.test)
        and "__main__" in ast.unparse(node.test)
    )


def _is_exit(node: ast.AST) -> bool:
    if isinstance(node, ast.Raise) and node.exc is not None:
        exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
        return isinstance(exc, ast.Name) and exc.id == "SystemExit"
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "exit"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "sys"
    )


def _is_hartlib_bootstrap(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        return False
    target = node.targets[0]
    return (
        isinstance(target, ast.Subscript)
        and isinstance(target.value, ast.Attribute)
        and target.value.attr == "path"
        and isinstance(target.value.value, ast.Name)
        and target.value.value.id == "sys"
    )


def import_exits(tree: ast.AST) -> int:
    count = 0

    def visit(node: ast.AST) -> None:
        nonlocal count
        for child in ast.iter_child_nodes(node):
            if _is_main_guard(child) or (
                isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == "main"
            ):
                continue
            if _is_hartlib_bootstrap(child):
                continue
            if _is_exit(child):
                count += 1
            visit(child)

    visit(tree)
    return count


def exec_parts(tree: ast.AST) -> int:
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if (isinstance(f, ast.Name) and f.id == "exec") or (
            isinstance(f, ast.Attribute)
            and f.attr == "update"
            and isinstance(f.value, ast.Call)
            and isinstance(f.value.func, ast.Name)
            and f.value.func.id == "globals"
        ):
            count += 1
    return count


def _is_sys_path(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "path"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    )


def _imports_jython(node: ast.AST) -> bool:
    if not isinstance(node, (ast.Import, ast.ImportFrom)):
        return False
    mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
    return any(m.split(".")[0] in JYTHON for m in mods)


def _file_aliases(assigns: list[ast.Assign | ast.AnnAssign]) -> set[str]:
    names = {"__file__"}
    for _ in range(2):
        for stmt in assigns:
            if stmt.value is not None and _names(stmt.value) & names:
                names |= {
                    t.id
                    for t in (stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target])
                    if isinstance(t, ast.Name)
                }
    return names


def _climb_base(node: ast.AST, inner: set[int]) -> ast.AST | None:
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents":
        index = node.slice
        if isinstance(index, ast.Constant) and type(index.value) is int and index.value > 0:
            return node.value.value
        return None
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "parent"
        and id(node) not in inner
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "parent"
    ):
        below: ast.AST = node.value
        while isinstance(below, ast.Attribute) and below.attr == "parent":
            inner.add(id(below))
            below = below.value
        return below
    return None


def _path_edit(node: ast.AST) -> int:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr in ("insert", "append", "extend") and _is_sys_path(node.func.value)
    if isinstance(node, ast.Assign):
        return (
            any(_is_sys_path(t) or (isinstance(t, ast.Subscript) and _is_sys_path(t.value)) for t in node.targets)
            and ast.unparse(node) != STANDARD_LINE
        )
    if isinstance(node, ast.AugAssign):
        return _is_sys_path(node.target)
    return 0


def climbs_and_edits(tree: ast.Module, rel: str = "") -> tuple[int, int]:
    if any(map(_imports_jython, tree.body)):
        return 0, 0
    edits = 0
    assigns: list[ast.Assign | ast.AnnAssign] = []
    climbed: list[ast.AST] = []
    inner: set[int] = set()
    for node in ast.walk(tree):
        if _imports_jython(node) and rel.startswith("jmri/") and not is_test(rel):
            return 0, 0
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            assigns.append(node)
        base = _climb_base(node, inner)
        if base is not None:
            climbed.append(base)
        edits += _path_edit(node)
    assigns.sort(key=lambda a: (a.lineno, a.col_offset))
    aliases = _file_aliases(assigns)
    return sum(1 for base in climbed if _names(base) & aliases), edits


def imported_stems(texts: Mapping[str, str]) -> set[str]:
    stems: set[str] = set()
    for text in texts.values():
        for frm, names, imp in IMPORT_NAME.findall(text):
            parts = [frm, *re.sub(r"#[^\n]*", "", names).strip("() \t").split(",")] if frm else imp.split(",")
            for name in (n for p in parts if p.split() for n in p.split()[0].split(".")):
                if name.isidentifier():
                    stems.add(name)
        stems.update(FILE_NAME.findall(text))
    return stems


def count_file(rel: str, text: str, imported: bool) -> dict[str, int]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        counts = {
            "lost-cause": len(PY2_LOST_CAUSE.findall(text)),
            "dated-note": len(DATED_NOTE.findall(text)),
            "exec-parts": len(PY2_EXEC.findall(text)),
        }
    else:
        counts = {
            "lost-cause": lost_causes(tree),
            "dated-note": dated_notes(text),
            "source-asserts": source_asserts(tree) if is_test(rel) else 0,
            "import-exit": import_exits(tree) if imported else 0,
            "exec-parts": exec_parts(tree),
        }
        counts["root-climb"], counts["path-edit"] = climbs_and_edits(tree, rel)
        if rel == PATH_HELPER:
            counts["path-edit"] = 0
    return {h: n for h, n in counts.items() if n}


# why: the line limit of each graded kind; shell is lower, or no shell file would ever be near it
LIMITS = {".py": 800, ".js": 800, ".sh": 500}


def line_limit(path: str) -> int:
    return LIMITS[Path(path).suffix]


# why: third-party code at any depth is kept as it came (npm installs, vendor/ with its VENDOR.txt), never graded
VENDOR_DIRS = frozenset({"node_modules", "vendor"})


def in_scope(path: str) -> bool:
    kept = not path.startswith(EXCLUDED) and VENDOR_DIRS.isdisjoint(path.split("/")[:-1])
    return Path(path).suffix in LIMITS and kept


TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test_", re.M)


def module_stem(rel: str) -> str:
    path = Path(rel)
    return path.parent.name if path.name == "__init__.py" else path.stem
