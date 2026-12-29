"""Split a shell command line into the simple commands it would run, for the guards in this folder.

main_guard.py and subagent_guard.py both read commands through this module, so they see the same commands.
`simple_commands` finds every command a line runs: the parts between `;`, `&&`, `||`, `|`, `&`, newlines and
subshell parentheses; the text of `$(...)`, backticks and `<(...)`, nested too; heredoc bodies; a shell's `-c`
text; `find -exec`; and the command behind a wrapper (env, nohup, time, timeout, sudo, nice, exec, command,
xargs, watch, eval, trap, zsh's noglob and others in WRAPPERS and LINE_WRAPPERS) or a keyword (if, then, do,
while, until, `!`, `{`). Each command comes back with its program first and the VAR=value words in front of it apart.

It runs nothing and expands only a literal NAME=value set before its use (line_values) and, in a loop's body,
a `for NAME in` list of plain words (spelled_commands, shell_loops.py). `#` starts no comment: what follows is read.
A `case` pattern's `)` splits the line as a subshell's does, so the pattern word reads as a command of its own. A line it cannot split (an unbalanced quote, `$(` or backtick) raises
ParseError; `rough_commands` is the fallback split, which ignores quotes. A guardrail, not a security boundary.

With `marked=True` the words keep where a `$` or backtick came from: LITERAL_DOLLAR and LITERAL_TICK stand for one
that is quoted or escaped (it expands nothing), QUOTED_DOLLAR for a `$` or `$(` inside double quotes (it
expands, but its value is not split into words), and ANSI_C for the `$` of a `$'...'` word; a bare `$` is an
expansion whose value the shell splits. Without it the words hold plain `$` and backticks.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import NamedTuple, TypeVar

import shell_loops
from shell_scan import ANSI_C as ANSI_C
from shell_scan import LITERAL_DOLLAR as LITERAL_DOLLAR
from shell_scan import LITERAL_TICK as LITERAL_TICK
from shell_scan import QUOTED_DOLLAR, UNMARK, ParseError, _Part, _Scanner

MAX_DEPTH = 8  # nested substitutions, shells and wrappers
_IDS = itertools.count(1)
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.S)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
CLOSERS = {"fi", "done", "esac", "}", "]]"}
LOOP_HEADS = {"for", "select", "case", "function", "coproc", "repeat"}  # _keyword reads a body in the same part
SETTERS = {"export", "declare", "typeset", "local", "readonly"}  # builtins whose NAME=value words set variables
# Wrappers that run the rest of their words as a command, and their options that take the next word as a value.
WRAPPERS: dict[str, frozenset[str]] = {
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "nohup": frozenset(),
    "time": frozenset({"-f", "--format", "-o", "--output"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "sudo": frozenset(
        {
            "-u",
            "-g",
            "-h",
            "-p",
            "-C",
            "-D",
            "-r",
            "-t",
            "-U",
            "-T",
            "-R",
            "--user",
            "--group",
            "--host",
            "--prompt",
            "--chdir",
            "--role",
            "--type",
            "--other-user",
            "--command-timeout",
            "--chroot",
            "--close-from",
        }
    ),
    "nice": frozenset({"-n", "--adjustment"}),
    "exec": frozenset({"-a"}),
    "command": frozenset(),
    "builtin": frozenset(),
    "xargs": frozenset(
        {
            "-I",
            "-L",
            "-n",
            "-P",
            "-s",
            "-d",
            "-E",
            "-a",
            "--arg-file",
            "--delimiter",
            "--max-args",
            "--max-procs",
            "--max-chars",
            "--max-lines",
            "--process-slot-var",
        }
    ),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
    "setsid": frozenset(),
    "ionice": frozenset({"-c", "--class", "-n", "--classdata", "-p", "--pid", "-P", "--pgid", "-u", "--uid"}),
    "doas": frozenset({"-u", "-C"}),
    "chronic": frozenset(),
    "unbuffer": frozenset(),
    "caffeinate": frozenset({"-t", "-w"}),
    "uvx": frozenset({"--with", "--from", "--python", "-p", "--index", "--index-url"}),
    "npx": frozenset({"-p", "--package"}),
    "noglob": frozenset(),
    "nocorrect": frozenset(),
    "-": frozenset(),  # zsh's precommand modifiers
    "arch": frozenset({"-arch", "-d", "-e"}),  # macOS: runs the program for an arch
}
# Wrappers whose words after the options are joined into one command line, as `sh -c` would read it.
LINE_WRAPPERS: dict[str, frozenset[str]] = {
    "watch": frozenset({"-n", "--interval"}),
    "eval": frozenset(),
    "parallel": frozenset({"-j", "--jobs", "-S", "--sshlogin", "-N", "-n", "-L", "-I", "--max-args"}),
    "trap": frozenset(),  # its action runs later (DEBUG: before each command); the signal names read as words
}
# Launchers that run a command after their subcommand: uv run, poetry run, pdm run, pipx run.
RUNNERS: dict[str, frozenset[str]] = {
    "uv": frozenset(
        {
            "--with",
            "--with-requirements",
            "--python",
            "-p",
            "--project",
            "--directory",
            "--package",
            "--extra",
            "--group",
            "--env-file",
            "--index",
            "--index-url",
            "-w",
        }
    ),
    "poetry": frozenset(),
    "pdm": frozenset(),
    "pipx": frozenset({"--spec", "--python"}),
}
UV_MORE = frozenset(
    "-C -P -f -i --allow-insecure-host --cache-dir --color --config-file --config-setting --config-settings"
    " --config-settings-package --default-index --exclude-newer --exclude-newer-package --extra-index-url --find-links"
    " --fork-strategy --index-strategy --keyring-provider --link-mode --max-recursion-depth --no-binary-package"
    " --no-build-isolation-package --no-build-package --no-editable-package --no-extra --no-group --no-sources-package"
    " --only-group --prerelease --prerelease-package --preview-features --python-fetch --python-platform"
    " --python-preference --refresh-package --reinstall-package --resolution --trusted-host --upgrade-group"
    " --upgrade-package --with-editable".split()
)
STDIN_PATHS = {"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}  # a shell given one reads its stdin
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
FLOCK_VALUE = frozenset({"-w", "--timeout", "-E", "--conflict-exit-code"})
# A redirection word: its operator, then its target joined (2>/dev/null, 2>&1, <f) or in the next word (> f).
REDIRECT = re.compile(r"(?:\d*|\{[A-Za-z_]\w*\})(&>>?[|!]?|>>?&?[|!]?|<&|<>|<<<|<)(.*)", re.S)
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


READINGS = ("known", "follow", "apart")  # "known": without UV_MORE; a guard stops what any of them stops
Found = TypeVar("Found")
_reading = "follow"
_differ: set[str] = set()


def readings(check: Callable[[], Iterator[Found]]) -> Iterator[Found]:
    global _reading
    _differ.clear()
    try:
        for _reading in READINGS:
            if _reading == "known" or _reading in _differ:
                yield from check()
    finally:
        _reading = "follow"


class TooDeep(ParseError):
    """Substitutions, shells or wrappers nest deeper than MAX_DEPTH."""


@dataclass(frozen=True)
class SimpleCommand:
    """One command a line runs. `words` starts with the program (empty for a line of assignments only);
    `assigned` holds the VAR=value words in front of it; `stdin` holds the heredoc bodies it reads;
    `from_input` is True when xargs or find adds words that the text does not show (such as `{}`); `input_unseen`
    is True when its stdin comes from a pipe, or for a shell with no script, from a `<` file or `<(...)`."""

    words: tuple[str, ...]
    assigned: Mapping[str, str] = field(default_factory=dict)
    stdin: str = ""
    from_input: bool = False
    input_unseen: bool = False
    loop_name: str = ""
    loops: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # why: main_guard follows a cd only in its group: `(N` subshell, `$N` substitution, `-N` text read again (eval).
    scope: tuple[str, ...] = ()
    # why: line_values gives each top-level part the NAME=value parts that surely ran before it; -1 is none
    part: int = -1
    # why: a launcher may run its command in another checkout, so main_guard never counts a new branch made there
    elsewhere: bool = False
    # why: a group's `} > F`, `> F cmd` and `bash -c TEXT > F` redirect where no command's words show it
    redirects: tuple[str, ...] = ()
    # why: `bash -c 'cat > "$0"' F` hands its text words that text does not show
    arguments: tuple[str, ...] = ()


def apart(cmd: SimpleCommand) -> bool:
    return cmd.elsewhere and _reading == "apart"


def base(word: str) -> str:
    """The program name of a word that may be a path. A leading `=` goes: zsh runs `=git` as the path of git."""
    return re.split(r"[/\\]", word.removeprefix("="))[-1]


def _option_words(words: list[str]) -> list[str]:
    """The option words at the start of `words`, up to the first other word or `--`."""
    found = []
    for word in words:
        if not word.startswith("-") or word in ("-", "--"):
            break
        found.append(word)
    return found


def _redirect_size(words: Sequence[str]) -> int:
    # why: `<(cmd)` is a word, the name of a file; only a bare operator redirects
    found = None if not words or words[0].startswith(("<(", ">(")) else REDIRECT.fullmatch(words[0])
    return 0 if found is None else 1 if found.group(2) else 2


def _skip(words: list[str]) -> list[str]:
    # why: `nice >f -n 5 cmd` runs `nice -n 5 cmd`: a redirection may stand among a wrapper's options
    while size := _redirect_size(words):
        del words[:size]
    return words


def _options(words: list[str], takes_value: frozenset[str]) -> list[str]:
    """`words` after a wrapper's options: a value option also drops its value; `--` ends the options."""
    while _skip(words) and words[0].startswith("-") and words[0] != "-":
        opt = words.pop(0)
        if opt == "--":
            break
        if opt in takes_value and _skip(words):
            words.pop(0)
    return _skip(words)


