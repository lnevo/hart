"""The wait-loop-self-match rule of main_guard.py (guards.json; R14: stop and wait on a PID, not a name pattern)."""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterator, Sequence

import shell_parse
from block_log import Rule
from shell_scan import UNMARK, ParseError, _Scanner

RULES = {
    "wait-loop-self-match": Rule(
        "A while or until loop that runs pgrep -f or pkill -f matches the loop's own shell, whose command line "
        "holds the pattern, so the loop never ends.",
        "wait on a PID (`while kill -0 $PID 2>/dev/null; do sleep 5; done`), wait on a file or log line, or start "
        "the job with run_in_background and act on its completion notice",
    )
}
WAITS = {"while", "until"}
LOOP_KEYWORDS = {"then", "else", "elif", "do", "{", "!", "if", "time", "while", "until", "done"}
CODE_RUNNERS = shell_parse.SHELLS | {"eval", "watch"}
FULL_FLAG = re.compile(r"-[a-zA-Z0-9]*f[a-zA-Z0-9]*|--full")
ROUGH = re.compile(r"(?<![\w-])(?:while|until)(?![\w-])", re.S)
ROUGH_FULL = re.compile(r"(?<![\w-])p(?:grep|kill)(?![\w-])[^;&|\n]*\s(?:-[a-zA-Z0-9]*f|--full)", re.S)


def matches_full(words: Sequence[str]) -> bool:
    if not words:
        return False
    text = " ".join(shlex.quote(w) for w in words)
    try:
        found = shell_parse.simple_commands(text)
    except ParseError:
        return bool(ROUGH_FULL.search(text))
    for cmd in found:
        if cmd.words and shell_parse.base(cmd.words[0]) in ("pgrep", "pkill"):
            if any(FULL_FLAG.fullmatch(a) for a in cmd.words[1:] if a != "--"):
                return True
    return False


def has_full(text: str) -> bool:
    try:
        return any(matches_full(c.words) for c in shell_parse.simple_commands(text))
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


def found(text: str, depth: int = 0) -> bool:
    # why: the Bash tool runs the line as `bash -c '<line>'`, so pgrep -f PATTERN matches the loop's own shell
    if depth > shell_parse.MAX_DEPTH:
        raise shell_parse.TooDeep("nested shells in a loop")
    text = text.translate(UNMARK)
    try:
        parts, subs = _Scanner(text).scan()
    except ParseError:
        return bool(ROUGH.search(text) and ROUGH_FULL.search(text))
    stack: list[str] = []
    for part in parts:
        words = [w.translate(UNMARK) for w in part.words]
        i = 0
        while i < len(words) and words[i] in LOOP_KEYWORDS:
            if words[i] in WAITS:
                stack.append("wait")
            elif words[i] == "done" and stack:
                stack.pop()
            i += 1
        rest = words[i:]
        if rest[:1] in (["for"], ["select"]):
            stack.append("for")
        held = [sub for p, sub in subs if p is part]
        if "wait" in stack and (matches_full(rest) or any(has_full(sub) for sub in held)):
            return True
        if any(found(t, depth + 1) for t in code_texts(rest, "\n".join(part.stdin))):
            return True
    return any(found(sub, depth + 1) for _, sub in subs)


def problem(command: str) -> tuple[str, str] | None:
    if found(command):
        return "wait-loop-self-match", ""
    return None
