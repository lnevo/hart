from __future__ import annotations

import re

OSC = re.compile(r"\x1b\](?P<payload>[^\x07\x1b]*)(?:\x07|\x1b\\)")
ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[ -/]*[0-~]")
CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
OFF_WORDS = re.compile(r"SKIPPED|skipped|FAILED")


class HiddenWord(ValueError):
    pass


def plain_log(text: str) -> str:
    # why: an OSC payload with a refused word raises, so no escape hides it; a split word rejoins once escapes go
    text = text.replace("\r\n", "\n")

    def osc(m: re.Match[str]) -> str:
        word = OFF_WORDS.search(m.group("payload"))
        if word:
            raise HiddenWord(f"an escape sequence in the job log hides {word[0]!r}")
        return ""

    return CONTROLS.sub("", ESCAPES.sub("", OSC.sub(osc, text)))
