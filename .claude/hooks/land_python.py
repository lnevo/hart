"""Whether Python code on a command line may land a PR, for subagent_land.py.

The code is parsed, never run. Code that names no landing passes. In code that names one, text it only holds passes; a
command it starts goes back to the shell reading (`Judge`) when the call shows it, and anything else that can run code
is refused.
"""

from __future__ import annotations

import ast
import re
import shlex
import sys
import warnings
from collections.abc import Callable, Iterator, Sequence
from typing import NamedTuple

import land_words

UNSEEN = "$UNSEEN"
# why: Judge(command text, the text that decides a word nobody can read)
Judge = Callable[[str, str], bool]
STARTS = re.compile(
    r"subprocess\.(run|call|check_call|check_output|Popen|getoutput|getstatusoutput)|os\.(system|popen)"
)
# why: these run code or reach the network in ways no one call shows; `*` is what a star import may bring in
RUNS = re.compile(
    r"os\.(exec|spawn|posix_spawn)|(pty|runpy|importlib|imp|ctypes|code|codeop|pdb|bdb|pickle|marshal|multiprocessing"
    r"|socket|http|webbrowser|posix|timeit|cProfile|profile|trace|doctest|xmlrpc|_posixsubprocess|shelve)\."
    r"|(urllib\.request|urllib3|requests|httpx|aiohttp)\b|asyncio\.(create_)?subprocess|sys\.modules"
    r"|builtins\.(exec|eval|compile|__import__|globals|locals|vars|breakpoint|__builtins__)\b"
    r"|.*\.(\*|__dict__|__getattribute__)$"
)
MODULES = re.compile(
    r"os|subprocess|importlib|runpy|builtins|(?!builtins\.)(.*\.)?(ship|ship_merge|lanes|lead_takeover|housekeeping)"
)
LANDING = re.compile(
    r"(.*\.)?((ship|lanes|housekeeping)\.main|housekeeping\.run|merge_command|land|land_wait|after_green|await_merge|takeover|run_all"
    r"|tidy|prune_branches)"
)
STDLIB = frozenset(sys.stdlib_module_names)


class Program(NamedTuple):
    code: str
    argv: Sequence[str] = ()
    fed: str = ""


def parsed(code: str) -> list[ast.AST] | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return list(ast.walk(ast.parse(code)))
    except (SyntaxError, ValueError):
        return None


def strings(code: str) -> list[str]:
    nodes = parsed(code)
    return [code] if nodes is None else [w for n in nodes if (w := word(n)) != UNSEEN]


def word(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return node.value if isinstance(node.value, str) else node.value.decode("utf-8", "replace")
    if isinstance(node, ast.JoinedStr):
        return "".join(word(v) for v in node.values)
    return "python3" if isinstance(node, ast.Attribute) and ast.unparse(node) == "sys.executable" else UNSEEN


def command(node: ast.AST) -> str:
    if isinstance(node, (ast.List, ast.Tuple)):
        return shlex.join(word(n) for n in node.elts).replace(f"'{UNSEEN}'", UNSEEN)
    return word(node)


def imported(nodes: Sequence[ast.AST]) -> dict[str, str]:
    names: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            names.update(
                (a.asname or a.name.split(".")[0], a.name if a.asname else a.name.split(".")[0]) for a in node.names
            )
        elif isinstance(node, ast.ImportFrom):
            names.update((a.asname or a.name, f"{node.module or ''}.{a.name}") for a in node.names)
    return names


def dotted(node: ast.AST, names: dict[str, str]) -> str:
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value, names)}.{node.attr}"
    return names.get(node.id, f"builtins.{node.id}") if isinstance(node, ast.Name) else ""


def start_lands(call: ast.Call, judge: Judge, around: str) -> bool:
    given = {k.arg or "**": k.value for k in call.keywords}
    first = call.args[0] if call.args else given.get("args", given.get("cmd"))
    text = command(first) if first else UNSEEN
    # why: a shell or interpreter given an input runs what it reads there
    return judge(f"echo {UNSEEN} | {text}" if {"stdin", "input", "**"} & given.keys() else text, around)


def helper_texts(nodes: Sequence[ast.AST]) -> Iterator[str]:
    # why: a repo helper may run what it is given: sh("make land"), gh(r, "pr", "merge", "5")
    for node in nodes:
        if isinstance(node, ast.Call):
            shown = [w for a in node.args if (w := word(a)) != UNSEEN]
            yield shlex.join(shown)
            yield shlex.join([ast.unparse(node.func).rsplit(".", 1)[-1], *shown])
        elif isinstance(node, (ast.Constant, ast.JoinedStr, ast.List, ast.Tuple)):
            yield command(node)


def lands(program: Program, judge: Judge) -> bool | None:
    """True when the code lands or may land, False when it does not, None when it does not parse as Python."""
    nodes = parsed(program.code)
    if nodes is None:
        return None
    around = "\n".join([program.code, program.fed, *program.argv, " ".join(program.argv)])
    if not land_words.named(around):
        return False
    names = imported(nodes)
    called = {id(n.func): n for n in nodes if isinstance(n, ast.Call)}
    inside = {id(n.value) for n in nodes if isinstance(n, ast.Attribute)}
    if any(RUNS.match(full) for full in names.values()):
        return True
    for node in nodes:
        name = dotted(node, names)
        if not name or not isinstance(getattr(node, "ctx", None), ast.Load):
            continue
        call = called.get(id(node))
        # why: a local variable may be called land; a repo module's land is the function, called or handed on
        if RUNS.match(name) or (LANDING.fullmatch(name) and (call or not name.startswith("builtins."))):
            return True
        if STARTS.fullmatch(name) and (call is None or start_lands(call, judge, around)):
            return True
        # why: a whole module used as a value (getattr(os, x)) may run any of its names
        if MODULES.fullmatch(name) and id(node) not in inside:
            return True
    foreign = any(full.split(".")[0] not in STDLIB for full in names.values())
    return foreign and any(judge(t, t) for t in [*helper_texts(nodes), shlex.join(program.argv)] if land_words.named(t))
