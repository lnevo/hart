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
import land_python
import land_words
import shell_parse
import subagent_git
import subagent_interp
from land_words import GOALS, UNSEEN, may_be, named
from shell_parse import SimpleCommand

SCRIPTS = {
    "ship.py": ("land", "land-wait", "highball", "highball-wait"),
    "lanes.py": ("takeover",),
    "housekeeping.py": ("run",),
}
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
TEXT_PROGRAMS = {"awk", "gawk", "mawk", "nawk", "osascript"}
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)\s*[:+?!]*=(.*)", re.S)
GOAL_VAR = re.compile(r"\.[\w.]*\s*[:+?!]*=(.*)", re.S)
# why: make puts these into a recipe unquoted, as it does each lower-case name (py_guard, sh_arg); the rest is data
RECIPE_VARS = {"PY", "PY_VERSION", "HART_VENV", "SHELL", "MAKE", "CMD", "DAYS", "CI", "HOME"}
MAKE_FLAGS = {"MAKEFLAGS", "GNUMAKEFLAGS", "MFLAGS"}
MAKE_FUNCTION = re.compile(r"\$[({](?:shell|eval|call)\b")
FILE_JOINED = re.compile(r"(?:--file=|--makefile=|-[^-\s]*?f)(.+)")
FILE_OPTION = re.compile(r"--file|--makefile|-[^-\s]*f")
MERGE_ENDPOINT = re.compile(r"/merges?/?(?:\?.*)?$")
UNSEEN_RUNNERS = {"eval", "source", "."}
FD_PATH = re.compile(r"/dev/fd/|/proc/[^/]+/fd/|[<>]\(")
MAX_DEPTH = 6


class Line(NamedTuple):
    """The commands of one line, what its variables hold, and the text that decides a word nobody can read."""

    found: Sequence[SimpleCommand]
    values: Mapping[str, Sequence[str]]
    around: str
    depth: int = 0

    def judge(self, text: str, around: str = "") -> bool:
        return text_lands(text, around or self.around, self.depth + 1)

    def held(self, text: str) -> str:
        names = {n for m in land_words.VARIABLE.finditer(text) if (n := m.group(1) or m.group(2))}
        set_here = "\n".join(v for n in sorted(names) for v in self.values.get(n, ()))
        unset = not names <= set(self.values) or re.search(r"\$[@*]", text)
        return "\n".join([text, set_here, self.around if unset else ""])

    def doubtful(self, *texts: str) -> bool:
        return named(self.held("\n".join(texts)))

    def fed(self, cmd: SimpleCommand) -> str:
        fed = acts.feeders(self.found, cmd) if (cmd.input_unseen or cmd.from_input) else []
        if cmd.from_input:
            fed += [c for c in self.found if c.part == cmd.part and c is not cmd and c not in fed]
        return "\n".join(" ".join(c.words) + "\n" + c.stdin for c in fed)

    def unread(self, cmd: SimpleCommand, text: str = "") -> bool:
        # why: the text that feeds a program the guard cannot read: its words, its heredoc, the commands piping in
        return self.doubtful(text or " ".join(cmd.words), cmd.stdin, self.fed(cmd))


def inline_path(word: str) -> bool:
    # why: a /dev/fd, /proc/*/fd, stdin or <(...) operand (bare or after -f/--file=) reads text held on the line
    joined = FILE_JOINED.fullmatch(word)
    values = [word, joined.group(1)] if joined else [word]
    return any(v in shell_parse.STDIN_PATHS or FD_PATH.match(v) for v in values)


def inline_text(line: Line, cmd: SimpleCommand) -> str:
    # why: every heredoc and herestring on any fd, each <(...) or >(...) body and the commands piping in
    subs = [w for w in cmd.words if re.search(r"[<>]\(", w)]
    fed = acts.feeders(line.found, cmd) if cmd.input_unseen else []
    piped = [" ".join(c.words) + "\n" + c.stdin for c in fed]
    return "\n".join([cmd.stdin, *shell_parse.operands(list(cmd.words[1:]))[1], *subs, *piped])


