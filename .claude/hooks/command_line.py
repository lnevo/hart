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
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*\\?(['\"]?)([\w.-]+)\1([^\n]*)\n(.*?)(?<=\n)[ \t]*\2[ \t]*(?=\n|\Z)", re.S)
HELD = re.compile("\ue000(\\d+)\ue001")
UNSHOWN = re.compile(r"[$`{}*?\[]")
KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!", "{"}
# why: each runs the rest of its words as a command; the set names its options that take the next word
WRAPPERS: Mapping[str, frozenset[str]] = {
    "env": frozenset({"-u", "-C"}),
    "sudo": frozenset({"-u", "-g"}),
    "time": frozenset(),
    "command": frozenset(),
    "exec": frozenset(),
    "nohup": frozenset(),
    "timeout": frozenset({"-s", "-k"}),
}
RUNS_FILE = re.compile(r"(?:ba|z|da|k)?sh|source|\.|(?:hart-)?python[\d.]*")
SSH_VALUE_OPTIONS = {f"-{c}" for c in "bcDEeFIiJLlmOopQRSWw"}
Folder = Optional[str]  # why: None is a folder the line does not show


def base(word: str) -> str:
    return re.split(r"[/\\]", word)[-1]


@dataclass(frozen=True)
class Command:
    """One command of a line: `words` starts with its program and holds no redirects; `where` is its folder."""

    words: tuple[str, ...] = ()
    assigned: Mapping[str, str] = field(default_factory=dict)
    writes: tuple[str, ...] = ()
    raw: str = ""
    stdin: str = ""
    piped: bool = False
    where: Folder = ""

    @property
    def program(self) -> str:
        return base(self.words[0]) if self.words else ""

    @property
    def args(self) -> list[str]:
        return list(self.words[1:])

    @property
    def ran(self) -> tuple[str, list[str]]:
        """The program and its arguments; for `bash x.sh a` or `python3 -m x a`, the script and its own."""
        name, args = self.program, self.args
        if not RUNS_FILE.fullmatch(name):
            return name, args
        python = "python" in name
        while args and args[0].startswith("-"):
            option = args.pop(0)
            if python and option[1:2] != "-" and option.endswith("m") and args:
                return args[0].rpartition(".")[2] + ".py", args[1:]
            # why: -c is code, - is stdin, and bash -n only reads the script
            if option == "-" or (option[1:2] != "-" and set(option) & set("c" if python else "cn")):
                return name, self.args
            if option in ("-W", "-X", "-o", "-O") and args:
                args.pop(0)
        return (base(args[0]), args[1:]) if args else (name, [])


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
    while i < len(text) and text[i] != closer:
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


def _tokens(text: str) -> Iterator[tuple[str, bool, int]]:
    """Each word and operator: its text, whether it is an operator, and where it starts."""
    i = 0
    while i < len(text):
        found = OPERATOR.match(text, i)
        if text[i] in " \t" or text.startswith("\\\n", i):
            i += 1 if text[i] != "\\" else 2
        elif text[i] == "#":
            end = text.find("\n", i)
            i = end if end >= 0 else len(text)
        elif found:
            yield found[0], True, i
            i = found.end()
        else:
            word, end = _word(text, i)
            yield word, False, i
            i = end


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
        elif head in WRAPPERS and words[1:2] not in (["-v"], ["-V"]):
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in WRAPPERS[head] else words[1:]
            words = words[1:] if head == "timeout" else words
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
    bodies: list[str] = []

    def hold(found: re.Match[str]) -> str:
        bodies.append(found[4])
        return f"<<\ue000{len(bodies) - 1}\ue001{found[3]}"

    text = HEREDOC.sub(hold, text)
    out: list[Command] = []
    outer: list[Folder] = []
    where: Folder = cwd
    words: list[str] = []
    writes: list[str] = []
    redirect, piped, start = "", False, 0
    for token, operator, at in [*_tokens(text), ("\n", True, len(text))]:
        if not operator:
            if not redirect:
                words.append(token)
            elif ">" in redirect and not re.fullmatch(r"\d+|-", token):
                writes.append(token)
            redirect = ""
            continue
        if "<" in token or ">" in token:
            redirect = token
            continue
        if words or writes:
            raw = text[start:at]
            stdin = "\n".join(bodies[int(n)] for n in HELD.findall(raw))
            plain, assigned = _program_first(words)
            cmd = Command(tuple(plain), assigned, tuple(writes), raw, stdin, piped, where)
            out.append(cmd)
            where = _moved(cmd) if cmd.program in ("cd", "pushd", "popd") else where
        if token == "(":
            outer.append(where)
        elif token == ")" and outer:
            where = outer.pop()
        words, writes, redirect, piped, start = [], [], "", token in ("|", "|&"), at + len(token)
    return out


def ssh_parts(args: Sequence[str]) -> tuple[str, list[str]]:
    """An ssh command's target and the words of its remote command."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in SSH_VALUE_OPTIONS else 1
    return "".join(args[i : i + 1]), list(args[i + 1 :])


def with_remote(found: Sequence[Command]) -> Iterator[Command]:
    """The commands, and after each ssh the commands it is given to run on the host."""
    for cmd in found:
        yield cmd
        if cmd.program == "ssh":
            yield from commands(" ".join(ssh_parts(cmd.args)[1]))
