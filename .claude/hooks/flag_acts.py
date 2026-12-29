"""Whether a command line takes, clears or hands over the Yardmaster flag (R74), for yardmaster.py.

Each command of the line is read on its own. Reading the script or the flag file, and text that names them, passes.
So does setting the variable that names the flag file, as tests do. Running the script (but for `status` and `guard`)
and writing the flag file do not.
A command that names one of them and is not known here is refused, and so is a line that cannot be split.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence

import acts
import land_python
import python_acts
import shell_parse
import shell_scan
import subagent_land
from shell_parse import SimpleCommand, base

NAMES = re.compile(r"operating\.sh|\.hart_operating|HART_OPERATING_FLAG", re.I)
SCRIPT = re.compile(r"operating\.sh", re.I)
FLAG_FILE = re.compile(r"[^\s\\|]*(?:\.hart_operating|\$\{?HART_OPERATING_FLAG)[^\s\\|]*", re.I)
SCRIPT_IN = re.compile(r"<\s*\S*operating\.sh|(?:\$\(|`)[^)`]*operating\.sh", re.I)
UNSEEN = re.compile(r"[$`]|\{\}")
READERS = frozenset(
    "cat head tail grep egrep fgrep rg wc nl cut tr ls stat diff cmp shasum sha256sum md5 echo printf true false cd pwd"
    " sed git find test [ [[ less more comm paste column jq basename dirname realpath file read sort uniq awk"
    " shellcheck ruff type which tar".split()
)
FROM_INPUT = READERS - {"sort", "uniq", "awk", "git", "sed", "read", "find"}
GIT_READS = frozenset("show log diff grep blame ls-files ls-tree cat-file rev-parse status merge-base".split())
GIT_TEXT = GIT_READS | frozenset("add commit checkout restore rm mv archive stage fetch push tag stash reset".split())
ACTING = {
    "rg": re.compile(r"--(pre|hostname-bin)\b.*"),
    "git": re.compile(r"--(ou|ext|op|exec).*"),
    "find": re.compile(r"-(delete|ok|fprint|fls).*"),
    "sort": re.compile(r"-[A-Za-z]*o.*|--o.*"),
    "awk": re.compile(r"(?s).*(system|getline|>|\|\s*\"|-i).*"),
    "sed": re.compile(r"-[A-Za-z]*i.*|--in-place.*|(?s:.*[\d/$;{}\s])?[wWeE]\s.*|s(.).*\1[gpiI\d]*[ew].*"),
}
WRITERS = frozenset("rm mv cp ln install rsync ditto tee dd scp touch truncate sort uniq sed unlink".split())
FLAG_WRITES = re.compile(
    r"(?:builtins\.)?(write|write_text|write_bytes|open|unlink|remove|rename|replace|touch|truncate|copy\w*|move|rmtree"
    r"|\w*link\w*)"
)
RUN_TEXT = shell_parse.SHELLS | {"source", "."}
RECIPE = re.compile(r"[A-Z]\w*")


def names(text: str) -> bool:
    return bool(NAMES.search(text))


def runs_script(args: Sequence[str]) -> bool:
    # why: status and guard only read the flag; every other word, and a word the text does not show, may change it
    word = re.compile(r"[A-Za-z0-9_][\w./ -]*", re.ASCII)
    return not (list(args) == ["status"] or (len(args) == 2 and args[0] == "guard" and word.fullmatch(args[1])))


def reader(cmd: SimpleCommand) -> bool:
    name, args = acts.program(cmd), list(cmd.words[1:])
    folder = cmd.words[0].rpartition("/")[0]
    if name not in READERS or folder not in ("", "/bin", "/usr/bin", "/opt/homebrew/bin") or "PATH" in cmd.assigned:
        return False
    # why: an odd quote in a comment can hide the next line in one word
    if any(a.startswith("#") and names("".join(args[i:])) and "\n" in "".join(args[i:]) for i, a in enumerate(args)):
        return False
    if name == "git":
        sub = next((i for i, a in enumerate(args) if a in GIT_TEXT), len(args))
        if "-c" in args[:sub] or not args[sub:] or any(names(a) for a in args[:sub]):
            return False
        opens = re.compile(r"-[A-Za-z0-9]*O.*")
        if args[sub] in GIT_READS and any(opens.fullmatch(a) for a in args[sub + 1 :]):
            return False
        args = args[sub + 1 :] if args[sub] in GIT_READS else [a for a in args if a.startswith("--exec")]
    if name == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        return False
    return not (name in ACTING and any(ACTING[name].fullmatch(a) for a in args))


def data_program(cmd: SimpleCommand) -> bool:
    name, args = acts.program(cmd), shell_parse.operands(list(cmd.words[1:]))[0]
    if name == "gh":
        return not {"alias", "extension", "codespace"} & set(args[:3])
    if name in ("make", "gmake"):
        # why: a make variable is text to a recipe, but for the ones a recipe runs; a goal or makefile naming it is not
        named = [subagent_land.ASSIGNMENT.fullmatch(a) for a in args if names(a)]
        plain = all(m and RECIPE.fullmatch(m[1]) and m[1] not in subagent_land.RECIPE_VARS for m in named)
        return plain and not cmd.stdin and not cmd.input_unseen and not any("$(" in a for a in args if names(a))
    return name in ("tee", "chmod") and not any(names(a) for a in args)


def script_args(args: Sequence[str]) -> bool:
    # why: a tool given the script's path reads or lists it; one given a command that runs it may run it
    for i, word in enumerate(args):
        if FLAG_FILE.fullmatch(word) or (re.search(r"\s", word) and names(word) and takes(word)):
            return True
        if SCRIPT.fullmatch(base(word)) and args[i + 1 : i + 2] and args[i + 1] in ("on", "off"):
            return True
    return False


def python_takes(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> bool:
    ops = shell_parse.operands(list(cmd.words[1:]))[0]
    at = acts.script_index("python", ops)
    if at is not None and at >= 0:
        return script_args(ops[at + 1 :]) or SCRIPT.fullmatch(base(ops[at])) is not None
    letter, module, argv = subagent_land.python_option(ops)
    if letter == "m":
        return names(module) or script_args(argv)
    code = subagent_land.python_code(cmd, ops)[0]
    if python_acts.starts(cmd, takes) or code_writes(code) or script_args(argv if letter else ()):
        return True
    return not code and names(fed_text(found, cmd))


def code_writes(code: str) -> bool:
    for call in (n for n in land_python.parsed(code) or [] if isinstance(n, ast.Call)):
        name = call.func.attr if isinstance(call.func, ast.Attribute) else land_python.dotted(call.func, {})
        texts = [land_python.word(n) for n in ast.walk(call)]
        mode = next((t for t in texts if re.fullmatch(r"[rwaxbt+]{1,3}", t)), "r")
        if FLAG_WRITES.fullmatch(name) and any(FLAG_FILE.fullmatch(t) for t in texts):
            if not name.endswith("open") or re.search(r"[wax+]", mode):
                return True
    return False


def targets(cmd: SimpleCommand) -> list[str]:
    out = []
    for word, after in zip(cmd.raw, (*cmd.raw[1:], "")):
        # why: a redirect may be joined to the word before it: cat x>FLAG
        if ">" in word and not re.search(r"\s", word):
            out.append(word.rpartition(">")[2].lstrip("|&") or after)
    out = [f for f in out if not re.fullmatch(r"\d*-?", f)]
    if acts.program(cmd) == "tee":
        out += [a for a in shell_parse.operands(list(cmd.words[1:]))[0] if not a.startswith("-")]
    return [f for f in out if f not in acts.QUIET_TARGETS]


def fed_text(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> str:
    fed = acts.feeders(found, cmd) if cmd.input_unseen or cmd.from_input else []
    return "\n".join(" ".join(c.words) + "\n" + c.stdin for c in fed)


def written_and_run(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> bool:
    # why: a file the line writes with the names in it, then runs, is a program of the line
    files = {base(f) for f in targets(cmd)}
    held = "\n".join([*cmd.words, cmd.stdin, fed_text(found, cmd), *cmd.raw])
    if python_acts.is_python(cmd):
        files = {base(c.words[0]) for c in found if c.words and re.search(r"/[^/]*\.[^/]*$", c.words[0])}
        files = {f for f in files if f in held}
    if not files:
        return False
    for run in (c for c in found if c is not cmd and c.words):
        python = python_acts.is_python(run)
        ops = shell_parse.operands(list(run.words[1:]))[0]
        at = acts.script_index("python", ops) if python else 0
        started = ops[at] if python and at is not None and 0 <= at < len(ops) else run.words[0]
        if acts.program(run) in ("source", ".") or acts.INTERPRETER.fullmatch(acts.program(run)) and not python:
            started = next((w for w in ops if base(w) in files), started)
        if base(started) not in files:
            continue
        if not cmd.stdin or acts.program(cmd) not in ("cat", "tee") or cmd.input_unseen:
            return names(held) or any(copies(c) for c in found)
        if names(cmd.stdin) and (not python or python_takes([], SimpleCommand(("python3", "-c", cmd.stdin)))):
            return takes(cmd.stdin) if not python else True
    return False


def copies(cmd: SimpleCommand) -> bool:
    if SCRIPT_IN.search(" ".join(cmd.raw)):
        return True
    shows = acts.program(cmd) == "cat" or (acts.program(cmd) == "git" and {"show", "cat-file"} & set(cmd.words))
    return bool(shows) and any(SCRIPT.search(w) for w in cmd.words[1:])


def writes_flag(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> bool:
    out = targets(cmd)
    if any(FLAG_FILE.fullmatch(f) or SCRIPT.fullmatch(base(f)) for f in out):
        return True
    # why: a copy of the script under another name runs as the script does
    if out and (copies(cmd) or ((cmd.input_unseen or not cmd.words) and any(copies(c) for c in found))):
        return True
    held = [
        w for c in found for w in (*c.words, *c.raw, *c.assigned.values(), *(v for vs in c.loops.values() for v in vs))
    ]
    if any(FLAG_FILE.fullmatch(w) for w in held):
        given = out + (list(cmd.words[1:]) if acts.program(cmd) in WRITERS else [])
        return any(UNSEEN.search(w) for w in given)
    return False


def dropped(cmd: SimpleCommand) -> bool:
    # why: a wrapper's own option or a redirect before the program may name the flag file (time -o f, flock f)
    return any(FLAG_FILE.fullmatch(w) and "=" not in w and w not in cmd.words for w in cmd.raw)


def command_takes(found: Sequence[SimpleCommand], cmd: SimpleCommand, line: str) -> bool:
    words, name = cmd.words, acts.program(cmd)
    if writes_flag(found, cmd) or dropped(cmd) or written_and_run(found, cmd):
        return True
    if name in shell_parse.SETTERS:
        return False
    fed = fed_text(found, cmd)
    if not words:
        here = shell_parse.operands(list(cmd.raw))[1]
        return names("\n".join([cmd.stdin, *here])) or (names(fed) and not cmd.assigned)
    if set(map(base, cmd.raw)) & RUN_TEXT and any(w.startswith("<(") and names(w) for w in cmd.raw):
        return True
    if SCRIPT.fullmatch(name):
        return cmd.from_input or runs_script(shell_parse.operands(list(words[1:]))[0])
    if "{}" in words[0] and cmd.from_input:
        return True
    if not name:
        return names(acts.hidden_text(found, cmd, line))
    if name in shell_parse.SHELLS:
        # why: a script or -c text shows as commands of its own; a shell alone runs what the line may feed it
        return len(words) == 1 and not cmd.stdin
    if python_acts.is_python(cmd):
        return python_takes(found, cmd)
    if not names("\n".join([*words, cmd.stdin, fed])):
        return False
    if cmd.from_input and names(fed):
        return name not in FROM_INPUT and not (name == "sed" and reader(cmd))
    return not reader(cmd) and not data_program(cmd)


def takes(text: str) -> bool:
    if not names(text):
        return False
    try:
        found, rough = acts.parse(text)
    except shell_parse.TooDeep:
        return True
    if rough:
        return True
    parts, subs = shell_scan._Scanner(text).scan()
    # why: shell_parse gives no command for these: the head of a function's body, and parallel with its input piped
    if any(p.words[:1] == ["parallel"] or (p.words[:1] == ["function"] and names(" ".join(p.words))) for p in parts):
        return True
    return any(command_takes(found, cmd, text) for cmd in found) or any(takes(sub) for _, sub in subs)
