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
# why: a heredoc, herestring or piped body is text, often notes: it refuses only a run of make land (or a goal), land.py, gh pr merge
_RUN = r"(?:^|[;&|(`'\"]|\$\()[ \t]*(?:\w+=\S*[ \t]+)*"
BODY_WORD = re.compile(
    rf"{_RUN}g?make\b[^\n;&|'\"]*?\b(?:land|takeover|housekeeping)(?![\w.])"
    rf"|{_RUN}(?:(?:python3?|hart-python|bash|sh|zsh)[ \t]+(?:-\S+[ \t]+)*)?[\w./-]*(?:land|takeover_ship)\.py\b"
    r"|['\"]g?make['\"][ \t]*,[ \t]*(?:['\"]-\S*['\"][ \t]*,[ \t]*)*['\"](?:land|takeover|housekeeping)(?:-[\w-]*)?['\"]"
    r"|\blanes\.py\s+takeover\b|\bhousekeeping\.py\s+run\b|\bdependabot_batch\.py\b[^\n]*--la(?:n|nd)?(?![\w-])"
    r"|\bgh\s+pr\s+merge|['\"]merge['\"]|/merge\b",
    re.M,
)
SCRIPT_WORDS = {"lanes.py": "takeover", "housekeeping.py": "run"}  # why: housekeeping.py run runs the batch --land
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
GOAL_VAR = re.compile(r"\.[\w.]*\s*[:+?!]*=(.*)", re.S)
FILE_JOINED = re.compile(r"(?:--file=|--makefile=|-[^-\s]*?f)(.+)")
FILE_OPTION = re.compile(r"--file|--makefile|-[^-\s]*f")
MERGE_ENDPOINT = re.compile(r"/merge/?(?:\?.*)?$")
UNSEEN_RUNNERS = {"eval", "source", "."}
FD_PATH = re.compile(r"/dev/fd/|/proc/[^/]+/fd/|[<>]\(")
LAND_GOAL = re.compile(r"(?:land|takeover|housekeeping)(?:-[\w-]*)?")


def inline_path(word: str) -> bool:
    # why: a /dev/fd, /proc/*/fd, stdin or <(...) operand (bare or after -f/--file=) reads text held on the line
    joined = FILE_JOINED.fullmatch(word)
    values = [word, joined.group(1)] if joined else [word]
    return any(v in shell_parse.STDIN_PATHS or FD_PATH.match(v) for v in values)


def inline_text(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> str:
    # why: every heredoc and herestring on any fd, each <(...) or >(...) body and the commands piping in
    subs = [w for w in cmd.words if re.search(r"[<>]\(", w)]
    fed = acts.feeders(found, cmd) if cmd.input_unseen else []
    piped = [" ".join(c.words) + "\n" + c.stdin for c in fed]
    return "\n".join([cmd.stdin, *shell_parse.operands(list(cmd.words[1:]))[1], *subs, *piped])


def inline_words(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> str:
    # why: the words of the commands that pipe into cmd and its <(...) operands are command text, not a heredoc body
    fed = acts.feeders(found, cmd) if cmd.input_unseen else []
    return "\n".join([*(w for w in cmd.words if re.search(r"[<>]\(", w)), *(" ".join(c.words) for c in fed)])


def reads_inline(found: Sequence[SimpleCommand], cmd: SimpleCommand, head: str, ops: list[str]) -> bool:
    # why: a shell, interpreter or make whose operand reads its own inline input runs that text: check it all
    makes = head in ("make", "gmake")
    runs = head in shell_parse.SHELLS or bool(acts.INTERPRETER.fullmatch(head)) or head == "hart-python"
    if not (runs or makes or inline_path(cmd.words[0])):
        return False
    script = subagent_interp.script_index("python" if head == "hart-python" else head, ops) if runs else None
    odd = script is not None and script >= 0 and not regular(ops[script])
    if not (odd or any(inline_path(w) for w in cmd.words)):
        return False
    return bool(BODY_WORD.search(inline_text(found, cmd)) or LAND_WORD.search(inline_words(found, cmd)))


def regular(word: str) -> bool:
    return not (inline_path(word) or word.startswith(("/dev/", "/proc/")) or re.search(r"[$`]", word))


def dropped_goals(words: Sequence[str]) -> bool:
    # why: the words are dequoted, so a quoted '>' or '<<<' value (make -o '>' land) looks like a redirect
    for i, word in enumerate(words[1:-1], 1):
        found = shell_parse.REDIRECT.fullmatch(word)
        if found and not found.group(2) and LAND_GOAL.fullmatch(words[i + 1]):
            return True
    return False


def unseen_lands(found: Sequence[SimpleCommand], cmd: SimpleCommand, text: str) -> bool:
    # why: the text that feeds a program the guard cannot read: its own words, its heredoc, the commands piping in
    fed = acts.feeders(found, cmd) if (cmd.input_unseen or cmd.from_input) else []
    if cmd.from_input:
        fed += [c for c in found if c.part == cmd.part and c is not cmd and c not in fed]
    words = [text, *(" ".join(c.words) for c in fed)]
    return bool(LAND_WORD.search("\n".join(words)) or BODY_WORD.search("\n".join([cmd.stdin, *(c.stdin for c in fed)])))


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


def make_lands(found: Sequence[SimpleCommand], cmd: SimpleCommand, ops: list[str]) -> bool:
    targets = goals(ops)
    if any(a.split("-", 1)[0] in LAND_MAKE for a in targets) or dropped_goals(cmd.words):
        return True
    if reads_makefile(ops) and unseen_lands(found, cmd, " ".join(cmd.words)):
        return True
    hidden = cmd.from_input or cmd.input_unseen or any(re.search(r"[$`]", a) for a in targets)
    return bool(hidden) and unseen_lands(found, cmd, " ".join(targets))


def lands(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> bool:
    # why: make land, land-wait and takeover run factory/agent/land.py, which merges; a direct run counts the same
    if not cmd.words:
        return False
    head, ops = acts.program(cmd), shell_parse.operands(list(cmd.words[1:]))[0]
    if not head or head in UNSEEN_RUNNERS:
        return unseen_lands(found, cmd, " ".join(cmd.words))
    if reads_inline(found, cmd, head, ops):
        return True
    if head in shell_parse.SHELLS or acts.INTERPRETER.fullmatch(head) or head == "hart-python":
        ran = run_script(found, cmd, head, ops)
        if isinstance(ran, bool):
            return ran
        head, ops = ran
    if head in ("make", "gmake"):
        return make_lands(found, cmd, ops)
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