class _Reading(NamedTuple):
    depth: int
    rough: bool

    def deeper(self) -> "_Reading":
        return self._replace(depth=self.depth + 1)


def _drop_lead(words: list[str], assigned: dict[str, str]) -> list[str]:
    words = list(words)
    while words:  # assignments and redirections may stand before the program
        redirect = REDIRECT.fullmatch(words[0])
        if redirect:
            words = words[1:] if redirect.group(2) else words[2:]
        elif ASSIGNMENT.fullmatch(words[0]):
            name, value = words.pop(0).split("=", 1)
            assigned[name] = value
        else:
            break
    return words


def _redirections(words: Sequence[str]) -> tuple[list[str], list[str]]:
    kept: list[str] = []
    moved: list[str] = []
    i = 0
    while i < len(words):
        size = _redirect_size(words[i : i + 1])
        (moved if size else kept).extend(words[i : i + max(size, 1)])
        i += max(size, 1)
    return kept, moved


def _holding(
    found: list[SimpleCommand], redirects: Sequence[str] = (), arguments: Sequence[str] = ()
) -> list[SimpleCommand]:
    if not redirects and not arguments:
        return found
    first = found[0] if found else SimpleCommand(())
    held = replace(first, redirects=(*redirects, *first.redirects), arguments=(*arguments, *first.arguments))
    return [held, *found[1:]]


