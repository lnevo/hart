"""The commands of a shell line, for the guards in this folder: a plain split, for honest mistakes only.

The line is split on `;`, `&&`, `||`, `|`, `&`, parentheses and newlines outside quotes. Text inside quotes, `$(...)`,
a heredoc, `bash -c` or `python3 -c` is not read as commands.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Optional

ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*", re.S)
OPERATOR = re.compile(r"(?:\d*|&)(?:<<<|<<-?|>>|>\||>&|<&|<>|>(?!\()|<(?!\())|\|\||&&|\|&|[;&|()\n]")
HEREDOC = re.compile(r"\d*<<(-?)(?!<)[ \t]*")
UNSHOWN = re.compile(r"[$`{}*?\[]")
KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!", "{"}
# why: each runs the rest of its words as a command; its options that take a value, by letter and by long name
WRAPPERS: Mapping[str, tuple[str, tuple[str, ...]]] = {
    "env": ("uCP", ("--unset", "--chdir")),
    "sudo": ("ugCDhpRrTtU", ("--user", "--group", "--host", "--prompt", "--chdir", "--chroot", "--other-user")),
    "time": ("of", ("--output", "--format")),
    "command": ("", ()),
    "exec": ("a", ()),
    "nohup": ("", ()),
    "nice": ("n", ("--adjustment",)),
    "caffeinate": ("tw", ()),
    "uv run": ("pw", ("--python", "--with", "--project", "--directory", "--extra", "--group", "--env-file")),
    "timeout": ("sk", ("--signal", "--kill-after")),
}
RUNS_FILE = re.compile(r"(?:ba|z|da|k)?sh|source|\.|(?:hart-)?python[\d.]*")
SSH_VALUES = "BbcDEeFIiJLlmOopQRSWw"
Folder = Optional[str]  # why: None is a folder the line does not show


def base(word: str) -> str:
    return re.split(r"[/\\]", word)[-1]


def options(
    args: Sequence[str], values: str = "", longs: Sequence[str] = (), last: str = ""
) -> tuple[dict[str, str], list[str]]:
    """The options that `args` starts with, by letter or long name with their value, and the arguments after them.
    `values` and `longs` take a value; one in `last` ends the options, as python's -c and -m do."""
    given: dict[str, str] = {}
    rest = list(args)
    while rest and rest[0].startswith("-") and not set(given) & set(last):
        word = rest.pop(0)
        if word == "--":
            break
        if word.startswith("--"):
            name, attached, value = word.partition("=")
            given[name] = rest.pop(0) if name in longs and not attached and rest else value
            continue
        letters = word[1:] or "-"
        while letters:
            letter, letters = letters[0], letters[1:]
            given[letter] = ""
            if letter in values:
                given[letter] = letters or (rest.pop(0) if rest else "")
                letters = ""
    return given, rest


@dataclass(frozen=True)
class Command:
    """One command of a line: `words` starts with its program and holds no redirects; `text` is all
    it was written with, quotes joined, but no heredoc; `where` is its folder."""

    words: tuple[str, ...] = ()
    assigned: Mapping[str, str] = field(default_factory=dict)
    writes: tuple[str, ...] = ()
    text: str = ""
    stdin: str = ""
    piped: bool = False
    where: Folder = ""

    @property
    def program(self) -> str:
        name = base(self.words[0]) if self.words else ""
        return "make" if name == "gmake" else name

    @property
    def args(self) -> list[str]:
        # why: make reads ./land as the goal land
        return [a.removeprefix("./") if self.program == "make" else a for a in self.words[1:]]

    @property
    def ran(self) -> tuple[str, list[str]]:
        """The program and its arguments; for `bash x.sh a` or `python3 -m x a`, the script and its own."""
        name, args = self.program, self.args
        if not RUNS_FILE.fullmatch(name):
            return name, args
        python = "python" in name
        given, rest = options(args, "WXcm" if python else "oO", last="cm-" if python else "c-")
        if python and given.get("m"):
            return given["m"].rpartition(".")[2] + ".py", rest
        # why: -c is code, - is stdin, and bash -n only reads the script
        if set(given) & set("c-" if python else "cn-"):
            return name, args
        return (base(rest[0]), rest[1:]) if rest else (name, [])


def _heredoc(text: str, i: int) -> Optional[tuple[str, str, int]]:
    """The heredoc that starts at `i`: its dash, its delimiter and the index after them."""
    if not (found := HEREDOC.match(text, i)):
        return None
    delimiter, end = _word(text, found.end())
    return (found[1], delimiter, end) if end > found.end() else None


def _bodies(text: str, i: int, opened: Sequence[tuple[str, str]]) -> tuple[list[str], int]:
    """The text of each heredoc opened on the line before `i`, and the index after them. One with no end is none."""
    out: list[str] = []
    for dash, delimiter in opened:
        end = "^" + ("\t*" if dash else "") + re.escape(delimiter) + r"(?:\n|\Z)"
        found = re.compile(end, re.M).search(text, i)
        out.append(text[i : found.start()] if found else "")
        i = found.end() if found else i
    return out, i