def interprets(head: str) -> bool:
    return head in shell_parse.SHELLS or bool(acts.INTERPRETER.fullmatch(head)) or head == "hart-python"


def reads_inline(line: Line, cmd: SimpleCommand, head: str, ops: list[str]) -> bool:
    # why: a shell, interpreter or make whose operand reads its own inline input runs that text: check it all
    runs = interprets(head)
    if not (runs or head in ("make", "gmake") or inline_path(cmd.words[0])):
        return False
    script = subagent_interp.script_index("python" if head == "hart-python" else head, ops) if runs else None
    odd = script is not None and script >= 0 and not regular(ops[script])
    # why: interpreter_lands reads the code an interpreter takes from its own stdin
    plain = shell_parse.STDIN_PATHS if runs else set()
    if not (odd or any(inline_path(w) for w in cmd.words if w not in plain)):
        return False
    return named(inline_text(line, cmd))


def regular(word: str) -> bool:
    return not (inline_path(word) or word.startswith(("/dev/", "/proc/")) or UNSEEN.search(word))


def dropped_goals(words: Sequence[str]) -> bool:
    # why: the words are dequoted, so a quoted '>' or '<<<' value (make -o '>' land) looks like a redirect
    for i, word in enumerate(words[1:-1], 1):
        found = shell_parse.REDIRECT.fullmatch(word)
        if found and not found.group(2) and words[i + 1] in GOALS:
            return True
    return False


def module(ops: list[str]) -> tuple[str, list[str]] | None:
    # why: python -m NAME (or -mNAME, -um NAME) runs the module NAME; -c and the other code options give None
    i = 0
    while i < len(ops):
        how, at = subagent_interp.cluster(ops[i], "python")
        if how == "code":
            word = ops[i]
            if word[at] != "m":
                return None
            if word[at + 1 :]:
                return word[at + 1 :], ops[i + 1 :]
            return (ops[i + 1], ops[i + 2 :]) if i + 1 < len(ops) else None
        i += 2 if how == "next" else 1
    return None


def python_code(cmd: SimpleCommand, ops: list[str]) -> tuple[str, list[str]]:
    # why: the code python -c or a heredoc holds and the arguments it gets; "" when the line does not show the code
    i = 0
    while i < len(ops) and ops[i].startswith("-") and ops[i] not in shell_parse.STDIN_PATHS:
        how, at = subagent_interp.cluster(ops[i], "python")
        if how == "code" and ops[i][at] == "c":
            rest = ops[i][at + 1 :]
            return (rest, ops[i + 1 :]) if rest else ("".join(ops[i + 1 : i + 2]), ops[i + 2 :])
        i += 2 if how == "next" else 1
    here = shell_parse.operands(list(cmd.words[1:]))[1]
    return "" if cmd.input_unseen else "\n".join(t for t in (cmd.stdin, *here) if t), ops[i + 1 :]


def python_lands(line: Line, cmd: SimpleCommand, ops: list[str]) -> bool:
    code, argv = python_code(cmd, ops)
    if not code or cmd.from_input:
        return line.unread(cmd)
    # why: a value a bare $ or $(...) leaves in the code is text the shell puts there
    shown = line.held(code) if UNSEEN.search(code) else code
    found = land_python.lands(land_python.Program(code, argv, line.fed(cmd) + shown), line.judge)
    return line.unread(cmd) if found is None else found


def scripts_in(line: Line, ops: Sequence[str]) -> bool:
    # why: python -m cProfile factory/ship.py land, coverage run -m ship land, runpy factory.ship land
    for i, word in enumerate(ops):
        leaf = shell_parse.base(word).removeprefix("-m")
        name = leaf if leaf.endswith(".py") else leaf.rsplit(".", 1)[-1] + ".py"
        if name in SCRIPTS and subcommand_lands(line, name, list(ops[i + 1 :])):
            return True
    return False