def _unwrap(
    words: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand]:
    """The commands one part runs: assignments split off, then keywords, wrappers and shells removed."""
    if reading.depth > MAX_DEPTH:
        raise TooDeep("nested shells or wrappers")
    words = _drop_lead(words, assigned)
    if not words:
        return [SimpleCommand((), assigned, stdin, from_input)]
    head = base(words[0])
    if head in KEYWORDS or head in CLOSERS or head in LOOP_HEADS:
        return _keyword(words, assigned, from_input, stdin, reading)
    plain = _redirections(words[1:])[0]
    inline = _env_text(plain) if head == "env" else _su_text(plain) if head == "su" else None
    if inline is not None:
        return _again(inline, reading, from_input, assigned)
    if head == "command" and any(w in ("-v", "-V") for w in _option_words(words[1:])):
        return [SimpleCommand(tuple(words), assigned, stdin, from_input)]  # a lookup: it runs nothing
    unwrapped = _wrapper(words, assigned, from_input, stdin, reading)
    if unwrapped is not None:
        return unwrapped
    if head in SHELLS:
        return _shell(words, assigned, from_input, stdin, reading)
    found = [SimpleCommand(tuple(words), assigned, stdin, from_input)]
    if head == "find":
        found += _find_exec(words, reading)
    return found