def _after(text: str, i: int) -> int:
    """The index after the escape, quoted string, substitution or plain character that starts at `i`."""
    if text[i] == "\\":
        return i + 2
    if text[i] == "'":
        return text.find("'", i + 1) + 1 or len(text)
    closer = {'"': '"', "`": "`", "(": ")"}.get(text[i], "")
    if text.startswith(("$(", "<(", ">("), i):
        i, closer = i + 1, ")"
    if not closer:
        return i + 1
    i += 1
    opened: list[tuple[str, str]] = []
    while i < len(text) and text[i] != closer:
        if closer == ")" and text.startswith("<<<", i):
            i += 3
            continue
        if closer == ")" and (heredoc := _heredoc(text, i)):
            opened.append(heredoc[:2])
            i = heredoc[2]
            continue
        if text[i] == "\n" and opened:
            i, opened = _bodies(text, i + 1, opened)[1], []
            continue
        nested = closer == ")" or text[i] in "\\`" or text.startswith("$(", i)
        i = _after(text, i) if nested else i + 1
    return i + 1


def _word(text: str, i: int) -> tuple[str, int]:
    out = ""
    while i < len(text) and (text[i] not in " \t\n;&|()<>" or text.startswith(("<(", ">("), i)):
        end = min(_after(text, i), len(text))
        piece = text[i:end]
        if piece[0] == "\\":
            piece = piece[1:].replace("\n", "")
        elif piece[0] == "'":
            piece = piece[1:-1]
        elif piece[0] == '"':
            piece = re.sub(r'\\([\\"$`\n])', r"\1", piece[1:-1])
        out, i = out + piece, end
    return out, i


def _tokens(text: str) -> list[tuple[str, bool]]:
    """Each word and operator, and whether it is an operator. The word after a `<<` is the heredoc's text."""
    out: list[tuple[str, bool]] = []
    opened: dict[int, tuple[str, str]] = {}
    i = 0
    while i < len(text):
        found = OPERATOR.match(text, i)
        if text[i] in " \t" or text.startswith("\\\n", i):
            i += 1 if text[i] != "\\" else 2
        elif text[i] == "#":
            end = text.find("\n", i)
            i = end if end >= 0 else len(text)
        elif heredoc := _heredoc(text, i):
            out += [("<<", True), ("", False)]
            opened[len(out) - 1] = heredoc[:2]
            i = heredoc[2]
        elif found:
            out.append((found[0], True))
            i = found.end()
            if found[0] == "\n" and opened:
                bodies, i = _bodies(text, i, list(opened.values()))
                for at, body in zip(opened, bodies):
                    out[at] = (body, False)
                opened = {}
        else:
            word, i = _word(text, i)
            out.append((word, False))
    return out


def _program_first(words: list[str]) -> tuple[list[str], dict[str, str]]:
    assigned: dict[str, str] = {}
    while words:
        head = base(words[0])
        if ASSIGNMENT.fullmatch(words[0]):
            name, _, value = words[0].partition("=")
            assigned[name] = value
            words = words[1:]
        elif words[0] in KEYWORDS:
            words = words[1:]
        elif head in WRAPPERS or (head == "uv" and words[1:2] == ["run"]):
            wrapper = "uv run" if head == "uv" else head
            given, rest = options(words[len(wrapper.split()) :], *WRAPPERS[wrapper])
            if head == "command" and set(given) & {"v", "V"}:  # why: it looks the program up and does not run it
                break
            words = rest[1:] if head == "timeout" else rest
        else:
            break
    return words, assigned


def _moved(cmd: Command) -> Folder:
    args = [a for a in cmd.args if a == "-" or not a.startswith("-")]
    folder = os.path.expanduser(args[0] if args else "~")
    if cmd.program == "popd" or folder == "-" or UNSHOWN.search(folder):
        return None
    return None if cmd.where is None and not os.path.isabs(folder) else os.path.join(cmd.where or "", folder)


def commands(text: str, cwd: str = "") -> list[Command]:
    """The commands of a line that starts in `cwd`; a `cd` moves the ones after it in its own parentheses."""
    out: list[Command] = []
    outer: list[Folder] = []
    where: Folder = cwd
    words: list[str] = []
    writes: list[str] = []
    seen: list[str] = []
    redirect, stdin, piped = "", "", False
    for token, operator in [*_tokens(text), ("\n", True)]:
        if not operator:
            if redirect == "<<":
                stdin += token
            else:
                seen.append(token)
            if not redirect:
                words.append(token)
            elif ">" in redirect and not re.fullmatch(r"\d+|-", token):
                writes.append(token)
            redirect = ""
            continue
        if "<" in token or ">" in token:
            redirect = token
            continue
        if token == "\n" and not seen:  # why: a pipe goes on after a newline
            continue
        if words or writes:
            plain, assigned = _program_first(words)
            cmd = Command(tuple(plain), assigned, tuple(writes), " ".join(seen), stdin, piped, where)
            out.append(cmd)
            where = _moved(cmd) if cmd.program in ("cd", "pushd", "popd") else where
        if token == "(":
            outer.append(where)
        elif token == ")" and outer:
            where = outer.pop()
        words, writes, seen, redirect, stdin, piped = [], [], [], "", "", token in ("|", "|&")
    return out


def ssh_parts(args: Sequence[str]) -> tuple[str, list[str]]:
    """An ssh command's target and the words of its remote command; ssh reads options on both sides of the target."""
    target = options(args, SSH_VALUES)[1]
    return "".join(target[:1]), options(target[1:], SSH_VALUES)[1]


def with_remote(found: Sequence[Command]) -> Iterator[Command]:
    """The commands, and after each ssh the commands it is given to run on the host."""
    for cmd in found:
        yield cmd
        if cmd.program == "ssh":
            yield from commands(" ".join(ssh_parts(cmd.args)[1]))
