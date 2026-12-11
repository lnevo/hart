"""Split a shell command line into the simple commands it would run, for the guards in this folder.

main_guard.py and subagent_guard.py both read commands through this module, so they see the same commands.
`simple_commands` finds every command a line runs: the parts between `;`, `&&`, `||`, `|`, `&`, newlines and
subshell parentheses; the text of `$(...)`, backticks and `<(...)`, nested too; heredoc bodies; a shell's `-c`
text; `find -exec`; and the command behind a wrapper (env, nohup, time, timeout, sudo, nice, exec, command,
xargs, watch, eval, trap, zsh's noglob and others in WRAPPERS and LINE_WRAPPERS) or a keyword (if, then, do,
while, until, `!`, `{`). Each command comes back with its program first and the VAR=value words in front of it apart.

It runs nothing and expands only a literal NAME=value that starts the line and, in a loop's body, a `for NAME in`
list of plain words (spelled_commands, shell_loops.py). `#` starts no comment: text after it reads as commands.
A `case` pattern's `)` splits the line as a subshell's does, so the pattern word reads as a command of its own. A line it cannot split (an unbalanced quote, `$(` or backtick) raises
ParseError; `rough_commands` is the fallback split, which ignores quotes. A guardrail, not a security boundary.

With `marked=True` the words keep where a `$` or backtick came from: LITERAL_DOLLAR and LITERAL_TICK stand for one
that is quoted or escaped (it expands nothing), QUOTED_DOLLAR for a `$` or `$(` inside double quotes (it
expands, but its value is not split into words), and ANSI_C for the `$` of a `$'...'` word; a bare `$` is an
expansion whose value the shell splits. Without it the words hold plain `$` and backticks.
"""

import itertools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import NamedTuple

import shell_loops

