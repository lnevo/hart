"""Whether Python code on a command line lands a PR, for subagent_land.py.

The code is parsed, never run. Text it holds (a string, a comment, file text it writes) is data. What counts is a
command it starts, a use of a repo module that lands, and code it runs that the text does not show. Each command goes
back to the shell reading (`Judge`), with UNSEEN in place of a value the code does not show.
"""

from __future__ import annotations

import ast
import shlex
import sys
import warnings
from collections.abc import Callable, Iterator, Sequence
from typing import NamedTuple

import land_words

UNSEEN = "$UNSEEN"
# why: Judge(command text, the text that decides a word nobody can read)
Judge = Callable[[str, str], bool]
RUN_MODULES = {"subprocess", "pty", "runpy", "importlib", "imp", "builtins", "ctypes", "code", "codeop", "pdb", "bdb"}
RUN_MODULES |= {"pickle", "marshal", "multiprocessing", "socket", "http", "urllib", "webbrowser", "posix", "timeit"}
RUN_MODULES |= {"cProfile", "profile", "trace", "doctest", "xmlrpc", "_posixsubprocess", "shelve"}
OS_RUNS = ("os.system", "os.popen", "os.exec", "os.spawn", "os.posix_spawn")
STARTS = ("subprocess.", *OS_RUNS, "pty.spawn", "asyncio.create_subprocess")
# why: read by name, these start nothing: subprocess.PIPE, urllib.parse.quote
HARMLESS = {"PIPE", "STDOUT", "DEVNULL", "CompletedProcess", "SubprocessError", "CalledProcessError", "TimeoutExpired"}
HARMLESS |= {"list2cmdline", "parse", "error"}
CODE = {"exec", "eval", "compile"}
IMPORTS = {"__import__", "importlib.import_module"}
HIDDEN = {"sys.modules", "globals", "locals", "vars", "__builtins__", "breakpoint"}
LANDING = {
    "ship": {"main", "merge_command"},
    "ship_merge": {"land", "land_wait", "after_green", "await_merge"},
    "lanes": {"main", "takeover"},
    "lead_takeover": {"takeover"},
    "housekeeping": {"main", "run_all", "tidy", "prune_branches"},
}
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ())) | {"__future__"}


class Program(NamedTuple):
    code: str
    argv: Sequence[str] = ()
    fed: str = ""


