"""Plain text of a GitHub job log for tools/hosts/deploy/ci_pass.py: terminal escapes and control characters out."""

from __future__ import annotations

import re

OSC = re.compile(r"\x1b\](?P<payload>[^\x07\x1b]*)(?:\x07|\x1b\\)")
ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[ -/]*[0-~]")
CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
OFF_WORDS = re.compile(r"SKIPPED|skipped|FAILED")


class HiddenWord(ValueError):
    """An escape sequence carries a word that makes a check log fail."""


def plain_log(text: str) -> str:
    """`text` without CSI, OSC and other escape sequences and without C0 controls (newline and tab stay). An OSC
    payload holding a refused word raises HiddenWord; a word split by an escape rejoins and is seen as one."""
    text = text.replace("\r\n", "\n")

    def osc(m: re.Match[str]) -> str:
        word = OFF_WORDS.search(m.group("payload"))
        if word:
            raise HiddenWord(f"an escape sequence in the job log hides {word[0]!r}")
        return ""

    return CONTROLS.sub("", ESCAPES.sub("", OSC.sub(osc, text)))
