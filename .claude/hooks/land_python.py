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
from pathlib import Path
from typing import NamedTuple

import land_words

UNSEEN = "$UNSEEN"
# why: Judge(command text, the text that decides a word nobody can read)
Judge = Callable[[str, str], bool]
STARTS = re.compile(
    r"(?:.*\.)?subprocess\.(run|call|check_call|check_output|Popen|getoutput|getstatusoutput)|(?:.*\.)?os\.(system|popen)"
)
# why: these run code or reach the network in ways no one call shows; `*` is what a star import may bring in
RUNS = re.compile(
    r"os\.(exec|spawn|posix_spawn)|(pty|runpy|importlib|imp|ctypes|code|codeop|pdb|bdb|pickle|marshal|multiprocessing"
    r"|socket|http|webbrowser|posix|timeit|cProfile|profile|trace|doctest|xmlrpc|_posixsubprocess|shelve)\."
    r"|(urllib\.request|urllib3|requests|httpx|aiohttp)\b|asyncio\.(create_)?subprocess|.*\.subprocess_(exec|shell)$|sys\.modules"
    r"|builtins\.(exec|eval|compile|__import__|globals|locals|vars|breakpoint|__builtins__)\b"
    r"|.*\.(\*|__dict__|__getattribute__)$"
)
# why: the entry points of the modules that land, and a landing function of any module
LANDS = re.compile(
    r"(?!builtins\.)(.*\.)?((ship|lanes|lead_takeover|housekeeping)\.(main|run\w*|fast_forward_main|prune_branches)"
    r"|ship_merge\.(main|arm|arm_fix|fast_forward|deploy_site|leave_site)"
    r"|land|land_wait|takeover|merge_command|after_green|await_merge)"
)
LAND_MODULES = re.compile(r"(.*\.)?(ship|ship_merge|lanes|lead_takeover|housekeeping)")
# why: a text that is half unknown may be a command only when it starts with a program that can land one
STARTER = re.compile(r"['\"]?[\w./~-]*?\b(g?make|gh|(hart-)?python[\d.]*|(ba|z|da|k)?sh|\w+\.(py|sh))\b['\"]?\s")
STDLIB = frozenset(sys.stdlib_module_names)


# why: the hooks' own modules only judge the text they are given, so a call to one starts nothing
HOOKS = frozenset(p.stem for p in Path(__file__).parent.glob("*.py"))


class Program(NamedTuple):
    code: str
    argv: Sequence[str] = ()
    fed: str = ""


class Act(NamedTuple):
    """What one guard looks for: `named` finds its words in text, `judge` decides a command the code starts, `says` a
    text given to a repo helper, and `own` is the names that act by themselves."""

    named: Callable[[str], bool]
    judge: Judge
    own: re.Pattern[str]
    says: Judge | None = None


def parsed(code: str) -> list[ast.AST] | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return list(ast.walk(ast.parse(code)))
    except (SyntaxError, ValueError):
        return None


def written(code: str) -> list[str]:
    # why: the texts the code writes to a file as they stand, given to a write or set to a name; an edit's are pieces
    nodes = parsed(code)
    if nodes is None:
        return [code]
    calls = [n for n in nodes if isinstance(n, ast.Call)]
    given = [a for c in calls if re.search(r"\b(write\w*|print)$", ast.unparse(c.func)) for a in c.args]
    given += [n.value for n in nodes if isinstance(n, ast.Assign)]
    return [w for n in given if (w := word(n)) != UNSEEN]


def word(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return node.value if isinstance(node.value, str) else node.value.decode("utf-8", "replace")
    if isinstance(node, ast.JoinedStr):
        return "".join(word(v) for v in node.values)
    return "python3" if isinstance(node, ast.Attribute) and ast.unparse(node) == "sys.executable" else UNSEEN


def joined(nodes: Sequence[ast.AST]) -> str:
    return shlex.join(word(n) for n in nodes).replace(f"'{UNSEEN}'", UNSEEN)


def command(node: ast.AST) -> str:
    return joined(node.elts) if isinstance(node, (ast.List, ast.Tuple)) else word(node)


def imported(nodes: Sequence[ast.AST]) -> list[tuple[str, str]]:
    names: set[tuple[str, str]] = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            names |= {(a.asname, a.name) if a.asname else (a.name.split(".")[0],) * 2 for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {(a.asname or a.name, f"{node.module or ''}.{a.name}") for a in node.names}
    return sorted(names)


def bound(node: ast.AST) -> str | None:
    # why: a name set, deleted, given as an argument, or defined; an import is in `imported`
    if isinstance(node, ast.Name):
        return None if isinstance(node.ctx, ast.Load) else node.id
    return node.arg if isinstance(node, ast.arg) else getattr(node, "name", None)


def dotted(node: ast.AST, names: dict[str, str]) -> str:
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value, names)}.{node.attr}"
    return names.get(node.id, f"builtins.{node.id}") if isinstance(node, ast.Name) else ""