def _keyword(
    words: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand]:
    head = base(words[0])
    if head in KEYWORDS:
        return _unwrap(words[1:], assigned, from_input, stdin, reading)
    if head in CLOSERS:
        return _unwrap(words[1:], assigned, from_input, stdin, reading) if len(words) > 1 else []
    if head in ("function", "coproc", "repeat"):
        # why: `function f { cmd; }` and `coproc NAME { cmd; }` hold the body's first command in this part
        body = words[words.index("{") :] if "{" in words else words[1 if head == "coproc" else 2 :]
        return _unwrap(body, assigned, from_input, stdin, reading.deeper()) if body else []
    name = words[1] if head in ("for", "select") and len(words) > 1 and NAME.fullmatch(words[1]) else ""
    return [SimpleCommand((), {}, "", from_input, loop_name=name)] if name else []


def _wrapper(
    words: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand] | None:
    head = base(words[0])
    if head in WRAPPERS:
        rest = _options(words[1:], WRAPPERS[head])
        if head == "timeout" and rest:
            rest = rest[1:]  # the duration
        if from_input and head != "xargs" and not _redirections(rest)[0]:
            return [SimpleCommand((words[0],), assigned, stdin, True)]  # why: `xargs env` runs the words it reads
        return _unwrap(rest, assigned, from_input or head == "xargs", stdin, reading.deeper())
    if head == "flock":
        return _flock(words[1:], assigned, from_input, stdin, reading)
    if head in LINE_WRAPPERS:
        rest = _options(words[1:], LINE_WRAPPERS[head])
        rest = rest[: next((i for i, w in enumerate(rest) if w in (":::", "::::")), len(rest))]
        if not _redirections(rest)[0]:  # why: parallel with no command runs the lines of its input or of its ::: words
            return [SimpleCommand(tuple(words), assigned, stdin, True)] if head == "parallel" else []
        return _again(" ".join(rest), reading, from_input or head == "parallel", assigned)
    if head in RUNNERS and len(words) > 1:
        more = UV_MORE if head == "uv" else frozenset()
        _differ.update({"apart", "follow"} if more & set(words) else {"apart"})
        takes_value = RUNNERS[head] if _reading == "known" else RUNNERS[head] | more
        rest = _options(words[1:], takes_value)
        if rest[:1] == ["run"]:
            rest = _options(rest[1:], takes_value)
            rest = ["python", *rest] if head == "uv" and rest[:1] == ["-"] else rest
            found = _unwrap(rest, assigned, from_input, stdin, reading.deeper())
            return [replace(c, elsewhere=True) for c in found]
    return None


def _shell(
    words: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand]:
    rest = words[1:]
    reads_stdin = exits = False
    while _skip(rest) and rest[0].startswith(("-", "+")) and rest[0] not in ("-", "--"):
        opt = rest.pop(0)
        if opt in ("-o", "+o", "-O", "+O") and _skip(rest):
            rest.pop(0)
        elif opt.startswith("-") and not opt.startswith("--") and "c" in opt[1:]:
            kept = _redirections(rest)[0]
            at = next((i for i, w in enumerate(kept) if not w.startswith("-") and w), None)
            if at is None:  # xargs bash -c: the text comes from its input
                return [SimpleCommand((words[0],), assigned, "", from_input, input_unseen=True)]
            return _holding(_again(kept[at], reading, from_input, assigned), arguments=kept[at + 1 :])
        reads_stdin = reads_stdin or (opt.startswith("-") and not opt.startswith("--") and "s" in opt[1:])
        exits = exits or opt in ("--version", "--help")
    rest = rest[1:] if rest[:1] == ["--"] else rest
    script = operands(rest)[0]
    _words, here, redirected = operands(words[1:])
    if "".join(_redirections(rest)[0][:1]).startswith("<("):  # why: `bash <(cmd) on` runs what cmd prints
        return [SimpleCommand((words[0],), assigned, "", from_input, input_unseen=True)]
    if script and script[0] not in STDIN_PATHS and not reads_stdin:
        return _unwrap(rest, assigned, from_input, stdin, reading.deeper())
    if exits and not script:
        return []  # bash --version prints and runs nothing
    # A shell with no script or -c text (or with -s, whose words are its arguments) runs its stdin: a heredoc
    # body or herestring. Code from a pipe, a file or `<(...)` is not in the line: the command gets
    # input_unseen and no stdin, so a guard can tell it reads code it cannot see.
    code = "" if redirected else "\n".join(t for t in (stdin, *here) if t)
    return [
        SimpleCommand((words[0],), assigned, code, from_input, input_unseen=redirected),
        *(_again(code, reading, from_input, assigned) if code else []),
    ]


