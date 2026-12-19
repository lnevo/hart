from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from block_log import Rule

KEY_NAMES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
KEY_SUFFIXES = ("pem", "p12", "pfx", "ppk", "jks", "keystore")
# why: owner ruling on PR #2761: text matched as written, no path resolved; a path built in a variable passes
# why: the Mac disk ignores case, so Web-Server and CONFIG.PHP are the same files
SECRET = re.compile(
    r"private/web-server|\.secrets|config\.php|secrets-\S"
    r"|(?<![^\W_])(?:" + "|".join(KEY_NAMES) + r")"
    r"|\.(?:" + "|".join(KEY_SUFFIXES) + r")(?![\w-])",
    re.IGNORECASE,
)
# why: a make wt topic (worktrees.TOPIC: no dot, so no file suffix) names a folder or a branch, not a secret file
TOPIC = r"[a-z0-9]+(?:[-_][a-z0-9]+)*(?![\w.-])"
WORK_NAMES = re.compile(
    rf"(\.claude/worktrees/|(?:^|(?<=[\s'\"=:])|(?<=\.\.))(?:refs/(?:heads|remotes)/)?(?:origin/)?agent/[a-z0-9_-]+/"
    rf"|(?:^|(?<=\s))TOPIC=){TOPIC}"
)
GIT_GLOBAL_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"})
GIT_MESSAGE = frozenset({"commit", "tag", "merge", "notes", "stash"})
GIT_STDIN_MESSAGE = frozenset({"commit", "tag", "merge", "notes"})
GH_TEXT = frozenset({"pr", "issue", "release"})
MESSAGE_FLAGS = {"git": ("-m", "-am", "--message"), "gh": ("--body", "-b", "--title", "-t")}
STDIN_FLAGS = {"git": ("-F", "--file"), "gh": ("--body-file", "-F")}


def unnamed(text: str) -> str:
    return WORK_NAMES.sub(r"\1_", text)


def secret_in(text: str) -> str | None:
    found = SECRET.search(unnamed(text))
    return found.group(0) if found else None


def tool_problem(tool: str, path: str, pattern: str = "") -> str | None:
    found = secret_in(path) or secret_in(pattern)
    return f"{tool} {path} names {found!r}" if found else None


def _subcommand(words: Sequence[str]) -> tuple[str, int]:
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in GIT_GLOBAL_VALUE else 1
    return (words[i], i) if i < len(words) else ("", len(words))


def message_parts(words: Sequence[str]) -> tuple[dict[int, str], bool]:
    # why: only these subcommands take -m/-b/-t as text; elsewhere (git diff -b) the next word can be a file
    program = re.split(r"[/\\]", words[0])[-1] if words else ""
    sub, at = _subcommand(words) if program in MESSAGE_FLAGS else ("", 0)
    if not (program == "git" and sub in GIT_MESSAGE) and not (program == "gh" and sub in GH_TEXT):
        return {}, False
    flags, stdin_flags = MESSAGE_FLAGS[program], STDIN_FLAGS[program]
    stdin_ok = program == "gh" or sub in GIT_STDIN_MESSAGE
    dropped: dict[int, str] = {}
    from_stdin = False
    i = at + 1
    while i < len(words):
        word = words[i]
        name, eq, value = word.partition("=")
        nxt = words[i + 1] if i + 1 < len(words) else None
        if word in flags and nxt is not None:
            dropped[i + 1] = nxt
            i += 1
        elif eq and name in flags and name.startswith("--"):
            dropped[i] = value
        elif program == "git" and word.startswith("-m") and len(word) > 2:
            dropped[i] = word[2:]
        elif stdin_ok and ((word in stdin_flags and nxt == "-") or word in {f"{f}=-" for f in stdin_flags} | {"-F-"}):
            from_stdin = True
        i += 1
    return dropped, from_stdin


# why: a substitution runs a command (`$(<file)` reads a file with no word for it), so such text stays in the match
SUBSTITUTION = re.compile(r"\$\(|`|[<>]\(")


def _command_secret(cmd: Any) -> tuple[str | None, list[str]]:
    dropped, from_stdin = message_parts(cmd.words)
    dropped = {n: t for n, t in dropped.items() if not SUBSTITUTION.search(t)}
    plain_stdin = from_stdin and bool(cmd.stdin) and not SUBSTITUTION.search(cmd.stdin)
    texts = list(dropped.values()) + ([cmd.stdin] if plain_stdin else [])
    kept = [w for n, w in enumerate(cmd.words) if n not in dropped]
    kept += list(cmd.assigned.values()) + ([] if plain_stdin else [cmd.stdin])
    return next((found for word in kept if (found := secret_in(word))), None), texts


RULES = {
    "private-folder": Rule(
        "Secret files (private/web-server/, .secrets, config.php, secrets-*, key files) hold the owner's logins, "
        "hosts and keys; agents do not read or write them. private/api-jobs/ and the rest of private/ are open.",
        "ask the owner for the value you need; a program kept there, or a deploy script that reads its own config, "
        "still runs",
    )
}


def problem(
    command: str,
    commands: Sequence[Any],
    cwd: str,
    main_of: Callable[[str], str | None],
    git: Callable[..., str],
) -> tuple[str, str] | None:
    # why: each parsed command is matched too, so a secret beside a message (`cat x; git commit -m x`) is found
    del cwd, main_of, git  # why: the rule reads the command's text only
    # why: the message's own place in the line is unknown, so strip it from the first and from the last match;
    # why: a short message cannot then cut a secret that stands before it (a leading redirection) in both readings
    first = last = command
    messages: list[str] = []
    for cmd in commands:
        found, texts = _command_secret(cmd)
        if found:
            return "private-folder", f"the command names {found!r}"
        messages += texts
    # why: longest first, so a short message cannot cut into a longer one that holds it
    for message in sorted(messages, key=len, reverse=True):
        first = first.replace(message, "", 1)
        head, sep, tail = last.rpartition(message)
        last = head + tail if sep else last
    found = secret_in(first) or secret_in(last)
    return ("private-folder", f"the command names {found!r}") if found else None
