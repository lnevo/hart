"""main_guard.py's subagent-land rule: a subagent never lands a PR; its lead does (AGENTS.md, "Agents").

Each command the line runs is read as shell_parse.py finds it. A landing is refused: make's landing goals, the landing
subcommands of ship.py, lanes.py and housekeeping.py, gh pr merge and a merge through gh api, run directly or by a
shell, an interpreter, a python module or a repo wrapper that runs its arguments. Python code on the line is parsed
(land_python.py), so text that only names a landing passes. Where a command cannot be read (a variable the line does not
set, code from a pipe, another language that can start a program) the text around it decides: it names a landing, or not.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterator, Mapping, Sequence
from typing import NamedTuple

import acts
import land_words
import shell_parse
import subagent_git
import subagent_interp
from land_words import GOALS, UNSEEN, may_be, named
from shell_parse import SimpleCommand

SCRIPTS = {"ship.py": ("land", "highball"), "lanes.py": ("takeover",), "housekeeping.py": ("run",)}
# why: these run the words they are given; the repo's own first
RUNS_WORDS = {"capacity.py", "timed_run.py", "win_run.sh", "coverage", "kernprof", "py-spy", "hyperfine", "script"}
RUNS_WORDS |= {"screen", "tmux", "gtimeout", "gnice", "gstdbuf", "entr", "watchexec"}
# why: python -m modules that only read the files they are given; any other may run a script
READS_FILES = {"py_compile", "compileall", "ast", "dis", "tokenize", "tabnanny", "symtable", "pyclbr", "json", "tool"}
READS_FILES |= {"ruff", "mypy", "black"}
RUNS_CODE = {"timeit", "pdb"}
# why: code in another language starts a program only through one of these
STARTS = re.compile(
    r"`|\b(?:system|exec\w*|qx|popen|spawn\w*|fork|syscall|eval|require|child_process|IO|IPC|Open3|Process|Kernel"
    r"|import|do|load|open|use|shell)\b|%x|\|\s*(?:getline|&|\"|')",
    re.I,
)
NODE_STARTS = re.compile(r"child_process|\b(?:exec\w*|spawn\w*|fork|eval|Function|import)\s*\(|process\.binding")
SAYS = {"echo", "printf", "grep", "rg"}
TEXT_PROGRAMS = {"awk", "gawk", "mawk", "nawk", "osascript"}
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)\s*[:+?!]*=(.*)", re.S)
GOAL_VAR = re.compile(r"\.[\w.]*\s*[:+?!]*=(.*)", re.S)
# why: make puts these into a recipe unquoted, as it does each lower-case name (py_guard, sh_arg); the rest is data
RECIPE_VARS = {"PY", "PY_VERSION", "HART_VENV", "SHELL", "MAKE", "CMD", "DAYS", "CI", "HOME"}
MAKE_FLAGS = {"MAKEFLAGS", "GNUMAKEFLAGS", "MFLAGS"}
MAKE_FUNCTION = re.compile(r"\$[({](?:shell|eval|call)\b")
MAKE_VALUES = {"-C", "--directory", "-I", "-f", "--file", "--makefile", "-o", "-W"}
MERGE_ENDPOINT = re.compile(r"/merges?/?(?:\?.*)?$")
UNSEEN_RUNNERS = {"eval", "source", "."}
FD_PATH = re.compile(r"/dev/fd/|/dev/stdin|/proc/[^/]+/fd/|[<>]\(")
# why: the parser gives the sum in $(($(date +%s)-s)) as a program word; the clock prints a number, so it hides none
ELAPSED = re.compile(r"\$\(date \+%s\)-(?:\w+|\$\w+|\$\(date \+%s\))")
MAX_DEPTH = 6


class Line(NamedTuple):
    """The commands of one line, what its variables hold, and the text that decides a word nobody can read."""

    found: Sequence[SimpleCommand]
    values: Mapping[str, Sequence[str]]
    around: str
    depth: int = 0

    def judge(self, text: str, around: str = "") -> bool:
        return text_lands(text, around or self.around, self.depth + 1)

    def doubtful(self, *texts: str) -> bool:
        text = "\n".join(texts)
        # why: only python's own unseen word is judged by its code; a word the shell hides lands nothing by itself
        return named(text) or ("$UNSEEN" in text and named(self.around))

    def fed(self, cmd: SimpleCommand) -> str:
        fed = acts.feeders(self.found, cmd) if (cmd.input_unseen or cmd.from_input) else []
        if cmd.from_input:
            fed += [c for c in self.found if c.part == cmd.part and c is not cmd and c not in fed]
        return "\n".join(" ".join(c.words) + "\n" + c.stdin for c in fed)

    def unread(self, cmd: SimpleCommand, text: str = "") -> bool:
        # why: the text that feeds a program the guard cannot read: its words, its heredoc, the commands piping in
        return self.doubtful(text or " ".join(cmd.words), cmd.stdin, self.fed(cmd))


def lands_as(word: str, names: Sequence[str]) -> bool:
    # why: make reads ./land as land; land-wait and highball-wait land too
    word = re.sub(r"^(?:\./+)+", "", word)
    return may_be(word, names) or word.split("-", 1)[0] in names


def interprets(head: str) -> bool:
    return head in shell_parse.SHELLS or bool(acts.INTERPRETER.fullmatch(head)) or head == "hart-python"


def python_option(ops: list[str]) -> tuple[str, str, list[str]]:
    # why: python's -c CODE or -m NAME, on its own or closing a cluster (-um NAME, -mNAME), and the words after it
    i = 0
    while i < len(ops) and ops[i].startswith("-") and ops[i] not in shell_parse.STDIN_PATHS:
        how, at = subagent_interp.cluster(ops[i], "python")
        if how == "code":
            rest = [w for w in [ops[i][at + 1 :]] if w] + ops[i + 1 :]
            return ops[i][at], "".join(rest[:1]), rest[1:]
        i += 2 if how == "next" else 1
    return "", "", ops[i + 1 :]


def python_code(cmd: SimpleCommand, ops: list[str]) -> tuple[str, list[str]]:
    # why: the code python -c or a heredoc holds and the arguments it gets; "" when the line does not show the code
    letter, code, argv = python_option(ops)
    if not letter and not cmd.input_unseen:
        code = "\n".join(t for t in (cmd.stdin, *shell_parse.operands(list(cmd.words[1:]))[1]) if t)
    return code, argv


def code_lands(code: str, argv: Sequence[str], fed: str, line: Line) -> bool | None:
    import land_python  # why: not at load, few calls need it and a hook compiles what it imports each time

    return land_python.lands(land_python.Program(code, argv, fed), line.judge)


def python_lands(line: Line, cmd: SimpleCommand, ops: list[str]) -> bool:
    code, argv = python_code(cmd, ops)
    if not code or cmd.from_input:
        return line.unread(cmd)
    # why: a bare $ or $(...) leaves text in the code that the shell puts there
    fed = line.fed(cmd) + (line.around if UNSEEN.search(code) else "")
    return bool(code_lands(code, argv, fed, line))  # why: code that does not parse does not run


def module_lands(line: Line, cmd: SimpleCommand, name: str, ops: list[str]) -> bool:
    leaf = name.rsplit(".", 1)[-1]
    if leaf in READS_FILES or name.split(".")[0] in READS_FILES:
        return False
    if UNSEEN.search(name) or leaf in RUNS_CODE or (cmd.from_input and "{}" in name):
        return line.unread(cmd)
    return scripts_in(line, cmd, [name, *ops])


def scripts_in(line: Line, cmd: SimpleCommand, ops: Sequence[str]) -> bool:
    # why: python -m cProfile factory/ship.py land, coverage run -m ship land, runpy factory.ship land
    for i, word in enumerate(ops):
        leaf = shell_parse.base(word).removeprefix("-m")
        name = leaf if leaf.endswith(".py") else leaf.rsplit(".", 1)[-1] + ".py"
        if name in SCRIPTS.keys() | RUNS_WORDS and script_lands(line, cmd, name, list(ops[i + 1 :])):
            return True
    return False


def script_lands(line: Line, cmd: SimpleCommand, script: str, ops: list[str]) -> bool:
    for reading in land_words.readings(script, line.values):
        name = shell_parse.base(reading)
        if UNSEEN.search(name) and line.unread(cmd):
            return True
        if any(may_be(name, [s]) and subcommand_lands(line, cmd, names, ops) for s, names in SCRIPTS.items()):
            return True
        if name in RUNS_WORDS and any(line.judge(shlex.join(ops[i:])) for i in range(len(ops))):
            return True
    return False


def subcommand_lands(line: Line, cmd: SimpleCommand, names: Sequence[str], ops: list[str]) -> bool:
    if subagent_git.asks_help(ops):
        return False
    sub = next((a for a in ops if not a.startswith("-")), "")
    # why: xargs may put the subcommand in place of any word, whatever its placeholder
    if UNSEEN.search(sub) or cmd.from_input or (not sub and cmd.input_unseen):
        return line.unread(cmd)
    return lands_as(sub, names)


def only_says(text: str) -> bool:
    # why: a script that prints a landing or searches for one runs none; a comment reads as a command named #
    found, rough = acts.parse(text)
    loud = [c for c in found if named("\n".join([*c.words, " ".join(c.words), *c.assigned.values(), c.stdin]))]
    runs = any(c.from_input or (c.words and program(c) in shell_parse.SHELLS) for c in found)
    return not (rough or runs) and all(c.words and (program(c) in SAYS or c.words[0].startswith("#")) for c in loud)


def interpreter_lands(line: Line, cmd: SimpleCommand, head: str, ops: list[str]) -> bool:
    name = "python" if head == "hart-python" else head
    if name in shell_parse.SHELLS:
        # why: a -c text is read as commands of its own; a heredoc that names a landing may only say it
        if named(cmd.stdin) and not only_says(cmd.stdin):
            return True
        return (cmd.input_unseen or cmd.from_input) and line.unread(cmd)
    at = subagent_interp.script_index(name, ops)
    if at is not None and at >= 0:
        hidden = cmd.from_input and "{}" in ops[at]
        return line.unread(cmd) if hidden else script_lands(line, cmd, ops[at], ops[at + 1 :])
    if not name.startswith("python"):
        return line.unread(cmd) and bool(STARTS.search(" ".join(cmd.words) + cmd.stdin) or cmd.input_unseen)
    letter, module, argv = python_option(ops)
    return module_lands(line, cmd, module, argv) if letter == "m" else python_lands(line, cmd, ops)


def goals(ops: list[str]) -> list[str]:
    out: list[str] = []
    for before, a in zip(["", *ops], ops):
        if goal := GOAL_VAR.fullmatch(a):
            out += goal.group(1).split()
        elif before not in MAKE_VALUES and not a.startswith("-") and not ASSIGNMENT.fullmatch(a):
            out.append(a)
    return out


def make_vars_land(line: Line, cmd: SimpleCommand, ops: Sequence[str]) -> bool:
    given = [m.groups() for a in ops if (m := ASSIGNMENT.fullmatch(a))]
    given += [(name, value) for name, value in cmd.assigned.items()]
    given += [(name, value) for name in RECIPE_VARS | MAKE_FLAGS for value in line.values.get(name, ())]
    for name, value in given:
        if name in MAKE_FLAGS or MAKE_FUNCTION.search(value):
            if line.doubtful(value):
                return True
        elif (name in RECIPE_VARS or name.islower()) and any(
            line.judge(reading) for reading in land_words.readings(value, line.values)
        ):
            return True
    return any(a.startswith("--eval") and named(" ".join(ops[i : i + 2])) for i, a in enumerate(ops))


def make_lands(line: Line, cmd: SimpleCommand, ops: list[str]) -> bool:
    # why: the words are dequoted, so a quoted '>' or '<<<' value (make -o '>' land) looks like a redirect
    if any(w.removesuffix("-wait") in GOALS for w in cmd.words) or make_vars_land(line, cmd, ops):
        return True
    targets = goals(ops)
    for reading in (r for goal in targets for r in land_words.readings(goal, line.values)):
        if any(lands_as(w, GOALS) for w in reading.split()) or (UNSEEN.search(reading) and line.doubtful(reading)):
            return True
    if any(a in shell_parse.STDIN_PATHS or a.endswith(("f-", "=-")) for a in ops) and line.unread(cmd):
        return True
    return (cmd.from_input or cmd.input_unseen) and line.unread(cmd, " ".join(targets) or "make")


def gh_merges(line: Line, ops: list[str]) -> bool:
    ops = [land_words.readings(a, line.values)[0] for a in ops]
    verbs = subagent_git.gh_words(ops)
    if len(verbs) == 2 and may_be(verbs[0], ["pr"]) and may_be(verbs[1], ["merge"]):
        return True
    if any(UNSEEN.search(v) for v in (verbs[:1] if verbs[:1] == ["api"] else verbs)) and line.doubtful(*ops):
        return True
    if verbs[:1] != ["api"]:
        return False
    rest = ops[ops.index("api") + 1 :]
    # why: a graphql query that is one variable may be the merge mutation
    if "graphql" in rest and any(re.match(r"query=[@$`]", a) for a in rest) and line.doubtful(*rest):
        return True
    if not subagent_git.gh_api_writes(rest):
        return False
    # why: a variable in a field (-F body=@"$1") is data; in the endpoint's last part or a graphql query it is not
    unseen = [a for a in rest if UNSEEN.search(a if "graphql" in rest else a.split("=")[0].rsplit("/", 1)[-1])]
    hidden = bool(unseen) and line.doubtful(*rest)
    return (
        hidden
        or any(MERGE_ENDPOINT.search(a) for a in rest)
        or ("graphql" in rest and "merge" in " ".join(rest).lower())
    )


def hidden_lands(line: Line, cmd: SimpleCommand) -> bool:
    # why: a program word the text does not show: read it with the values the line sets, else judge the text around it
    rest = shlex.join(cmd.words[1:])
    # why: words the line shows say what they land whatever the program is; only a word it hides needs the whole line
    shown = "$" in cmd.words[0] and "$UNSEEN" not in cmd.words[0]
    clear = shown and not UNSEEN.search(rest) and not cmd.from_input
    hidden = named(acts.hidden_text(line.found, cmd, line.around)) if clear else line.unread(cmd)
    for reading in land_words.readings(cmd.words[0], line.values):
        if ELAPSED.fullmatch(reading):
            continue
        head = shell_parse.base(land_words.WILD.sub("$_", (reading.split() or [""])[0]))
        if hidden if land_words.WILD.search(head) else line.judge(f"{reading} {rest}"):
            return True
    return False


def program(cmd: SimpleCommand) -> str:
    # why: "$S/venv/bin/python" shows its program; "$X" and m[a]ke do not
    head = shell_parse.base(cmd.words[0])
    return "" if land_words.WILD.search(head) and head not in ("[", "[[") else head


def lands(line: Line, cmd: SimpleCommand) -> bool:
    if not cmd.words:
        return False
    head, ops = program(cmd), shell_parse.operands(list(cmd.words[1:]))[0]
    if not head:
        return hidden_lands(line, cmd)
    if head in UNSEEN_RUNNERS:
        return line.unread(cmd)
    makes = head in ("make", "gmake")
    # why: a shell, interpreter or make given a /dev/fd, /proc/*/fd, stdin or <(...) word runs text held on the line
    if makes or interprets(head) or FD_PATH.match(cmd.words[0]):
        if any(FD_PATH.search(w) for w in cmd.words) and line.unread(cmd):
            return True
        return make_lands(line, cmd, ops) if makes else interpreter_lands(line, cmd, head, ops)
    if head == "gh":
        return gh_merges(line, ops)
    if head in TEXT_PROGRAMS:
        return line.unread(cmd) and bool(STARTS.search(" ".join(cmd.words[1:])))
    if head in RUNS_WORDS and scripts_in(line, cmd, ops):
        return True
    return (head in RUNS_WORDS or head.endswith((".py", ".sh"))) and script_lands(line, cmd, head, ops)


def written_then_run(line: Line) -> bool:
    # why: a line may write a script and run it; the text it writes is then a program
    for cmd in (c for c in line.found if c.words):
        head, ops = program(cmd), shell_parse.operands(list(cmd.words[1:]))[0]
        at = subagent_interp.script_index("python", ops) if interprets(head) else None
        script, argv = (ops[at], ops[at + 1 :]) if at is not None and at >= 0 else (cmd.words[0], ops)
        name = shell_parse.base(script)
        # why: a plain program name (git, sed) is no script the line wrote
        writers = [c for c in line.found if c is not cmd and re.search(r"[./]", script) and writes(c, name)]
        for text in (t for c in writers for t in contents(c) if named("\n".join([t, *argv]))):
            if head.startswith(("python", "hart-python")) or name.endswith(".py"):
                import land_python

                found: bool | None = land_python.starts(text, line.judge)
            else:
                other = interprets(head) and head not in shell_parse.SHELLS
                found = bool((NODE_STARTS if head == "node" else STARTS).search(text)) if other else None
            if line.judge(text) if found is None else found:
                return True
    return False


def writes(cmd: SimpleCommand, name: str) -> bool:
    if any(shell_parse.base(f) == name for f in acts.written_files(cmd.words)):
        return True
    held = "\n".join(cmd.words[1:]) + cmd.stdin
    return bool(cmd.words) and program(cmd).startswith(("python", "tee")) and name in held


def contents(cmd: SimpleCommand) -> list[str]:
    if program(cmd).startswith("python"):
        import land_python

        code = python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]
        return land_python.written(code)
    return [cmd.stdin, *cmd.words[1:]]


def text_lands(text: str, around: str = "", depth: int = 0) -> bool:
    around = around or text
    if depth > MAX_DEPTH:
        return named(around)
    try:
        found, rough = acts.parse(text)
    except shell_parse.TooDeep:
        if not depth:
            raise
        return named(around)
    line = Line(found, land_words.assigned(found), around, depth)
    if any(lands(line, cmd) for cmd in found) or written_then_run(line):
        return True
    return rough and named(text)


def land_problems(command: str, agent: str) -> Iterator[tuple[str, str]]:
    # why: the payload carries agent_id only inside a subagent; the agent frontmatter hook covers named agents
    if not agent:
        return
    try:
        if text_lands(command):
            yield "subagent-land", ""
    except shell_parse.TooDeep:  # why: line_problems refuses it as nested-shells
        return