def _find_exec(words: list[str], reading: _Reading) -> list[SimpleCommand]:
    found = []
    for i, word in enumerate(words):
        if word in FIND_EXEC:
            inner = words[i + 1 :]
            inner = inner[: next((k for k, w in enumerate(inner) if w in (";", "+", "\\;")), len(inner))]
            found += _unwrap(inner, {}, True, "", reading.deeper())
    return found


def operands(words: list[str]) -> tuple[list[str], list[str], bool]:
    """A command's words without its redirections: (the other words, the herestring texts, True when a `<`
    redirect, `<(...)` among them, feeds its stdin)."""
    kept: list[str] = []
    here: list[str] = []
    redirected = False
    words = list(words)
    while words:
        word = words.pop(0)
        redirect = REDIRECT.fullmatch(word)
        if redirect is None:
            kept.append(word)
            continue
        target = redirect.group(2) or (words.pop(0) if words else "")
        if redirect.group(1) == "<<<":
            here.append(target)
        elif redirect.group(1) in ("<", "<&", "<>"):
            redirected = True
    return kept, here, redirected


def _env_text(args: list[str]) -> str | None:
    """The text `env -S TEXT` (or --split-string) splits and runs, with the words after it; None without -S."""
    i = 0
    while i < len(args) and args[i].startswith("-") and args[i] != "--":
        opt = args[i]
        if opt in ("-S", "--split-string") or opt.startswith("--split-string="):
            return " ".join([*opt.split("=", 1)[1:], *args[i + 1 :]])
        if not opt.startswith("--") and "S" in opt[1:]:
            return " ".join([opt[opt.index("S", 1) + 1 :], *args[i + 1 :]])
        i += 2 if opt in WRAPPERS["env"] else 1
    return None


def _su_text(args: list[str]) -> str | None:
    """The text `su ... -c TEXT` (or --command, --session-command) has a shell run; None without one."""
    for i, opt in enumerate(args):
        if opt in ("-c", "--command", "--session-command"):
            return args[i + 1] if i + 1 < len(args) else ""
        if opt.startswith(("--command=", "--session-command=")):
            return opt.split("=", 1)[1]
        if opt.startswith("-") and not opt.startswith("--") and "c" in opt[1:]:
            return opt[opt.index("c", 1) + 1 :] or (args[i + 1] if i + 1 < len(args) else "")
    return None


def _flock(
    args: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand]:
    """flock's command: `flock [opts] FILE CMD...`, or the text of -c/--command, which a shell runs."""
    while _skip(args) and args[0].startswith("-") and args[0] != "--":
        opt = args.pop(0)
        if opt in ("-c", "--command") and _skip(args):
            return _again(args[0], reading, from_input, assigned)
        if opt in FLOCK_VALUE and _skip(args):
            args.pop(0)
    args = _skip(args[1:]) if args[:1] == ["--"] else args
    return _unwrap(args[1:], assigned, from_input, stdin, reading.deeper()) if len(args) > 1 else []


def _again(text: str, reading: _Reading, from_input: bool, assigned: Mapping[str, str]) -> list[SimpleCommand]:
    """The commands of text a shell reads again, one level deeper."""
    mark = f"-{next(_IDS)}"
    return [replace(c, scope=(mark, *c.scope)) for c in _expand(text, reading.deeper(), from_input, assigned)]


