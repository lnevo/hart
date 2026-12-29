from __future__ import annotations

import re
from collections.abc import Sequence

import shell_parse
from shell_parse import SimpleCommand, base
from subagent_interp import script_index

HTTP_CLIENTS = {"curl", "wget", "http", "https", "xh"}
INTERPRETER = re.compile(r"(hart-)?python[\d.]*|node|perl|ruby")
REDIRECT_OUT = re.compile(r"(?:\d*|&|\{[A-Za-z_]\w*\})(?:<>|>>?)&?[|!]?")
DESCRIPTORS = re.compile(r"\d+-?|-")
QUIET_TARGETS = {"/dev/null", "/dev/stdout", "/dev/stderr"}


# why: these run a command line the parser does not open (ssh pi 'cmd', docker exec c cmd, eval "$x")
REMOTE_RUNNERS = {"ssh", "docker", "kubectl", "podman", "eval", "source", "."}


def parse(text: str) -> tuple[list[SimpleCommand], bool]:
    # why: shell_parse.TooDeep passes up; the guards block it as nested-shells. True: split rough
    try:
        # why: spelled_commands keeps its mark on a $ it could not spell; the guards read the $ itself
        return [shell_parse._unmarked(c) for c in shell_parse.spelled_commands(text)], False
    except shell_parse.TooDeep:
        raise
    except shell_parse.ParseError:
        return shell_parse.rough_commands(text), True


def commands(text: str) -> list[SimpleCommand]:
    return parse(text)[0]


def unresolved(text: str) -> bool:
    # why: R74, R4: where the act cannot be read (a rough split, a program word the text does not show, a command
    # why: run on another host or by eval) the layout, host and private-data guards match the whole line
    found, rough = parse(text)
    return rough or any(c.words and (not program(c) or program(c) in REMOTE_RUNNERS) for c in found)


def program(cmd: SimpleCommand) -> str:
    # why: a program word the text does not show ($P, `...`) is ""
    if not cmd.words or re.search(r"[$`]", cmd.words[0]):
        return ""
    return base(cmd.words[0])


def inline_code(cmd: SimpleCommand) -> str:
    name = program(cmd)
    if not INTERPRETER.fullmatch(name):
        return ""
    words, here, _redirected = shell_parse.operands(list(cmd.words[1:]))
    script = script_index(name, words)
    if script is None:
        return "\n".join(t for t in (cmd.stdin, *here) if t)
    return " ".join(cmd.words[1:]) if script < 0 else ""


def unseen_code(cmd: SimpleCommand) -> bool:
    name, words = program(cmd), list(cmd.words[1:])
    if name in shell_parse.SHELLS:
        return not words and (cmd.input_unseen or not cmd.stdin)
    if not INTERPRETER.fullmatch(name):
        return False
    kept, _here, redirected = shell_parse.operands(words)
    if next((w for w in words if not w.startswith("-")), "").startswith("<("):
        return True
    return script_index(name, kept) is None and (cmd.input_unseen or redirected or not inline_code(cmd))


def own_text(cmd: SimpleCommand) -> str:
    return " ".join(cmd.words) if program(cmd) in HTTP_CLIENTS else inline_code(cmd)


def part_text(found: Sequence[SimpleCommand], cmd: SimpleCommand, line: str) -> str:
    # why: a commit message sits in the command's own part (its heredoc, a $(cat <<EOF) it holds); a rough split has
    # why: no parts, so the whole line counts
    if cmd.part < 0:
        return line
    # why: M=$(cat <<'X' ... X); gh pr create --body "$M": an assignment part can hold the message
    fed, assigning = feeders(found, cmd), {c.part for c in found if not c.words and c.assigned}
    held = [c for c in found if c.part == cmd.part or c in fed or c.part in assigning]
    return "\n".join(" ".join(c.words) + "\n" + c.stdin + "\n" + " ".join(c.assigned.values()) for c in held)


def feeders(found: Sequence[SimpleCommand], cmd: SimpleCommand) -> list[SimpleCommand]:
    # why: the commands piping into `cmd`, part by part back while each reads a pipe (cat x | base64 | curl -d @-);
    # why: a shell's -c text shares the part of the shell that runs it, so earlier commands of that part count too
    at = next(i for i, c in enumerate(found) if c is cmd)
    out = [c for c in found[:at] if c.part == cmd.part] if cmd.input_unseen else []
    part, reads = cmd.part, cmd.input_unseen
    while reads and part > 0:
        part -= 1
        before = [c for c in found if c.part == part]
        out += before
        # why: a part with no command (the `}` closing a group) passes the pipe on to the part before it
        reads = any(c.input_unseen for c in before) if before else True
    return out


def with_input(found: Sequence[SimpleCommand], cmd: SimpleCommand, text: str) -> str:
    # why: xargs or a pipe can hand a command its topic, URL or code; the feeding commands' text then counts
    if not text and not INTERPRETER.fullmatch(program(cmd)):
        return text
    if not (cmd.input_unseen or cmd.from_input):
        return text
    fed = feeders(found, cmd)
    return "\n".join([text, *(" ".join(c.words) + "\n" + c.stdin for c in fed)])


def remote_operand(args: Sequence[str]) -> bool:
    # why: scp and rsync read an operand as host:path when a colon stands before its first slash; a host part the
    # why: text does not show ($VAR, $(...), backticks) may be a host
    heads = [a.split("/", 1)[0] for a in args if not a.startswith("-")]
    return any(a.startswith("rsync:") or ":" in a or "$" in a or "`" in a for a in heads)


def written_files(words: Sequence[str]) -> list[str]:
    out = []
    for i, word in enumerate(words):
        found = REDIRECT_OUT.match(word)
        if not found:
            continue
        target = word[found.end() :] or (words[i + 1] if i + 1 < len(words) else "")
        copies = "&" in found.group()[1:] and DESCRIPTORS.fullmatch(target)  # why: 2>&1 names no file, >&F does
        if target and not copies and target not in QUIET_TARGETS:
            out.append(target)
    return out