def module_lands(line: Line, cmd: SimpleCommand, name: str, ops: list[str]) -> bool:
    if cmd.from_input and "{}" in name:
        return line.unread(cmd)
    leaf = name.rsplit(".", 1)[-1]
    if leaf + ".py" in SCRIPTS:
        return subcommand_lands(line, leaf + ".py", ops, cmd)
    if leaf in READS_FILES or name.split(".")[0] in READS_FILES:
        return False
    if UNSEEN.search(name) or leaf in RUNS_CODE:
        return line.unread(cmd)
    return scripts_in(line, ops) or after_dashes(line, ops)


def help_only(ops: Sequence[str]) -> bool:
    return bool({"-h", "--help"} & set(ops[: ops.index("--")] if "--" in ops else ops))


def subcommand_lands(line: Line, script: str, ops: list[str], cmd: SimpleCommand | None = None) -> bool:
    if help_only(ops):
        return False
    sub = next((a for a in ops if not a.startswith("-")), "")
    if not sub:
        return bool(cmd and (cmd.from_input or cmd.input_unseen)) and line.unread(cmd)
    for reading in land_words.readings(sub, line.values):
        if may_be(reading, SCRIPTS[script]) or may_be(reading.split(" ")[0], SCRIPTS[script]):
            return True
        if UNSEEN.search(reading) and line.doubtful(sub, *ops):
            return True
    return False


def after_dashes(line: Line, ops: Sequence[str]) -> bool:
    return "--" in ops and line.judge(shlex.join(ops[ops.index("--") + 1 :]))


def words_land(line: Line, ops: Sequence[str]) -> bool:
    return any(line.judge(shlex.join(ops[i:])) or (" " in ops[i] and line.judge(ops[i])) for i in range(len(ops)))


def script_lands(line: Line, cmd: SimpleCommand, script: str, ops: list[str]) -> bool:
    for reading in land_words.readings(script, line.values):
        name = shell_parse.base(reading)
        for landing in (s for s in SCRIPTS if may_be(name, [s])):
            if subcommand_lands(line, landing, ops, cmd):
                return True
        if name in RUNS_WORDS and words_land(line, ops):
            return True
        if UNSEEN.search(name) and line.unread(cmd):
            return True
    return after_dashes(line, ops)


def interpreter_lands(line: Line, cmd: SimpleCommand, head: str, ops: list[str]) -> bool:
    name = "python" if head == "hart-python" else head
    if name in shell_parse.SHELLS:
        # why: the text a shell shows on the line is read as commands of its own; the rest comes from elsewhere
        return (cmd.input_unseen or cmd.from_input) and line.unread(cmd)
    at = subagent_interp.script_index(name, ops)
    if at is not None and at >= 0:
        hidden = cmd.from_input and "{}" in ops[at]
        return line.unread(cmd) if hidden else script_lands(line, cmd, ops[at], ops[at + 1 :])
    if not name.startswith("python"):
        return line.unread(cmd) and bool(STARTS.search(" ".join(cmd.words) + cmd.stdin) or cmd.input_unseen)
    run = module(ops) if at == -1 else None
    return module_lands(line, cmd, *run) if run else python_lands(line, cmd, ops)


def reads_makefile(ops: list[str]) -> bool:
    for i, a in enumerate(ops):
        joined = FILE_JOINED.fullmatch(a)
        if joined and joined.group(1) in shell_parse.STDIN_PATHS:
            return True
        if FILE_OPTION.fullmatch(a) and ops[i + 1 : i + 2] and ops[i + 1] in shell_parse.STDIN_PATHS:
            return True
    return False


def goals(ops: list[str]) -> list[str]:
    out: list[str] = []
    for a in ops:
        if a.startswith("-") or ASSIGNMENT.fullmatch(a):
            continue
        goal = GOAL_VAR.fullmatch(a)
        out += goal.group(1).split() if goal else [a]
    return out


