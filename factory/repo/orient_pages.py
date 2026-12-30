"""A project page's Status line, read outside code fences and HTML comments (parse_page). It imports nothing of the repo."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

STATUS = re.compile(r"^Status:\s*(\S.*)$")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")


class Page(NamedTuple):
    status: str | None  # first word of the Status line, lower case; None when the page has none
    status_line: int | None  # 1-based


# ---------------------------------------------------------------- Markdown


def readable_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, text) for every line outside code fences, with HTML comments cut out (a line wholly
    inside a comment yields ""). Fenced lines are not yielded, so callers judge adjacency by line number."""
    fence: str | None = None
    in_comment = False
    for no, line in enumerate(text.splitlines(), 1):
        if fence:
            m = FENCE.match(line)
            if (
                m
                and m.group(1)[0] == fence[0]
                and len(m.group(1)) >= len(fence)
                and not line.strip()[len(m.group(1)) :].strip()
            ):
                fence = None
            continue
        if not in_comment:
            m = FENCE.match(line)
            if m:
                fence = m.group(1)
                continue
        out, rest = "", line
        while rest:
            if in_comment:
                end = rest.find("-->")
                rest, in_comment = ("", True) if end < 0 else (rest[end + 3 :], False)
            else:
                start = comment_start(rest)
                if start < 0:
                    out, rest = out + rest, ""
                else:
                    out, rest, in_comment = out + rest[:start], rest[start + 4 :], True
        yield no, out


CODE_SPAN = re.compile(r"(`+)(?:.*?[^`])?\1(?!`)")


def comment_start(text: str) -> int:
    """Where an HTML comment opens in text, or -1; a `<!--` inside a backtick code span does not count."""
    pos = 0
    while True:
        start = text.find("<!--", pos)
        tick = text.find("`", pos)
        if start < 0 or tick < 0 or start < tick:
            return start
        span = CODE_SPAN.match(text, tick)
        if span is None:  # an unclosed backtick run is literal text
            run = text[tick:]
            pos = tick + len(run) - len(run.lstrip("`"))
        else:
            pos = span.end()


def parse_page(text: str) -> Page:
    for no, line in readable_lines(text):
        if m := STATUS.match(line):
            return Page(m.group(1).split()[0].lower(), no)
    return Page(None, None)