class Reader:
    def __init__(self, program: Program, tree: ast.Module, judge: Judge) -> None:
        self.judge = judge
        self.argv = list(program.argv)
        self.names: dict[str, str] = {}
        self.values: dict[str, ast.expr] = {}
        self.foreign = False
        self.nodes = list(ast.walk(tree))
        self.read_imports()
        self.read_values()
        self.pieces = [p for node in self.nodes for p in self.texts(node)]
        self.around = "\n".join([program.code, program.fed, *self.argv, " ".join(self.argv), *self.pieces])

    def read_imports(self) -> None:
        for node in self.nodes:
            if isinstance(node, ast.Import):
                pairs = [
                    (a.asname or a.name.split(".")[0], a.name if a.asname else a.name.split(".")[0]) for a in node.names
                ]
            elif isinstance(node, ast.ImportFrom):
                pairs = [(a.asname or a.name, f"{node.module or ''}.{a.name}") for a in node.names]
            else:
                continue
            self.names.update(pairs)
            self.foreign = self.foreign or any(full.split(".")[0] not in STDLIB for _name, full in pairs)

    def read_values(self) -> None:
        bound: list[str] = []
        for node in self.nodes:
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                bound.append(node.id)
            elif isinstance(node, ast.arg):
                bound.append(node.arg)
        for node in self.nodes:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if bound.count(name) == 1:
                    self.values[name] = node.value

    def dotted(self, node: ast.AST, depth: int = 0) -> str:
        if isinstance(node, ast.Attribute):
            head = self.dotted(node.value, depth)
            return f"{head}.{node.attr}" if head else ""
        if not isinstance(node, ast.Name):
            return ""
        if node.id in self.names:
            return self.names[node.id]
        value = self.values.get(node.id)
        if isinstance(value, (ast.Name, ast.Attribute)) and depth < 5:
            return self.dotted(value, depth + 1)
        return node.id

    def fold(self, node: ast.AST | None, depth: int = 0) -> object:
        # why: a str, a list, or None for a value the code does not show
        if node is None or depth > 20:
            return None
        if isinstance(node, ast.Constant):
            return node.value.decode("utf-8", "replace") if isinstance(node.value, bytes) else str(node.value)
        if isinstance(node, ast.Name):
            return self.fold(self.values.get(node.id), depth + 1)
        if isinstance(node, ast.JoinedStr):
            return "".join(str(self.fold(v, depth + 1) or UNSEEN) for v in node.values)
        if isinstance(node, ast.FormattedValue):
            return self.fold(node.value, depth + 1) if node.conversion == -1 and not node.format_spec else None
        if isinstance(node, (ast.List, ast.Tuple)):
            return self.fold_list(node.elts, depth)
        if isinstance(node, ast.BinOp):
            return self.fold_binary(node, depth)
        if isinstance(node, ast.Subscript):
            return self.fold_slice(node, depth)
        if isinstance(node, ast.Call):
            return self.fold_call(node, depth)
        return "python3" if self.dotted(node) == "sys.executable" else None

    def fold_list(self, items: Sequence[ast.expr], depth: int) -> list[str]:
        out: list[str] = []
        for item in items:
            starred = isinstance(item, ast.Starred)
            value = self.fold(item.value if starred else item, depth + 1)
            if starred and isinstance(value, list):
                out += value
            else:
                out.append(value if isinstance(value, str) else UNSEEN)
        return out

    def fold_binary(self, node: ast.BinOp, depth: int) -> object:
        left, right = self.fold(node.left, depth + 1), self.fold(node.right, depth + 1)
        if not isinstance(node.op, ast.Add):
            return None
        if isinstance(left, list) or isinstance(right, list):
            return [*(left if isinstance(left, list) else [UNSEEN]), *(right if isinstance(right, list) else [UNSEEN])]
        return None if left is None and right is None else f"{left or UNSEEN}{right or UNSEEN}"

    def fold_slice(self, node: ast.Subscript, depth: int) -> object:
        value, at = self.fold(node.value, depth + 1), node.slice
        parts = (at.lower, at.upper, at.step) if isinstance(at, ast.Slice) else (at,)
        try:
            spots = [None if p is None else ast.literal_eval(p) for p in parts]
            return value[slice(*spots) if isinstance(at, ast.Slice) else spots[0]] if value else None  # type: ignore[index]
        except (ValueError, TypeError, IndexError, SyntaxError):
            return None

    def fold_call(self, node: ast.Call, depth: int) -> object:
        name, args = self.dotted(node.func), [self.fold(a, depth + 1) for a in node.args]
        if name == "shlex.split" and args and isinstance(args[0], str):
            return shlex.split(args[0])
        if name in ("str", "list", "tuple") and args:
            return args[0]
        if name == "chr" and args and str(args[0]).isdigit():
            return chr(int(str(args[0])))
        if not isinstance(node.func, ast.Attribute):
            return None
        held = self.fold(node.func.value, depth + 1)
        if node.func.attr == "join" and isinstance(held, str) and args and isinstance(args[0], list):
            return held.join(args[0])
        if not isinstance(held, str) or node.func.attr in ("encode", "decode"):
            return held if isinstance(held, str) else None
        if node.func.attr in ("split", "replace", "strip", "lower", "format"):
            try:
                return getattr(held, node.func.attr)(*args) if None not in args else None
            except (TypeError, ValueError, LookupError, AttributeError):
                return None
        return None

    def texts(self, node: ast.AST) -> Iterator[str]:
        # why: the strings and word lists the code holds, joined as they would run; f(r, "gh", "pr") counts as a list
        if isinstance(node, ast.Call):
            shown = [v for v in (self.fold(a) for a in node.args) if isinstance(v, str)]
            yield shlex.join(shown)
            yield shlex.join([self.dotted(node.func).rsplit(".", 1)[-1], *shown])
        elif isinstance(node, (ast.Constant, ast.BinOp, ast.JoinedStr, ast.List, ast.Tuple)):
            value = self.fold(node)
            if value:
                yield shlex.join(value) if isinstance(value, list) else str(value)

    def ran(self, value: object, fed: str = "") -> bool:
        text = shlex.join(value).replace(f"'{UNSEEN}'", UNSEEN) if isinstance(value, list) else value
        return self.judge(f"{text}{fed}" if text else UNSEEN, self.around)

    def doubt(self) -> bool:
        return land_words.named(self.around)

    def call_lands(self, node: ast.Call) -> bool:
        name = self.dotted(node.func)
        module, _, leaf = name.rpartition(".")
        if module.rsplit(".", 1)[-1] in LANDING:
            return self.repo_call(module.rsplit(".", 1)[-1], leaf, node)
        if name.startswith(STARTS) and leaf not in HARMLESS:
            return self.start_lands(node)
        if name in CODE:
            value = self.fold(node.args[0]) if node.args else None
            held = lands(Program(value, self.argv), self.judge) if isinstance(value, str) else None
            return self.doubt() if held is None else held
        if name in IMPORTS or name.startswith("importlib."):
            return self.doubt()
        return False

    def start_lands(self, node: ast.Call) -> bool:
        given = [*node.args, *(k.value for k in node.keywords if k.arg in ("args", "cmd", "input", None))]
        values = [self.fold(a.value if isinstance(a, ast.Starred) else a) for a in given]
        shown = [v for v in values if isinstance(v, str)]
        # why: os.execlp(file, *args) and os.spawnvp(mode, file, args) put the program after or beside its words
        runs = (
            [v for v in values if isinstance(v, list)]
            + [[v] if " " not in v else v for v in shown]
            + [shown, shown[1:]]
        )
        # why: a shell or interpreter given a stdin runs what it reads there; the extra word stands for that text
        fed = f" {UNSEEN}" if any(k.arg == "stdin" for k in node.keywords) else ""
        return any(self.ran(v, fed) for v in runs if v) or (not values or values[0] is None) and self.ran(None)

    def repo_call(self, module: str, leaf: str, node: ast.Call) -> bool:
        if leaf not in LANDING[module]:
            return False
        if leaf != "main":
            return True
        value = self.fold(node.args[0]) if node.args else self.argv or [UNSEEN]
        return self.ran(["python3", f"{module}.py", *(value if isinstance(value, list) else [UNSEEN])])

    def loose(self) -> bool:
        # why: a runner, a repo module that lands or a hidden name used as a value (getattr(os, x), run=subprocess.run)
        inside = {id(n.value) for n in self.nodes if isinstance(n, ast.Attribute)}
        inside |= {id(n.func) for n in self.nodes if isinstance(n, ast.Call)}
        inside |= {id(v) for v in self.values.values()}
        for node in self.nodes:
            if not isinstance(node, (ast.Name, ast.Attribute)) or not isinstance(node.ctx, ast.Load):
                continue
            name = self.dotted(node)
            if name in HIDDEN or name.endswith((".__dict__", ".__getattribute__")):
                return True
            if id(node) not in inside and self.runs(name):
                return True
        return False

    def runs(self, name: str) -> bool:
        holder, leaf = ("." + name).rsplit(".", 2)[-2:]
        landing = leaf in LANDING or leaf in LANDING.get(holder, ())
        starts = name.startswith(STARTS) and leaf not in HARMLESS
        return landing or starts or name in CODE | IMPORTS | {"os", "subprocess", "sys", "importlib", "runpy"}

    def uses_runner(self) -> bool:
        # why: these run code or reach the network in ways call_lands does not read one by one
        read = {"subprocess", "importlib"}
        return any(
            full.split(".")[0] in RUN_MODULES - read and full.rsplit(".", 1)[-1] not in HARMLESS
            for full in self.names.values()
        )

    def verdict(self) -> bool:
        if any(self.call_lands(node) for node in self.nodes if isinstance(node, ast.Call)):
            return True
        if (self.uses_runner() or self.loose()) and self.doubt():
            return True
        # why: a repo helper may run the command it is given, so a whole command in its hands counts as run
        held = [*self.pieces, shlex.join(self.argv)] if self.foreign else []
        return any(self.judge(p, p) for p in held if land_words.named(p))


def lands(program: Program, judge: Judge) -> bool | None:
    """True when the code lands or may land, False when it does not, None when it does not parse as Python."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(program.code)
    except (SyntaxError, ValueError):
        return None
    return Reader(program, tree, judge).verdict()


def strings(code: str) -> list[str]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return [code]
    return Reader(Program(code), tree, lambda _text, _around: False).pieces