def _expand(
    text: str, reading: _Reading, from_input: bool = False, assigned: Mapping[str, str] | None = None
) -> list[SimpleCommand]:
    """The commands in `text`; each part starts with the `assigned` words of the command that holds the text."""
    if reading.depth > MAX_DEPTH:
        raise TooDeep("nested substitutions or shells")
    text = text.translate(UNMARK)  # a shell reads this text again: its quotes count, not the outer ones
    scanner = _Scanner(text)
    subs: Sequence[tuple[_Part | None, str]]
    if reading.rough:
        parts = [_Part(words=p.split()) for p in re.split(r"[;&|()\n]", text)]
        subs = [(None, m.group(1) or m.group(2) or "") for m in re.finditer(r"\$\(([^()]*)\)|`([^`]*)`", text)]
    else:
        parts, subs = scanner.scan()

    def inner(held: list[str], scope: tuple[str, ...]) -> list[SimpleCommand]:
        found = []
        for sub in held:
            mark = f"${next(_IDS)}"
            found += [replace(c, scope=(*scope, mark, *c.scope)) for c in _expand(sub, reading.deeper())]
        return found

    found = inner([sub for p, sub in subs if not any(p is q for q in parts)], ())
    groups: list[str] = []
    in_loops = [{}] * len(parts) if reading.rough else shell_loops.body_values([p.words for p in parts])
    for index, (part, loops) in enumerate(zip(parts, in_loops)):
        for c in part.before:
            if c == "(":
                groups.append(f"({next(_IDS)}")
            elif c == ")" and groups:
                groups.pop()
        scope = tuple(groups)
        held = inner([sub for p, sub in subs if p is part], scope)
        cmds = _unwrap(part.words, dict(assigned or {}), from_input, "\n".join(part.stdin), reading)
        cmds = _holding(cmds, redirects=_redirections(part.words)[1])
        piped = reading.rough or "|" in part.before.replace("||", "")
        cmds = [replace(c, input_unseen=c.input_unseen or piped, scope=(*scope, *c.scope)) for c in cmds]
        top = index if reading.depth == 0 and not reading.rough else -1
        found += [replace(c, loops={**loops, **c.loops}, part=max(top, c.part)) for c in [*held, *cmds]]
    return found


def _unmarked(cmd: SimpleCommand) -> SimpleCommand:
    return replace(
        cmd,
        words=tuple(w.translate(UNMARK) for w in cmd.words),
        assigned={k: v.translate(UNMARK) for k, v in cmd.assigned.items()},
        stdin=cmd.stdin.translate(UNMARK),
        redirects=tuple(w.translate(UNMARK) for w in cmd.redirects),
        arguments=tuple(w.translate(UNMARK) for w in cmd.arguments),
    )


def simple_commands(text: str, marked: bool = False) -> list[SimpleCommand]:
    """Every command `text` runs, substitutions first. Raises ParseError when the line cannot be split, and
    TooDeep when it nests past MAX_DEPTH. `marked` keeps the marks on `$` and backticks (see the module text)."""
    found = _expand(text, _Reading(0, rough=False))
    return found if marked else [_unmarked(c) for c in found]


def rough_commands(text: str) -> list[SimpleCommand]:
    """The fallback for a line simple_commands cannot split: separators and words split with quotes ignored,
    and only innermost substitutions read. Raises TooDeep only."""
    return _expand(text, _Reading(0, rough=True))


LITERAL_WORD = r"[\w./@+,%:=~-]"
UNSEEN_CODE = re.compile(
    r"(?<![\w.-])(?:eval|source)(?![\w.-])|(?:^|[;&|({\n]|\b(?:then|do|else|builtin|command))\s*\.\s"
)
# why: the shell or a command sets these with no NAME in the line (read sets REPLY, cd sets PWD, IFS splits words)
SHELL_SET = frozenset(
    "IFS PS1 PS2 PS3 PS4 REPLY reply OPTARG OPTIND PWD OLDPWD RANDOM SECONDS LINENO PATH path HOME CDPATH cdpath argv"
    " status pipestatus PIPESTATUS match mbegin mend MATCH MBEGIN MEND MAPFILE COPROC SHLVL UID EUID PPID HISTCMD"
    " COLUMNS LINES GLOBIGNORE FUNCNAME ERRNO EPOCHSECONDS EPOCHREALTIME TTYIDLE _".split()
)


LEAD = re.compile(
    rf"[ \t]*(?:cd +{LITERAL_WORD}+|(?P<name>[A-Za-z_]\w*)=(?:(?P<bare>{LITERAL_WORD}*)|'(?P<single>[\w./@+,%:=~ -]*)'"
    rf"|\"(?P<double>[\w./@+,%:=~ -]*)\"))[ \t]*(?:;|&&|\n)"
)


