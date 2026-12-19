from __future__ import annotations

import os
import re
import shlex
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


def secret_in(text: str) -> str | None:
    found = SECRET.search(text)
    return found.group(0) if found else None


def is_folder(path: str) -> bool:
    # why: the folder itself (private, private/, ../private/) holds web-server/, which a bulk read reaches
    parts = path.replace("\\", "/").rstrip("/").split("/")
    return parts[-1].lower() == "private" and parts[:-1] != [""]  # why: /private on macOS is not the repo folder


def tool_problem(tool: str, path: str, pattern: str = "") -> str | None:
    found = secret_in(path) or secret_in(pattern)
    if not found and tool == "Grep":
        # why: Grep over the folder reads web-server/; a Grep glob inside the folder does too
        if is_folder(path):
            found = path
        elif re.match(r"(?:\S*/)?private/\*", pattern, re.IGNORECASE):
            found = pattern
    return f"{tool} {path} names {found!r}" if found else None


RULES = {
    "private-folder": Rule(
        "Secret files (private/web-server/, .secrets, config.php, secrets-*, key files) hold the owner's logins, "
        "hosts and keys; agents do not read or write them. private/api-jobs/ and the rest of private/ are open.",
        "ask the owner for the value you need; a program kept there, or a deploy script that reads its own config, "
        "still runs",
    )
}


# why: these read or copy every file under a folder argument, so the folder's web-server/ goes with it
BULK = frozenset(
    "grep egrep fgrep zgrep rg ag ack cp mv tar rsync zip scp find cat head tail less more sed awk strings xxd".split()
)
SEARCH = frozenset("grep egrep fgrep zgrep rg ag ack".split())
SEPARATORS = re.compile(r"&&|\|\||[;|&\n(){}]")
FOLDER_GLOB = re.compile(r"(?:\S*/)?private/(?:\*|\.)?$", re.IGNORECASE)


def bulk_read(command: str, cwd: str) -> str | None:
    # why: returns what hands the whole folder to a bulk reader; a search pattern is not an argument
    for segment in SEPARATORS.split(command):
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split()
        if not words:
            continue
        name = os.path.basename(words[0])
        args = [w for w in words[1:] if not w.startswith("-")]
        if name == "cd" and args and is_folder(args[0]):
            return segment.strip()
        if name not in BULK:
            continue
        if name in SEARCH and not any(w == "-e" or w.startswith(("--regexp", "-f")) for w in words[1:]):
            args = args[1:]  # why: the first argument of a search is its pattern
        for arg in args:
            if is_folder(arg) or FOLDER_GLOB.match(arg):
                return arg
        if is_folder(cwd) and (not args or any(a in (".", "*", "./") for a in args)):
            return f"{name} in {cwd}"
    return None


def problem(
    command: str,
    commands: Sequence[Any],
    cwd: str,
    main_of: Callable[[str], str | None],
    git: Callable[..., str],
) -> tuple[str, str] | None:
    del commands, main_of, git  # why: the rule reads the command's text and directory only
    found = secret_in(command)
    if found:
        return ("private-folder", f"the command names {found!r}")
    found = bulk_read(command, cwd)
    return ("private-folder", f"the command reads the whole folder: {found!r}") if found else None
