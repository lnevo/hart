from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

import acts
import shell_parse
import subagent_git
import subagent_interp
from shell_parse import SimpleCommand

LAND_SCRIPTS = {"land.py", "takeover_ship.py"}  # why: takeover_ship.py runs land.py
LAND_MAKE = (
    "land",
    "takeover",
    "housekeeping",
)  # why: takeover runs lanes.py takeover; housekeeping runs the batch --land
# why: matched only on the text of a program the guard cannot read, never on a whole readable line
LAND_WORD = re.compile(
    r"\b(land|takeover|takeover_ship|housekeeping)\b|--la(?:n|nd)?(?![\w-])"
    r"|gh\s+pr\s+merge|['\"]merge['\"]|/merge\b"
)
SCRIPT_WORDS = {"lanes.py": "takeover", "housekeeping.py": "run"}  # why: housekeeping.py run runs the batch --land
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
GOAL_VAR = re.compile(r"\.[\w.]*\s*[:+?!]*=(.*)", re.S)
FILE_JOINED = re.compile(r"(?:--file=|--makefile=|-[^-\s]*?f)(.+)")
FILE_OPTION = re.compile(r"--file|--makefile|-[^-\s]*f")
MERGE_ENDPOINT = re.compile(r"/merge/?(?:\?.*)?$")
UNSEEN_RUNNERS = {"eval", "source", "."}


def unseen_lands(found: Sequence[SimpleCommand], cmd: SimpleCommand, text: str) -> bool:
    # why: the text that feeds a program the guard cannot read: its own words, its heredoc, the commands piping in
    fed = acts.feeders(found, cmd) if (cmd.input_unseen or cmd.from_input) else []
    if cmd.from_input:
        fed += [c for c in found if c.part == cmd.part and c is not cmd and c not in fed]
    held = [text, cmd.stdin, *(" ".join(c.words) + "\n" + c.stdin for c in fed)]
    return bool(LAND_WORD.search("\n".join(held)))


def module(ops: list[str]) -> tuple[str, list[str]] | None:
    # why: python -m NAME (or -mNAME, -um NAME) runs the module NAME; -c and the other code options give None
    i = 0
    while i < len(ops):
        how, at = subagent_interp.cluster(ops[i], "python")
        if how == "code":
            word = ops[i]
            if word[at] != "m":
                return None
            if word[at + 1 :]:
                return word[at + 1 :], ops[i + 1 :]
            return (ops[i + 1], ops[i + 2 :]) if i + 1 < len(ops) else None
        i += 2 if how == "next" else 1
    return None


def goals(ops: list[str]) -> list[str]:
    out: list[str] = []
    for a in ops:
        if a.startswith("-") or ASSIGNMENT.match(a):
            continue
        goal = GOAL_VAR.fullmatch(a)
        out += goal.group(1).split() if goal else [a]
    return out


def reads_makefile(ops: list[str]) -> bool:
    for i, a in enumerate(ops):
        joined = FILE_JOINED.fullmatch(a)
        if joined and joined.group(1) in shell_parse.STDIN_PATHS:
            return True
        if FILE_OPTION.fullmatch(a) and ops[i + 1 : i + 2] and ops[i + 1] in shell_parse.STDIN_PATHS:
            return True
    return False


def gh_merges(ops: list[str]) -> bool:
    if subagent_git.gh_words(ops) == ["pr", "merge"]:
        return True
    if subagent_git.gh_words(ops, 1) != ["api"]:
        return False
    rest = ops[ops.index("api") + 1 :]
    if not subagent_git.gh_api_writes(rest):
        return False
    return any(MERGE_ENDPOINT.search(a) for a in rest) or ("graphql" in rest and "merge" in " ".join(rest).lower())


def run_script(
    found: Sequence[SimpleCommand], cmd: SimpleCommand, head: str, ops: list[str]
) -> tuple[str, list[str]] | bool:
    # why: a shell or interpreter runs the script it names: that script is the program; a verdict comes back as a bool
    name = "python" if head == "hart-python" else head
    at = subagent_interp.script_index(name, ops)
    named = module(ops) if name.startswith("python") and at == -1 else None
    if named is not None:
        mod, ops = named
        if mod == "runpy":
            if not ops:
                return False
            mod, ops = ops[0], ops[1:]
            if mod.endswith(".py") or "/" in mod:
                ops, at = [mod, *ops], 0
        if at != 0:
            if cmd.from_input and "{}" in mod:
                return unseen_lands(found, cmd, " ".join(cmd.words))
            return mod.rsplit(".", 1)[-1] + ".py", ops
    if at is None or at < 0 or (cmd.from_input and "{}" in ops[at]):
        return unseen_lands(found, cmd, " ".join(cmd.words))
    return shell_parse.base(ops[at]), ops[at + 1 :]


def lands(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> bool:
    # why: make land, land-wait and takeover run factory/agent/land.py, which merges; a direct run counts the same
    if not cmd.words:
        return False
    head, ops = acts.program(cmd), shell_parse.operands(list(cmd.words[1:]))[0]
    if not head or head in UNSEEN_RUNNERS:
        return unseen_lands(found, cmd, " ".join(cmd.words))
    if head in shell_parse.SHELLS or acts.INTERPRETER.fullmatch(head) or head == "hart-python":
        ran = run_script(found, cmd, head, ops)
        if isinstance(ran, bool):
            return ran
        head, ops = ran
    if head in ("make", "gmake"):
        targets = goals(ops)
        if any(a.split("-", 1)[0] in LAND_MAKE for a in targets):
            return True
        if reads_makefile(ops) and unseen_lands(found, cmd, " ".join(cmd.words)):
            return True
        hidden = cmd.from_input or cmd.input_unseen or any(re.search(r"[$`]", a) for a in targets)
        return bool(hidden) and unseen_lands(found, cmd, " ".join(targets))
    if head == "dependabot_batch.py":
        return any(a.startswith("--la") for a in ops)
    if head == "gh":
        return gh_merges(ops)
    return head in LAND_SCRIPTS or (head in SCRIPT_WORDS and SCRIPT_WORDS[head] in ops)


def land_problems(command: str, agent: str) -> Iterator[tuple[str, str]]:
    # why: R81: the payload carries agent_id only inside a subagent; the agent frontmatter hook covers named agents
    if not agent:
        return
    try:
        found, rough = acts.parse(command)
    except shell_parse.TooDeep:  # why: line_problems refuses it as nested-shells
        return
    if any(lands(found, cmd) for cmd in found):
        yield "subagent-land", ""
    elif rough and LAND_WORD.search(command):
        yield "subagent-land", "A line the guard cannot split names land, from a subagent."
