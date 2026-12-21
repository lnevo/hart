#!/usr/bin/env hart-python
"""Seven code habits in the tracked Python files, and comments, may not grow against the base commit.

    python3 factory/audit/check_habits.py      exit 1 when a count rose, 2 when there is no base commit

Counted per tracked CPython and Jython .py file (not archive/, external/, reference/, parked, tools/cats/src-repo/):
- lost-cause: `raise X(<err's text>) from None` inside `except ... as err`; a bare `from None` that drops no cause is fine.
- dated-note: a dated owner note such as "(owner, <date>)" with a real date in a comment or docstring; git and the wiki hold it.
- source-asserts: in a test file whose asserts mostly test the text of a .py file it read, each such assert.
- import-exit: `raise SystemExit` or `sys.exit(...)` outside `main()` and the `__main__` block, in a file others import.
- exec-parts: `exec(...)` or `globals().update(...)`, the ways a script loads its parts into its own namespace.
- root-climb: `.parents[N]` (N > 0) or `.parent.parent` on a path from `__file__` (any scope); hartlib.root finds the root.
- path-edit: a sys.path insert, append, extend or assignment other than exactly the standard hartlib line, or hartlib.root.use.
  Not counted: a file importing jmri, java or javax at top level, or anywhere in a non-test jmri/ file (tools/hartlib/README.md).

The base is ratchet_base.py's. A file fails when its count is above its own (or its rename source's) at the base,
so a new file with a habit fails; comments and docstring lines may move if their total holds. `# why:` is free.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import subprocess
import sys
import tokenize
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal, get_args

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import fingerprint  # noqa: E402
from hartlib.core.files import GitError, tracked_files  # noqa: E402

import ratchet_base  # noqa: E402
import scan_cache  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# what it reads: every tracked .py file (the step's quiet_inputs in factory/pipeline/checks.toml are these)
SCAN_GLOBS = ("**/*.py",)
EXCLUDED = ("archive/", "external/", "reference/", "tools/cats/src-repo/")
Habit = Literal["lost-cause", "dated-note", "source-asserts", "import-exit", "exec-parts", "root-climb", "path-edit"]
FIXES = {
    "root-climb": "take the root from hartlib.root",
    "path-edit": "use the standard hartlib line and hartlib.root.use",
}
PATH_HELPER = "tools/hartlib/src/hartlib/root.py"
JYTHON = {"jmri", "java", "javax"}
STANDARD_LINE = ast.unparse(
    ast.parse(
        'sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents '
        'if (p / "tools/hartlib/src").is_dir()][:1] '
        'or sys.exit(f"no tools/hartlib/src above {__file__}")'
    )
)
HABITS: tuple[str, ...] = get_args(Habit)
Counts = dict[str, dict[str, int]]

DATED_NOTE = re.compile(
    r"owner,?\s*20\d\d-\d\d-\d\d", re.I
)  # "(owner, 2026-...)", "owner 2026-...", "(owner, 2026-...: ...)"
# Python 2 (Jython) files ast cannot parse: the two habits a line can show
PY2_LOST_CAUSE = re.compile(r"\braise\b[^\n]*\b(?:str\(\w+\)|\{\w+[^}]*\})[^\n]*\bfrom\s+None\b")
PY2_EXEC = re.compile(r"^\s*(?:exec\b|.*\bglobals\(\)\.update\()", re.M)
IMPORT_NAME = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+(\([^)]*\)|[\w., \t*]+)|import\s+([\w., ]+))", re.M)
FILE_NAME = re.compile(r"""["'/\\]([A-Za-z_]\w*)\.py["']""")


DIRECTIVE = re.compile(r"#\s*(noqa|type:|pragma|pylint:|fmt:|ruff:|mypy:)")
WHY_COMMENT = re.compile(r"#\s*why:\s*\S")
DEFS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
CODING = re.compile(r"#.*coding[:=]")
WHY = "put the why in a `# why:` comment, a test named for the rule, the ruling page or ADR, or the commit message"


class HabitsError(Exception):
    """The files cannot be read; the message names which and why."""


def in_scope(rel: str) -> bool:
    return rel.endswith(".py") and not rel.startswith(EXCLUDED)


def _names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def lost_causes(tree: ast.AST) -> int:
    """Raises `from None` inside `except ... as name` whose new exception reads `name`."""
    found: set[int] = set()  # a raise inside nested handlers is one raise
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
    """Dated owner notes in comments and strings (docstrings among them); the whole text when it does not tokenize."""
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
    """Names (and self.attributes) bound to the text of a .py file: a read (read_text, read, inspect.getsource, a
    source() helper) of something that names a .py file, or a call of a function in the file that returns one."""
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
    for _ in range(2):  # a helper may call another helper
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
    """In a test file, the asserts that check a .py file's text for a substring; 0 unless they are most asserts."""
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
    """`sys.path[:0] = [...] or sys.exit(...)`: the standard line that finds hartlib, which may stop a script."""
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
    """Exits outside main(), the __main__ block and the hartlib bootstrap line."""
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
    """Module names some file imports, by an import statement or by naming the file (importlib, execfile)."""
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
    """The habit counts of one file, without the zeros."""
    try:
        tree = ast.parse(text)
    except SyntaxError:  # a Python 2 (Jython) file: line patterns only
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


def comments(text: str) -> list[tuple[int, str]]:
    try:
        found = [
            (t.start[0], t.string)
            for t in tokenize.generate_tokens(io.StringIO(text).readline)
            if t.type == tokenize.COMMENT
        ]
    except (tokenize.TokenError, SyntaxError):
        found = [(n, line.strip()) for n, line in enumerate(text.splitlines(), 1) if line.lstrip().startswith("#")]
    return [
        (n, s)
        for n, s in found
        if not (
            DIRECTIVE.match(s)
            or WHY_COMMENT.match(s)
            or (n == 1 and s.startswith("#!"))
            or (n <= 2 and CODING.match(s))
        )
    ]


def docstrings(text: str) -> dict[str, int]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    out: dict[str, int] = {}

    def visit(node: ast.AST, name: str) -> None:
        if isinstance(node, (ast.Module, *DEFS)):
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                out[name] = max(out.get(name, 0), doc.count("\n") + 1)
        for child in ast.iter_child_nodes(node):
            visit(child, f"{name}.{child.name}" if isinstance(child, DEFS) else name)

    visit(tree, "<module>")
    return out


POINTER = re.compile(r"(wiki|docs)/[\w./-]+\.md")
MODULE_FIX = "one line naming the ruling page, or put the purpose in the map desc (factory/pipeline/map/)"


def points_to_page(text: str, root: Path | str) -> bool:
    doc = ast.get_docstring(ast.parse(text), clean=False) or ""
    page = POINTER.search(doc)
    return "\n" not in doc and len(doc) <= 120 and page is not None and (Path(root) / page.group()).is_file()


def comment_growth(old: str, new: str, root: Path | str = ROOT) -> list[str]:
    before, after = comments(old), comments(new)
    out = []
    if len(after) > len(before):
        left = Counter(s for _, s in before)
        added = [n for n, s in after if not left[s] or left.subtract([s])]
        out.append(f"comments {len(before)} -> {len(after)}, new at line(s) {', '.join(map(str, added))}")
    was = docstrings(old)
    out += [
        f"docstring of {name} {was.get(name, 0)} -> {n} line(s)" + (f": {MODULE_FIX}" if name == "<module>" else "")
        for name, n in docstrings(new).items()
        if n > was.get(name, 0) and not (name == "<module>" and n == 1 and points_to_page(new, root))
    ]
    return out


def committed(root: Path | str, ref: str, rel: str) -> str:
    try:
        done = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{rel}"], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def docstring_lines(text: str, root: Path | str) -> dict[str, int]:
    found = docstrings(text)
    if found.get("<module>") == 1 and points_to_page(text, root):
        found["<module>"] = 0
    return found


def comment_rises(
    root: Path,
    changed: Iterable[str],
    now: Mapping[str, str],
    was: Mapping[str, str],
    source: Mapping[str, str] | None = None,
) -> list[str]:
    renamed = source or {}
    files = sorted(set(changed) - {old for old in renamed.values() if old not in now})

    def base(rel: str) -> str:
        return was.get(renamed.get(rel, rel), "")

    out = []
    count_now = {rel: len(comments(now.get(rel, ""))) for rel in files}
    count_was = {rel: len(comments(base(rel))) for rel in files}
    for rel in ratchet_base.rises(count_now, count_was):
        out += [f"{rel}: {p}" for p in comment_growth(base(rel), now.get(rel, ""), root) if p.startswith("comments ")]
    doc_now = {f"{rel}\0{name}": n for rel in files for name, n in docstring_lines(now.get(rel, ""), root).items()}
    doc_was = {f"{rel}\0{name}": n for rel in files for name, n in docstring_lines(base(rel), root).items()}
    for key, (a, b) in ratchet_base.rises(doc_now, doc_was).items():
        rel, name = key.split("\0")
        out.append(f"{rel}: docstring of {name} {a} -> {b} line(s)" + (f": {MODULE_FIX}" if name == "<module>" else ""))
    return out


def read_texts(root: Path, files: Iterable[str]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for rel in files:
        path = root / rel
        if not path.is_file():  # tracked, deleted, not yet staged
            continue
        try:
            texts[rel] = path.read_text(encoding="utf-8", errors="replace")
        except OSError as err:
            raise HabitsError(f"cannot read {rel}: {err}") from err
    return dict(sorted(texts.items()))


def cached_count(cache: scan_cache.ScanCache | None, rel: str, text: str, imported: bool) -> dict[str, int]:
    if cache is None:
        return count_file(rel, text, imported)
    key = fingerprint.key(rel, str(imported), text)
    hit = cache.get(key)
    if isinstance(hit, dict):
        return hit
    counts = count_file(rel, text, imported)
    cache.put(key, counts)
    return counts


def count_texts(
    texts: Mapping[str, str],
    known: Counts | None = None,
    same: Iterable[str] = (),
    cache: scan_cache.ScanCache | None = None,
) -> Counts:
    stems = imported_stems(texts)
    reuse = set(same) if known is not None else set()
    out = {
        rel: (known or {}).get(rel, {}) if rel in reuse else cached_count(cache, rel, text, Path(rel).stem in stems)
        for rel, text in texts.items()
    }
    return {rel: c for rel, c in out.items() if c}


def head_texts(root: Path = ROOT) -> dict[str, str]:
    try:
        files = tracked_files(root, *(f":(glob){g}" for g in SCAN_GLOBS))
    except GitError as err:
        raise HabitsError(str(err)) from err
    return read_texts(root, (f for f in files if in_scope(f)))


def scan(root: Path = ROOT) -> Counts:
    return count_texts(head_texts(root))


def base_texts(root: Path, base: str, now: Mapping[str, str]) -> tuple[dict[str, str], list[str]]:
    changed = [rel for rel in ratchet_base.changed(root, base, "*.py") if in_scope(rel)]
    was = {rel: text for rel, text in now.items() if rel not in set(changed)}
    was.update({rel: text for rel, text in ratchet_base.texts(root, base, changed).items() if text is not None})
    return dict(sorted(was.items())), changed


def habit_rises(now: Counts, was: Counts, source: Mapping[str, str] | None = None) -> list[str]:
    source = source or {}
    out = []
    for habit in HABITS:
        fix = f" ({FIXES[habit]}, tools/hartlib/README.md)" if habit in FIXES else ""
        for rel, c in sorted(now.items()):
            a, b = was.get(source.get(rel, rel), {}).get(habit, 0), c.get(habit, 0)
            if b > a:
                out.append(f"{rel}: {habit} {a} -> {b}{fix}")
    return out


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0]).parse_args(argv)
    try:
        base = ratchet_base.resolve(root)
        texts = head_texts(root)
        was_texts, changed = base_texts(root, base, texts)
        source = ratchet_base.sources(root, base) if changed else {}
    except ratchet_base.BaseError as err:
        print(f"check_habits: {err}", file=sys.stderr)
        return 2
    except HabitsError as err:
        print(f"FAIL {err}")
        return 1
    cache = scan_cache.ScanCache("habits", Path(__file__))
    now = count_texts(texts, cache=cache)
    stems_now, stems_was = imported_stems(texts), imported_stems(was_texts)
    same = [
        rel
        for rel in was_texts
        if rel not in set(changed) and (Path(rel).stem in stems_now) == (Path(rel).stem in stems_was)
    ]
    was = count_texts(was_texts, now, same, cache)
    cache.save()
    rises = habit_rises(now, was, source)
    for line in rises:
        print(
            f"FAIL more than at the base ({base[:12]}): {line} (fix the new ones; each file is held to its own "
            f"count, so code moved into a new file brings none of it)"
        )
    grown = comment_rises(root, changed, texts, was_texts, source)
    for line in grown:
        print(f"FAIL more comments than at the base: {line} ({WHY})")
    import tests_held

    hartlib.root.use("factory/ci")
    import trim_coverage

    probes = tests_held.Probes(lambda: trim_coverage.held(root, base), lambda: tests_held.named_files(root, base))
    held = tests_held.problems(texts, was_texts, changed, source, probes)
    print("".join(f"FAIL {line}\n" for line in held), end="")
    if rises or grown or held:
        return 1
    total = {h: sum(c.get(h, 0) for c in now.values()) for h in HABITS}
    print(f"OK: no habit count rose since {base[:12]} (" + ", ".join(f"{h} {n}" for h, n in total.items()) + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
