"""The wait-loop-self-match rule of main_guard.py (guards.json; R14: stop and wait on a PID, not a name pattern)."""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import shell_parse
from block_log import Rule
from shell_scan import UNMARK, ParseError, _Scanner

RULES = {
    "wait-loop-self-match": Rule(
        "A while or until loop that waits on pgrep -f or pkill -f matches every shell whose command line holds the "
        "pattern: on Linux its own shell, on any host another session's same wait, so it may never end.",
        "save the PID at launch (`job & PID=$!`) and wait on it (`while kill -0 $PID 2>/dev/null; do sleep 5; "
        "done`), never on a PID from pgrep -f; or wait on a file or log line, or start the job with "
        "run_in_background and act on its completion notice",
    )
}
WAITS = {"while", "until"}
LOOP_KEYWORDS = {"then", "else", "elif", "do", "{", "!", "if", "time", "while", "until", "done"}
CODE_RUNNERS = shell_parse.SHELLS | {"eval", "watch"}
FULL_FLAG = re.compile(r"-[a-zA-Z0-9]*f[a-zA-Z0-9]*|--full")
VALUE_OPTS = frozenset(
    {"-d", "-F", "-g", "-G", "-P", "-s", "-t", "-u", "-U", "-J", "-j", "--signal", "--parent", "--pgroup"}
    | {"--group", "--session", "--terminal", "--euid", "--uid", "--pidfile", "--delimiter"}
)
ROUGH = re.compile(r"(?<![\w-])(?:while|until)(?![\w-])", re.S)
ROUGH_FULL = re.compile(r"(?<![\w-])p(?:grep|kill)(?![\w-])[^;&|\n]*\s(?:-[a-zA-Z0-9]*f|--full)", re.S)


# why: a wait loop (while, until) runs its condition until `do`; a for loop holds no wait but nests like one
@dataclass
class Frame:
    wait: bool
    in_condition: bool = True
    forever: bool = False


def forever(head: str, condition: Sequence[str]) -> bool:
    # why: a body runs to the end of a loop that cannot end on its condition (while true, while sleep 5, until false)
    succeeds = condition in (["true"], [":"]) or condition[:1] == ["sleep"]
    return succeeds if head == "while" else condition == ["false"]


def matches_itself(args: Sequence[str], line: str) -> bool:
    # why: a pattern that cannot match the line holding it (the `[r]eady.py` form) finds no shell that runs the line
    patterns = [a for k, a in enumerate(args) if not a.startswith("-") and (k == 0 or args[k - 1] not in VALUE_OPTS)]
    ignore = re.I if any(re.fullmatch(r"-[a-zA-Z0-9]*i[a-zA-Z0-9]*", a) for a in args) else 0
    if not patterns:
        return True
    for pattern in patterns:
        try:
            if re.search(r"[$`]", pattern) or re.search(pattern, line, ignore):
                return True
        except re.error:
            return True
    return False


def matches_full(words: Sequence[str], line: str) -> bool:
    if not words:
        return False
    text = " ".join(shlex.quote(w) for w in words)
    try:
        found = shell_parse.simple_commands(text)
    except ParseError:
        return bool(ROUGH_FULL.search(text))
    for cmd in found:
        if cmd.words and shell_parse.base(cmd.words[0]) in ("pgrep", "pkill"):
            args = [a for a in shell_parse.operands(list(cmd.words[1:]))[0] if a != "--"]
            if any(FULL_FLAG.fullmatch(a) for a in args) and matches_itself(args, line):
                return True
    return False


def has_full(text: str, line: str) -> bool:
    try:
        return any(matches_full(c.words, line) for c in shell_parse.simple_commands(text))
    except ParseError:
        return bool(ROUGH_FULL.search(text))


def code_texts(words: Sequence[str], stdin: str) -> Iterator[str]:
    # why: a shell's -c text, heredoc or eval text holds loop code the outer split reads as one word
    for k, word in enumerate(words):
        if shell_parse.base(word) in CODE_RUNNERS:
            yield from (w for w in words[k + 1 :] if not w.startswith("-"))
            if stdin and shell_parse.base(word) in shell_parse.SHELLS:
                yield stdin
            return


def command_words(words: Sequence[str], stack: list[Frame]) -> Sequence[str]:
    # why: the keywords that lead a part open and close loops on `stack`; the words after them are the command
    i = 0
    while i < len(words) and words[i] in LOOP_KEYWORDS:
        if words[i] in WAITS:
            stack.append(Frame(wait=True, forever=forever(words[i], words[i + 1 :])))
        elif words[i] == "do" and stack:
            stack[-1].in_condition = False
        elif words[i] == "done" and stack:
            stack.pop()
        i += 1
    if words[i : i + 1] in (["for"], ["select"]):
        stack.append(Frame(wait=False, in_condition=False))
    return words[i:]


def found(text: str, line: str, depth: int = 0, waiting: bool = False) -> bool:
    if depth > shell_parse.MAX_DEPTH:
        raise shell_parse.TooDeep("nested shells in a loop")
    text = text.translate(UNMARK)
    try:
        parts, subs = _Scanner(text).scan()
    except ParseError:
        return bool((waiting or ROUGH.search(text)) and ROUGH_FULL.search(text))
    stack: list[Frame] = []
    for part in parts:
        rest = command_words([w.translate(UNMARK) for w in part.words], stack)
        held = [sub for p, sub in subs if p is part]
        here = waiting or any(f.wait and (f.in_condition or f.forever) for f in stack)
        if here and (matches_full(rest, line) or any(has_full(sub, line) for sub in held)):
            return True
        if any(found(t, line, depth + 1, here) for t in code_texts(rest, "\n".join(part.stdin))):
            return True
    return any(found(sub, line, depth + 1) for _, sub in subs)


def problem(command: str) -> tuple[str, str] | None:
    if found(command, command.translate(UNMARK)):
        return "wait-loop-self-match", ""
    return None