def goal_lands(line: Line, goal: str) -> bool:
    for reading in land_words.readings(goal, line.values):
        # why: make reads ./land as land
        words = [re.sub(r"^(?:\./+)+", "", w) for w in (reading.split() if not UNSEEN.search(reading) else [reading])]
        if any(may_be(w, GOALS) or w.startswith(tuple(f"{g}-" for g in GOALS)) for w in words):
            return True
        # why: a goal some program prints ($(cat x | rev)) could be any; one a variable holds is judged by the text
        if land_words.SUBSTITUTION.search(reading) and not land_words.literal(reading):
            return True
        if UNSEEN.search(reading) and not land_words.literal(reading) and line.doubtful(goal):
            return True
    return False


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
    targets = goals(ops)
    if any(goal_lands(line, g) for g in targets) or dropped_goals(cmd.words) or make_vars_land(line, cmd, ops):
        return True
    unseen = cmd.from_input or cmd.input_unseen
    return (unseen and line.unread(cmd, " ".join(targets) or "make")) or (reads_makefile(ops) and line.unread(cmd))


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
    word, rest = cmd.words[0], shlex.join(cmd.words[1:])
    for reading in land_words.readings(word, line.values):
        if not land_words.WILD.search(reading):
            if line.judge(f"{reading} {rest}"):
                return True
        elif line.unread(cmd) or any(may_be(w, GOALS) for w in cmd.words[1:] if land_words.WILD.search(w)):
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
    spaced = any(
        " " in v for m in land_words.VARIABLE.finditer(cmd.words[0]) for v in line.values.get(m[1] or m[2], ())
    )
    if not head or spaced:
        return hidden_lands(line, cmd)
    if head in UNSEEN_RUNNERS:
        return line.unread(cmd)
    if reads_inline(line, cmd, head, ops):
        return True
    if interprets(head):
        return interpreter_lands(line, cmd, head, ops)
    if head in ("make", "gmake"):
        return make_lands(line, cmd, ops)
    if head == "gh":
        return gh_merges(line, ops)
    if head in TEXT_PROGRAMS:
        return line.unread(cmd) and bool(STARTS.search(" ".join(cmd.words[1:])))
    if head in RUNS_WORDS and scripts_in(line, ops):
        return True
    return (head in RUNS_WORDS or head.endswith((".py", ".sh"))) and script_lands(line, cmd, head, ops)


def written_then_run(line: Line) -> bool:
    # why: a line may write a script and run it; the text it writes is then a program
    for cmd in line.found:
        ops = shell_parse.operands(list(cmd.words))[0]
        at = subagent_interp.script_index("python", ops[1:]) if ops and interprets(program(cmd)) else None
        script = ops[at + 1] if at is not None and at >= 0 else "".join(ops[:1])
        # why: a plain program name (git, sed) is no script the line wrote
        name = shell_parse.base(script) if re.search(r"[./]", script) else ""
        writers = [c for c in line.found if c is not cmd and name and writes(c, name)]
        runs = Written(program(cmd) if len(ops) > 1 else "", name, ops[(at or 0) + 2 :])
        if any(written_lands(line, runs, text) for c in writers for text in contents(c)):
            return True
    return False


class Written(NamedTuple):
    runner: str
    name: str
    argv: Sequence[str]


def written_lands(line: Line, runs: Written, text: str) -> bool:
    if runs.runner.startswith("python") or runs.runner == "hart-python" or runs.name.endswith(".py"):
        found = land_python.lands(land_python.Program(text, runs.argv), line.judge)
        return line.judge(text) if found is None else found
    if runs.runner and runs.runner not in shell_parse.SHELLS:
        return named(text) and bool(STARTS.search(text))
    return named(text) and line.judge(text)


def writes(cmd: SimpleCommand, name: str) -> bool:
    if any(shell_parse.base(f) == name for f in acts.written_files(cmd.words)):
        return True
    held = "\n".join(cmd.words[1:]) + cmd.stdin
    return bool(cmd.words) and program(cmd).startswith(("python", "tee")) and name in held


def contents(cmd: SimpleCommand) -> list[str]:
    if program(cmd).startswith("python"):
        code = python_code(cmd, shell_parse.operands(list(cmd.words[1:]))[0])[0]
        return land_python.strings(code)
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