def start_lands(call: ast.Call, judge: Judge, around: str) -> bool:
    given = {k.arg or "**": k.value for k in call.keywords}
    first = call.args[0] if call.args else given.get("args", given.get("cmd"))
    if "executable" in given or len(call.args) > 2:
        return True
    text = command(first) if first else UNSEEN
    # why: a shell or interpreter given an input runs what it reads there
    return judge(f"echo {UNSEEN} | {text}" if {"stdin", "input", "**"} & given.keys() else text, around)


def starts(code: str, judge: Callable[[str], bool]) -> bool:
    # why: the commands the code plainly starts, and no guess about a word it does not show
    nodes = parsed(code) or []
    names = dict(imported(nodes))
    for call in (n for n in nodes if isinstance(n, ast.Call)):
        name = dotted(call.func, names)
        if STARTS.fullmatch(name) or re.match(r"os\.(exec|spawn|posix_spawn)", name):
            given = [*call.args, *(k.value for k in call.keywords if k.arg in ("args", "cmd", "input"))]
            if any(judge(t) for v in given if not (t := command(v)).startswith(UNSEEN)):
                return True
    return False


def helper_texts(nodes: Sequence[ast.AST]) -> Iterator[str]:
    # why: a repo helper may run what it is given, from any argument on: sh("make land"), gh(r, "pr", "merge", "5")
    for node in nodes:
        if isinstance(node, ast.Call):
            yield f"{ast.unparse(node.func).rsplit('.', 1)[-1]} {joined(node.args)}"
            yield from (joined(node.args[i:]) for i, a in enumerate(node.args) if word(a) not in (UNSEEN, ""))
        elif isinstance(node, (ast.Constant, ast.JoinedStr, ast.List, ast.Tuple)):
            yield command(node)


def hidden_start(nodes: Sequence[ast.AST], named: Callable[[str], bool]) -> bool:
    # why: run([c, "land"]) starts a command whose first word is not shown; the rest of the list shows what it lands
    given = [v for n in nodes if isinstance(n, ast.Call) for v in (*n.args, *(k.value for k in n.keywords))]
    lists = [v for v in given if isinstance(v, (ast.List, ast.Tuple))]
    return any(command(v).startswith(UNSEEN) and named(ast.unparse(v)) for v in lists)


def lands(program: Program, judge: Judge) -> bool | None:
    return acts(program, Act(land_words.named, judge, LANDS))


def acts(program: Program, act: Act) -> bool | None:
    """True when the code does or may do the act, False when it does not, None when it does not parse as Python."""
    judge = act.judge
    nodes = parsed(program.code)
    if nodes is None:
        return None
    around = "\n".join([program.code, program.fed, *program.argv, " ".join(program.argv)])
    if not act.named(around):
        return False
    imports = imported(nodes)
    names = dict(imports)
    # why: which of two things a name means depends on where the call stands
    if len(imports) > len(names) or any(bound(n) in names for n in nodes if not isinstance(n, ast.alias)):
        return True
    if any(RUNS.match(full) for full in names.values()):
        return True
    called = {id(n.func): n for n in nodes if isinstance(n, ast.Call)}
    inside = {id(n.value) for n in nodes if isinstance(n, ast.Attribute)}
    for node in nodes:
        name = dotted(node, names)
        if not name or not isinstance(getattr(node, "ctx", None), ast.Load):
            continue
        if RUNS.match(name) or act.own.fullmatch(name):
            return True
        call = called.get(id(node))
        if STARTS.fullmatch(name) and (call is None or start_lands(call, judge, around)):
            return True
        # why: a whole module used as a value (getattr(os, x)) may run any of its names
        whole = name in ("os", "subprocess", "builtins", "importlib", "runpy") or (
            act.own is LANDS and not name.startswith("builtins.") and LAND_MODULES.fullmatch(name)
        )
        if whole and id(node) not in inside:
            return True
    foreign = any(full.split(".")[0] not in STDLIB | HOOKS for full in names.values())
    if foreign and hidden_start(nodes, act.named):
        return True
    texts = [*helper_texts(nodes), shlex.join(program.argv)] if foreign else []
    # why: a text that starts with an unknown word says nothing by itself; one that names no landing may still get one
    shown = [t for t in texts if not t.startswith(UNSEEN) and (act.named(t) or (UNSEEN in t and STARTER.match(t)))]
    return any((act.says or judge)(t, around if UNSEEN in t else t) for t in shown)
