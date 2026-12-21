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
# why: a make wt topic (worktrees.TOPIC: no dot, so no file suffix) names a folder or a branch, not a secret file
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
        "hosts and keys (R26); a command that sends data off the Mac (gh, curl, scp, ssh, git push) does not name "
        "them. Local commands pass.",
        "ask the owner for the value you need; a deploy script that reads its own config still runs",
    )
}


def sends_out(words: Sequence[str]) -> bool:
    head = re.split(r"[/\\]", words[0].removeprefix("="))[-1] if words else ""
    return head in OUTWARD or (head == "git" and "push" in words[1:])


def problem(command: str, commands: Sequence[Any]) -> tuple[str, str] | None:
    # why: the act, not the text: the secret file stands among the outward command's own words or those of a command
    # why: piping into it; a heredoc, a note or a local read that names one is not sent. A piped command with no
    # why: part (inside bash -c, or a rough split) reads the whole line
    for cmd in commands:
        if not sends_out(list(cmd.words)):
            continue
        texts = [" ".join(c.words) for c in [*acts.feeders(commands, cmd), cmd]]
        if any(secret_in(t) for t in texts) or (cmd.input_unseen and cmd.part < 0 and secret_in(command)):
            return "private-folder", "the command names a secret file and sends data out"
    return None