MAX_DEPTH = 8  # nested substitutions, shells and wrappers
_IDS = itertools.count(1)
ROUGH_SPLIT = re.compile(r"&&|\|\||[;|\n]")
SEPARATORS = ";&|()\n"
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.S)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
CLOSERS = {"fi", "done", "esac", "}", "]]"}
LOOP_HEADS = {"for", "select", "case", "function"}  # their own part runs nothing; the body is its own part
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
STDIN_PATHS = {"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}  # a shell given one reads its stdin
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
FLOCK_VALUE = frozenset({"-w", "--timeout", "-E", "--conflict-exit-code"})
# A redirection word: its operator, then its target joined (2>/dev/null, 2>&1, <f) or in the next word (> f).
REDIRECT = re.compile(r"\d*(&>>?|>&|<&|>>|>\||<>|<<<|>|<)(.*)", re.S)
# Marks for `marked=True` (private-use characters). Text that a shell reads again (`sh -c`, eval) loses them first.
LITERAL_DOLLAR, LITERAL_TICK, QUOTED_DOLLAR, ANSI_C = "\ue000", "\ue001", "\ue002", "\ue003"
UNMARK = str.maketrans({LITERAL_DOLLAR: "$", LITERAL_TICK: "`", QUOTED_DOLLAR: "$", ANSI_C: "$"})
LITERAL = str.maketrans({"$": LITERAL_DOLLAR, "`": LITERAL_TICK})
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class ParseError(ValueError):
    """The line cannot be split: an unbalanced quote, `$(` or backtick."""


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


def base(word: str) -> str:
    """The program name of a word that may be a path. A leading `=` goes: zsh runs `=git` as the path of git."""
    return re.split(r"[/\\]", word.removeprefix("="))[-1]


@dataclass
class _Part:
    words: list[str] = field(default_factory=list)
    stdin: list[str] = field(default_factory=list)
    before: str = ""  # the separators between the last part with words and this one


@dataclass(frozen=True)
class _Heredoc:
    delimiter: str
    strip_tabs: bool
    expands: bool  # an unquoted delimiter: `$(...)` in the body runs
    part: _Part


def _skip_single(text: str, i: int) -> int:
    end = text.find("'", i + 1)
    if end < 0:
        raise ParseError("an unbalanced single quote")
    return end + 1


def _skip_backtick(text: str, i: int) -> int:
    j = i + 1
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text[j] == "`":
            return j + 1
        else:
            j += 1
    raise ParseError("an unbalanced backtick")


def _skip_double(text: str, i: int) -> int:
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c == '"':
            return j + 1
        elif text.startswith("$(", j):
            j = _match_paren(text, j + 1) + 1
        elif c == "`":
            j = _skip_backtick(text, j)
        else:
            j += 1
    raise ParseError("an unbalanced double quote")


def _heredoc_op(text: str, i: int) -> tuple[str, bool, bool, int]:
    """At `<<` (not `<<<`): (delimiter, strip tabs, body expands, index after the delimiter)."""
    j = i + 2
    strip = j < len(text) and text[j] == "-"
    j += strip
    while j < len(text) and text[j] in " \t":
        j += 1
    start = j
    while j < len(text) and not text[j].isspace() and text[j] not in ";&|()<>":
        j = _skip_single(text, j) if text[j] == "'" else _skip_double(text, j) if text[j] == '"' else j + 1
    raw = text[start:j]
    delimiter = re.sub(r"['\"\\]", "", raw)
    if not delimiter:
        raise ParseError("a heredoc with no delimiter")
    return delimiter, strip, raw == delimiter, j


def _heredoc_body(text: str, i: int, delimiter: str, strip_tabs: bool) -> tuple[str, int]:
    """The body that starts at index `i` (after a newline) and the index after its closing line. A body with
    no closing line runs to the end, as bash reads it."""
    lines: list[str] = []
    j = i
    while j < len(text):
        end = text.find("\n", j)
        end = len(text) if end < 0 else end
        line = text[j:end]
        j = end + 1
        if (line.lstrip("\t") if strip_tabs else line) == delimiter:
            return "\n".join(lines), j
        lines.append(line)
    return "\n".join(lines), len(text)


def _skip_quoted(text: str, j: int) -> int:
    c = text[j]
    if c == "'":
        return _skip_single(text, j)
    if c == '"':
        return _skip_double(text, j)
    return _skip_backtick(text, j)


def _skip_bodies(text: str, j: int, pending: list[tuple[str, bool]]) -> int:
    for delimiter, strip in pending:
        _body, j = _heredoc_body(text, j, delimiter, strip)
    return j


def _match_paren(text: str, i: int) -> int:
    """The index of the `)` that closes the `(` at index `i`, past quotes, substitutions and heredocs."""
    level, j, pending = 1, i + 1, []
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c in "'\"`":
            j = _skip_quoted(text, j)
        elif text.startswith("<<<", j):
            j += 3  # a herestring: its last `<` starts no heredoc
        elif text.startswith("<<", j):
            delimiter, strip, _expands, j = _heredoc_op(text, j)
            pending.append((delimiter, strip))
        elif c == "\n" and pending:
            j = _skip_bodies(text, j + 1, pending)
            pending = []
        else:
            level += (c == "(") - (c == ")")
            if level == 0:
                return j
            j += 1
    raise ParseError("an unbalanced $(")


def _substitutions(text: str) -> list[str]:
    """The `$(...)` and backtick texts in a heredoc body that expands, as a double-quoted string holds them."""
    found, j = [], 0
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text.startswith("$(", j):
            end = _match_paren(text, j + 1)
            found.append(text[j + 2 : end])
            j = end + 1
        elif text[j] == "`":
            end = _skip_backtick(text, j)
            found.append(_unescape_backtick(text[j + 1 : end - 1]))
            j = end
        else:
            j += 1
    return found


def _unescape_backtick(inner: str) -> str:
    return re.sub(r"\\([`\\$])", r"\1", inner)


class _Scanner:
    """One pass over a line: its parts (words and heredoc bodies) and the texts of its substitutions."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.parts: list[_Part] = [_Part()]
        self.subs: list[tuple[_Part, str]] = []
        self.word: list[str] | None = None
        self.pending: list[_Heredoc] = []
        self.seps = ""

    def end_word(self) -> None:
        if self.word is not None:
            part = self.parts[-1]
            if not part.words:
                part.before, self.seps = self.seps, ""
            part.words.append("".join(self.word))
            self.word = None

    def separator(self, c: str) -> None:
        self.end_word()
        self.seps += c
        self.parts.append(_Part())

    def add(self, chars: str) -> None:
        if self.word is None:
            self.word = []
        self.word.append(chars)

    def substitution(self, i: int, opener: int, dollar: str = "$") -> int:
        """Record the substitution whose `(` is at `opener`; the word keeps it, `$` as `dollar`. Returns its end."""
        end = _match_paren(self.text, opener)
        self.subs.append((self.parts[-1], self.text[opener + 1 : end]))
        self.add(dollar + self.text[i + 1 : end + 1] if self.text[i] == "$" else self.text[i : end + 1])
        return end + 1

    def double_quoted(self, i: int) -> int:
        j, chars = i + 1, []
        while True:
            if j >= len(self.text):
                raise ParseError("an unbalanced double quote")
            c = self.text[j]
            if c == "\\" and j + 1 < len(self.text) and self.text[j + 1] in '$`"\\\n':
                chars.append(self.text[j + 1].translate(LITERAL) if self.text[j + 1] != "\n" else "")
                j += 2
            elif c == '"':
                self.add("".join(chars))
                return j + 1
            elif self.text.startswith("$(", j):
                self.add("".join(chars))
                chars = []
                # why: inside double quotes the output stays one word, as a quoted $NAME's value does
                j = self.substitution(j, j + 1, QUOTED_DOLLAR)
            elif c == "`":
                end = _skip_backtick(self.text, j)
                self.subs.append((self.parts[-1], _unescape_backtick(self.text[j + 1 : end - 1])))
                chars.append(self.text[j:end])
                j = end
            else:
                chars.append(QUOTED_DOLLAR if c == "$" else c)
                j += 1

    def newline(self, i: int) -> int:
        self.separator("\n")
        j = i + 1
        for doc in self.pending:
            body, j = _heredoc_body(self.text, j, doc.delimiter, doc.strip_tabs)
            doc.part.stdin.append(body)
            if doc.expands:
                self.subs.extend((doc.part, found) for found in _substitutions(body))
        self.pending = []
        return j

    def quoted(self, i: int) -> int:
        text, c = self.text, self.text[i]
        if c == "\\":
            if text[i + 1 : i + 2] != "\n":
                self.add(text[i + 1 : i + 2].translate(LITERAL))
            return i + 2
        if c == "'":
            end = _skip_single(text, i)
            self.add(text[i + 1 : end - 1].translate(LITERAL))
            return end
        if c == '"':
            return self.double_quoted(i)
        self.add(ANSI_C)  # $'...': the quoted text follows, with its backslash escapes undecoded
        return i + 1

    def inserted(self, i: int) -> int:
        text = self.text
        if text[i] == "`":
            end = _skip_backtick(text, i)
            self.subs.append((self.parts[-1], _unescape_backtick(text[i + 1 : end - 1])))
            self.add(text[i:end])
            return end
        if text.startswith(("$(", "<(", ">("), i):
            return self.substitution(i, i + 1)
        if text.startswith("<<<", i):
            self.add("<<<")  # a herestring: its last `<` starts no heredoc
            return i + 3
        self.end_word()
        delimiter, strip, expands, i = _heredoc_op(text, i)
        self.pending.append(_Heredoc(delimiter, strip, expands, self.parts[-1]))
        return i

    def scan(self) -> tuple[list[_Part], list[tuple[_Part, str]]]:
        text, i = self.text, 0
        while i < len(text):
            c = text[i]
            if c in "\\'\"" or text.startswith("$'", i):
                i = self.quoted(i)
            elif c == "`" or text.startswith(("$(", "<(", ">(", "<<"), i):
                i = self.inserted(i)
            elif c == "\n":
                i = self.newline(i)
            elif c == "&" and ((self.word and self.word[-1].endswith((">", "<"))) or text[i + 1 : i + 2] == ">"):
                self.add(c)  # 2>&1, >&2 and &> redirect; they do not end a command
                i += 1
            elif c in SEPARATORS:
                self.separator(c)
                i += 1
            elif c in " \t\r":
                self.end_word()
                i += 1
            else:
                self.add(c)
                i += 1
        self.end_word()
        return [p for p in self.parts if p.words or p.stdin], self.subs


def _option_words(words: list[str]) -> list[str]:
    """The option words at the start of `words`, up to the first other word or `--`."""
    found = []
    for word in words:
        if not word.startswith("-") or word in ("-", "--"):
            break
        found.append(word)
    return found


def _options(words: list[str], takes_value: frozenset[str]) -> list[str]:
    """`words` after a wrapper's options: a value option also drops its value; `--` ends the options."""
    while words and words[0].startswith("-") and words[0] != "-":
        opt = words.pop(0)
        if opt == "--":
            break
        if opt in takes_value and words:
            words.pop(0)
    return words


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
    inline = _env_text(words[1:]) if head == "env" else _su_text(words[1:]) if head == "su" else None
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
        return _unwrap(rest, assigned, from_input or head == "xargs", stdin, reading.deeper())
    if head == "flock":
        return _flock(words[1:], assigned, from_input, stdin, reading)
    if head in LINE_WRAPPERS:
        rest = _options(words[1:], LINE_WRAPPERS[head])
        rest = rest[: next((i for i, w in enumerate(rest) if w in (":::", "::::")), len(rest))]
        return _again(" ".join(rest), reading, from_input or head == "parallel", assigned) if rest else []
    if head in RUNNERS and len(words) > 1:
        rest = _options(words[1:], RUNNERS[head])
        if rest[:1] == ["run"]:
            return _unwrap(_options(rest[1:], RUNNERS[head]), assigned, from_input, stdin, reading.deeper())
    return None


def _shell(
    words: list[str], assigned: dict[str, str], from_input: bool, stdin: str, reading: _Reading
) -> list[SimpleCommand]:
    rest = words[1:]
    reads_stdin = exits = False
    while rest and rest[0].startswith(("-", "+")) and rest[0] not in ("-", "--"):
        opt = rest.pop(0)
        if opt in ("-o", "+o", "-O", "+O") and rest:
            rest.pop(0)
        elif opt.startswith("-") and not opt.startswith("--") and "c" in opt[1:]:
            inline = next((w for w in rest if not w.startswith("-")), "")
            if not inline:  # xargs bash -c: the text comes from its input
                return [SimpleCommand((words[0],), assigned, "", from_input, input_unseen=True)]
            return _again(inline, reading, from_input, assigned)
        reads_stdin = reads_stdin or (opt.startswith("-") and not opt.startswith("--") and "s" in opt[1:])
        exits = exits or opt in ("--version", "--help")
    rest = rest[1:] if rest[:1] == ["--"] else rest
    script, here, redirected = operands(rest)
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
    while args and args[0].startswith("-") and args[0] != "--":
        opt = args.pop(0)
        if opt in ("-c", "--command") and args:
            return _again(args[0], reading, from_input, assigned)
        if opt in FLOCK_VALUE and args:
            args.pop(0)
    args = args[1:] if args[:1] == ["--"] else args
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
    for part, loops in zip(parts, in_loops):
        for c in part.before:
            if c == "(":
                groups.append(f"({next(_IDS)}")
            elif c == ")" and groups:
                groups.pop()
        scope = tuple(groups)
        held = inner([sub for p, sub in subs if p is part], scope)
        cmds = _unwrap(part.words, dict(assigned or {}), from_input, "\n".join(part.stdin), reading)
        piped = reading.rough or "|" in part.before.replace("||", "")
        cmds = [replace(c, input_unseen=c.input_unseen or piped, scope=(*scope, *c.scope)) for c in cmds]
        found += [replace(c, loops={**loops, **c.loops}) for c in [*held, *cmds]]
    return found


def _unmarked(cmd: SimpleCommand) -> SimpleCommand:
    return replace(
        cmd,
        words=tuple(w.translate(UNMARK) for w in cmd.words),
        assigned={k: v.translate(UNMARK) for k, v in cmd.assigned.items()},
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


def _lead(single: str) -> re.Pattern[str]:
    return re.compile(
        rf"[ \t]*(?:cd +{LITERAL_WORD}+|(?P<name>[A-Za-z_]\w*)=(?:(?P<bare>{LITERAL_WORD}*)|'(?P<single>{single})'"
        rf"|\"(?P<double>[\w./@+,%:=~ -]*)\"))[ \t]*(?:;|&&|\n)"
    )


LEAD = _lead(r"[\w./@+,%:=~ -]*")
# why: a single-quoted value is literal whatever it holds; only the gh api filters and queries take it (subagent_git)
LEAD_QUOTED = _lead(r"[^']*")


def lead_values(text: str, quoted: bool = False) -> dict[str, str]:
    # why: a later set, unset, read, export, printf -vNAME or loop changes NAME; source and eval run unseen text
    if UNSEEN_CODE.search(text):
        return {}
    values: dict[str, str] = {}
    at = 0
    while found := (LEAD_QUOTED if quoted else LEAD).match(text, at):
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
        and not re.search(rf"(?:^|[^\w-]|-[A-Za-z]+){name}(?!\w)", re.sub(r"\$" + _use(name), "", rest))
    }


def _use(name: str) -> str:
    # why: zsh reads $NAME[2,-1] as a slice and $NAME:h as a modifier, so a use followed by [ or : is not the value
    return rf"(?:{name}(?![\w\[:])|\{{{name}\}}(?!\[))"


def _spell(word: str, values: Mapping[str, str]) -> str:
    for name, value in values.items():
        use = _use(name)
        word = re.sub(QUOTED_DOLLAR + use, lambda _m: value, word)
        # why: a bare $NAME may split on blanks, which one word cannot hold, so a value with a blank stays as it is
        word = word if re.search(r"\s", value) else re.sub(r"\$" + use, lambda _m: value, word)
    return word


def spelled_commands(text: str) -> list[SimpleCommand]:
    # why: text another shell reads again (bash -c, a heredoc to sh) keeps $NAME: that shell may not have NAME
    values = lead_values(text)
    found = simple_commands(text, marked=True)
    return [
        c if any(m.startswith("-") for m in c.scope) else replace(c, words=tuple(_spell(w, sp) for w in c.words))
        for c in found
        for sp in ({**values, **one} for one in shell_loops.choices(c.loops, text, UNSEEN_CODE, SHELL_SET))
    ]
