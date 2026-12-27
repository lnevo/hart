from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

import acts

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
# why: a make wt topic (TOPIC in factory/ship.py: no dot, so no file suffix) names a folder or a branch, not a secret file
TOPIC = r"[a-z0-9]+(?:[-_][a-z0-9]+)*(?![\w.-])"
WORK_NAMES = re.compile(
    rf"(\.claude/worktrees/|(?:^|(?<=[\s'\"=:])|(?<=\.\.))(?:refs/(?:heads|remotes)/)?(?:origin/)?agent/[a-z0-9_-]+/"
    rf"|(?:^|(?<=\s))TOPIC=){TOPIC}"
)


def unnamed(text: str) -> str:
    # why: a topic followed by a slash can join the next text into a secret (a topic named private, then web-server);
    # why: such a topic stays in the match
    def swap(found: re.Match[str]) -> str:
        end = found.end()
        crossing = any(s.start() < end < s.end() for s in SECRET.finditer(found.string))
        return found.group(0) if crossing else found.group(1) + "_"

    return WORK_NAMES.sub(swap, text)


def secret_in(text: str) -> str | None:
    found = SECRET.search(unnamed(text))
    return found.group(0) if found else None


OUTWARD = {"gh", "curl", "wget", "scp", "sftp", "ftp", "rsync", "nc", "ncat", "ssh", "http", "https", "mosquitto_pub"}
RULES = {
    "private-folder": Rule(
        "Secret files (private/web-server/, .secrets, config.php, secrets-*, key files) hold the owner's logins, "
        "hosts and keys (R4); a command that sends data off the Mac (gh, curl, scp, ssh, git push) does not name "
        "them. Local commands pass.",
        "ask the owner for the value you need; a deploy script that reads its own config still runs",
    )
}


def sends_out(words: Sequence[str]) -> bool:
    head = re.split(r"[/\\]", words[0].removeprefix("="))[-1] if words else ""
    return head in OUTWARD or (head == "git" and "push" in words[1:])


def problem(command: str, commands: Sequence[Any]) -> tuple[str, str] | None:
    # why: R4 keeps the old reach: in a line that sends data out, a secret named by any command it runs (read into a
    # why: variable or a temp file first) blocks; a heredoc body or note is text, unless the act cannot be read
    if not any(sends_out(list(c.words)) for c in commands):
        return None
    named = any(secret_in(" ".join([*c.words, *c.assigned.values()])) for c in commands)
    if named or (acts.unresolved(command) and secret_in(command)):
        return "private-folder", "the command names a secret file and sends data out"
    return None
