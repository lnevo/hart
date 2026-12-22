from __future__ import annotations

import re
from collections.abc import Iterator

import acts
import shell_parse
import subagent_interp
from shell_parse import SimpleCommand

LAND_SCRIPTS = {"land.py", "takeover_ship.py"}  # why: takeover_ship.py runs land.py
LAND_MAKE = (
    "land",
    "takeover",
    "housekeeping",
)  # why: takeover runs lanes.py takeover; housekeeping runs the batch --land
LAND_TEXT = re.compile(r"\b(land|takeover)\b")  # why: in a line the guard cannot read, from a subagent, it blocks
SCRIPT_WORDS = {"lanes.py": "takeover", "housekeeping.py": "run"}  # why: housekeeping.py run runs the batch --land
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
WORD = r"(?<![\w./-]){}(?:-[\w-]*)?(?![\w./-])"
# why: the raw text match needs no correct parse; heredoc and piped text count, so a new parse form cannot get past it
RAW_TEXT = (
    re.compile(r"\b(land|takeover_ship)\.py\b"),
    re.compile(r"(?<![\w.-])g?make(?![\w.-]).*" + WORD.format("(land|takeover|housekeeping)"), re.S),
    re.compile(r"\blanes\.py\b.*\btakeover\b", re.S),
    re.compile(r"\bdependabot_batch\b.*--la", re.S),
    re.compile(r"\bhousekeeping\.py\b.*(?<![\w-])run(?![\w-])", re.S),
)


def text_lands(command: str) -> bool:
    return any(p.search(command) for p in RAW_TEXT)


def lands(cmd: SimpleCommand, line: str) -> bool:
    # why: make land, land-wait and takeover run factory/agent/land.py, which merges; a direct run counts the same
    head, args = acts.program(cmd), list(cmd.words[1:])
    if head in shell_parse.SHELLS or acts.INTERPRETER.fullmatch(head) or head == "hart-python":
        at = subagent_interp.script_index("python" if head == "hart-python" else head, args)
        if at == -1:  # why: -c code the guard does not parse: fail closed on a land word in it
            return any(LAND_TEXT.search(a) for a in args)
        if at is None:  # why: a program read from stdin (heredoc, pipe, -s, -) is not parsed: fail closed on the line
            return bool(LAND_TEXT.search(line))
        head, args = shell_parse.base(args[at]), args[at + 1 :]
    if head in ("make", "gmake"):
        targets = [a for a in args if not a.startswith("-") and not ASSIGNMENT.match(a)]
        if any(a.split("-", 1)[0] in LAND_MAKE for a in targets):
            return True
        # why: a target from $(...), a backtick or xargs input is not read: fail closed on a land word in the line
        hidden = cmd.from_input or cmd.input_unseen or any(re.search(r"[$`]", a) for a in targets)
        return bool(hidden and LAND_TEXT.search(line))
    if head == "dependabot_batch.py":
        return any(a.startswith("--la") for a in args)
    return head in LAND_SCRIPTS or SCRIPT_WORDS.get(head, "") in args


def land_problems(command: str, agent: str) -> Iterator[tuple[str, str]]:
    # why: R81: the payload carries agent_id only inside a subagent; the agent frontmatter hook covers named agents
    if not agent:
        return
    if text_lands(command) or any(lands(cmd, command) for cmd in acts.commands(command)):
        yield "subagent-land", ""
    elif LAND_TEXT.search(command) and acts.unresolved(command):
        yield "subagent-land", "A line the guard cannot read names land, from a subagent."
