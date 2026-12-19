from __future__ import annotations

import posixpath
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


def bare_private(token: str) -> bool:
    # why: the folder private/ holds web-server/, so naming the folder alone reads it; /private is the macOS root
    path = token.strip("\"'").rstrip("/")
    while posixpath.basename(path) in ("*", "**"):
        path = posixpath.dirname(path).rstrip("/")
    return posixpath.basename(path).lower() == "private" and posixpath.dirname(path) != "/"


def secret_in(text: str) -> str | None:
    found = SECRET.search(text)
    if found:
        return found.group(0)
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    return next((t for t in tokens if bare_private(t)), None)


def tool_problem(tool: str, path: str, pattern: str = "") -> str | None:
    found = secret_in(path) or secret_in(pattern)
    return f"{tool} {path} names {found!r}" if found else None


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
    del commands, cwd, main_of, git  # why: the rule reads the command's text only
    found = secret_in(command)
    return ("private-folder", f"the command names {found!r}") if found else None