def lead_values(text: str) -> dict[str, str]:
    # why: a later set, unset, read, export, printf -vNAME or loop changes NAME; source and eval run unseen text
    if UNSEEN_CODE.search(text):
        return {}
    values: dict[str, str] = {}
    at = 0
    while found := LEAD.match(text, at):
        if found["name"]:
            values[found["name"]] = next(v for v in found.group("bare", "single", "double") if v is not None)
        at = found.end()
    rest = text[at:]
    return {
        name: value
        for name, value in values.items()
        if value
        and name not in SHELL_SET
        and not name.startswith(("BASH", "ZSH"))
        and not shell_loops.mentioned(name, rest)
    }


PLAIN_VALUE = re.compile(r"([A-Za-z_]\w*)=([\w./@+,%:=~ -]+)", re.ASCII)
COMPOUND = KEYWORDS | CLOSERS | LOOP_HEADS | {"[["}


def _separator(before: str) -> str:
    # why: 'list' (nothing, `;`, newline) runs the next part whatever came before; 'and' only if it all succeeded
    sep = before.replace(" ", "").replace("\t", "")
    return "and" if sep == "&&" else "list" if set(sep) <= {";", "\n"} and ";;" not in sep else "other"


def line_values(text: str) -> list[dict[str, str]]:
    # why: NAME= in ( ), a compound, a pipe, `&` or `||` may not run, after `&&` only along that chain; read may reset
    parts = _Scanner(text.translate(UNMARK)).scan()[0]
    out: list[dict[str, str]] = []
    sure: dict[str, str] = {}
    chain: dict[str, str] = {}
    flat = not UNSEEN_CODE.search(text)
    for i, part in enumerate(parts):
        kind = _separator(part.before)
        chain = chain if kind == "and" else {}
        out.append({**sure, **chain})
        flat = flat and not set(part.before) & set("()") and not (part.words[:1] and part.words[0] in COMPOUND)
        # why: a `(` after `;`, `&` or a newline opens the next part; it does not decide whether this part ran
        after = (
            _separator(re.sub(r"(?<=[;\n&])\(+$", "", re.sub(r"[ \t]", "", parts[i + 1].before)))
            if i + 1 < len(parts)
            else "list"
        )
        found = [PLAIN_VALUE.fullmatch(w) for w in part.words]
        if flat and part.words and all(found) and kind != "other" and after != "other":
            (sure if kind == "list" else chain).update((m[1], m[2]) for m in found if m)
    keep = {
        name
        for name in {n for got in out for n in got}
        if name not in SHELL_SET
        and not name.startswith(("BASH", "ZSH"))
        and shell_loops.mentioned(name, text) == 1
        and re.search(rf"(?:^|[\s;&|]){name}=", text)
    }
    return [{k: v for k, v in got.items() if k in keep} for got in out]


def _spell(word: str, values: Mapping[str, str], splits: bool = False) -> str:
    for name, value in values.items():
        use = shell_loops.use(name)
        word = re.sub(QUOTED_DOLLAR + use, lambda _m: value, word)
        # why: a bare $NAME splits on blanks, or on what a line's IFS= names, and one word cannot hold the pieces
        word = word if splits or re.search(r"\s", value) else re.sub(r"\$" + use, lambda _m: value, word)
    return word


def spelled_commands(text: str) -> list[SimpleCommand]:
    # why: text another shell reads again (bash -c, a heredoc to sh) keeps $NAME: that shell may not have NAME
    values = lead_values(text)
    found = simple_commands(text, marked=True)
    mid = line_values(text) if any(c.part >= 0 for c in found) else []
    splits = bool(shell_loops.mentioned("IFS", text))
    return [
        c
        if any(m.startswith("-") for m in c.scope)
        else replace(
            c,
            words=tuple(_spell(w, sp, splits) for w in c.words),
            redirects=tuple(_spell(w, sp, splits) for w in c.redirects),
            arguments=tuple(_spell(w, sp, splits) for w in c.arguments),
        )
        for c in found
        for sp in (
            {**values, **(mid[c.part] if c.part >= 0 else {}), **one}
            for one in shell_loops.choices(c.loops, text, UNSEEN_CODE, SHELL_SET)
        )
    ]
