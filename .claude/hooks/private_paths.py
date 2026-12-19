from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Sequence
from fnmatch import fnmatchcase
from typing import Any

from block_log import Rule

KEY_NAMES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
KEY_SUFFIXES = (".pem", ".p12", ".pfx", ".ppk", ".jks", ".keystore")
OPEN = "api-jobs"
SECRET, ROOT, UNDER = "secret", "root", "under"
# why: a word may hold several paths (python3 -c "open('a')", --out=a, a:b)
_TOKEN = re.compile(r"[^\s'\"=(),;:<>|&`]+")
# why: a command with none of these words is not parsed
KEYWORDS: tuple[str, ...] = ("private", ".secrets", ".ssh", ".env", "credentials", "secrets-", "id_", ".key")
KEYWORDS += ("config.php", "web-server", *KEY_SUFFIXES)

# why: handed the whole private/ folder, these read, copy or pack private/web-server/ with it
# why: rm, chmod and the like would wreck the gitignored logins and keys, which no repo copy holds; find may feed a reader
BULK = frozenset("grep egrep fgrep rg ag ack cp mv rsync scp sftp tar zip 7z rclone ditto cpio git find".split())
BULK |= frozenset("rm rmdir unlink shred truncate chmod chown chgrp ln".split())
GREPS = frozenset("grep egrep fgrep rg ag ack".split())
# why: options whose value is the next word; an unknown option counts as a flag, so its value is checked as a path
GREP_VALUES = frozenset(
    "-A -B -C -m -d -D -g -t -T -j -M --type --type-not --glob --iglob --max-count --context "
    "--after-context --before-context --label --color --colors --encoding --max-depth --max-columns "
    "--threads --sort --sortr --type-add".split()
)
PATTERN_FLAGS = frozenset(("-e", "--regexp"))
FILE_FLAGS = frozenset(("-f", "--file"))
MESSAGE_FLAGS = ("-m", "--message", "--title", "-t", "--body", "-b", "--subject")


def _secret_name(name: str, slashed: bool) -> bool:
    low = name.lower()
    if name == ".env" or name.startswith(".env.") or name.startswith("secrets-"):
        return True
    # why: a bare x.key is often code (d.key); a key file is named with its folder
    if name in KEY_NAMES or low.endswith(KEY_SUFFIXES) or (slashed and low.endswith(".key")):
        return True
    return (low.startswith("credentials") and low.endswith(".json")) or ("google" in low and "credentials" in low)


def _in_private(rest: list[str]) -> str | None:
    if not rest:
        return ROOT
    # why: a variable, brace list or substitution may stand for web-server, so it is not trusted
    if any(c in rest[0] for c in "${`"):
        return SECRET
    if rest[0] == OPEN:
        return None
    # why: a glob such as private/*/x or private/** may reach private/web-server/
    if fnmatchcase("web-server", rest[0]) or fnmatchcase("config.php", rest[-1]) or "**" in rest:
        return SECRET
    return UNDER


def _parts(token: str, cwd: str) -> list[str]:
    path = os.path.expanduser("~" + token[5:] if token.startswith("$HOME") else token)
    if cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    return os.path.normpath(path).split(os.sep)


# why: ROOT is the private folder itself, UNDER a path inside it that is neither api-jobs nor secret
def classify(token: str, cwd: str = "") -> str | None:
    parts = _parts(token, cwd)
    names = [p for p in parts if p not in ("", ".")]
    if not names:
        return None
    if ".secrets" in names or ".ssh" in names or _secret_name(names[-1], "/" in token):
        return SECRET
    found: str | None = None
    for i, part in enumerate(parts):
        # why: macOS's own /private/var and /private/tmp sit at the top of the disk
        if part != "private" or (i == 1 and parts[0] == ""):
            continue
        kind = _in_private([p for p in parts[i + 1 :] if p])
        if kind == SECRET:
            return SECRET
        found = kind or found
    return found


def _grep_paths(args: list[str]) -> list[str]:
    # why: the search pattern of grep or rg names no file, so a search for the word passes
    kept: list[str] = []
    given, skip = False, ""
    for i, word in enumerate(args):
        if skip:
            kept += [word] if skip == "value" else []
            skip = ""
        elif word == "--":
            return kept + args[i + 1 + (not given) :]
        elif word in PATTERN_FLAGS or word in FILE_FLAGS:
            skip, given = "pattern" if word in PATTERN_FLAGS else "value", True
        elif word.startswith("--regexp="):
            given = True
        elif word in GREP_VALUES:
            skip = "value"
        elif (word.startswith("-") and word != "-") or given:
            kept.append(word)
        else:
            given = True  # why: the first plain word is the pattern
    return kept


def _arguments(words: Sequence[str]) -> list[str]:
    program = os.path.basename(words[0]) if words else ""
    if program in GREPS:
        return _grep_paths(list(words[1:]))
    if program not in ("git", "gh"):
        return list(words[1:])
    # why: a commit message or PR title that mentions the folders reads nothing from them
    kept, skip = [], False
    for word in words[1:]:
        if skip:
            skip = False
        elif word in MESSAGE_FLAGS:
            skip = True
        elif not any(word.startswith(f + "=") for f in MESSAGE_FLAGS if f.startswith("--")):
            kept.append(word)
    return kept


def _inside_private(token: str, cwd: str) -> bool:
    parts = _parts(token, cwd)
    return any(p == "private" and not (i == 1 and parts[0] == "") for i, p in enumerate(parts))


def _word_problem(program: str, bulk: bool, token: str, cwd: str) -> str | None:
    kind = classify(token, cwd)
    if kind == SECRET:
        return f"{token!r} is a secret file or folder"
    if kind == ROOT and bulk:
        return f"{program} on {token!r} reads private/web-server/ too"
    if program in ("cd", "pushd") and (kind or _inside_private(token, cwd)):
        return f"{program} {token!r}: paths from there are not checked; use the full path"
    return None


# why: the program word may sit in private/; running it is allowed
def command_problem(words: Sequence[str], assigned: Iterable[str], cwd: str = "") -> str | None:
    program = os.path.basename(words[0]) if words else ""
    bulk = program in BULK
    for word in _arguments(words):
        for token in _TOKEN.findall(word):
            what = _word_problem(program, bulk, token, cwd)
            if what:
                return what
    for value in assigned:
        for token in _TOKEN.findall(value):
            if classify(token, cwd):
                return f"{token!r} is held in a variable, so the guard cannot see what reads it"
    return None


# why: pattern is a Glob pattern under path, which is absolute
def tool_problem(tool: str, path: str, pattern: str = "") -> str | None:
    kind = classify(path)
    if kind == SECRET:
        return f"{tool} {path}"
    if tool in ("Grep", "Glob") and kind == ROOT:
        return f"{tool} on the whole of {path} reads private/web-server/ too"
    if pattern and classify(os.path.join(path, pattern)) == SECRET:
        return f"{tool} {pattern} under {path}"
    return None


RULES = {
    "private-folder": Rule(
        "Secret files (private/web-server/, .secrets, private/**/config.php, .env*, key and credential files, "
        "secrets-*, ~/.ssh) hold the owner's logins, hosts and keys; agents do not read or write them. "
        "private/api-jobs/ and the rest of private/ are open.",
        "ask the owner for the value you need; a program kept there, or a deploy script that reads its own config, still runs",
    )
}


def problem(
    command: str,
    commands: Sequence[Any],
    cwd: str,
    main_of: Callable[[str], str | None],
    git: Callable[..., str],
) -> tuple[str, str] | None:
    del main_of, git  # why: a path is judged by its name, wherever the checkout sits
    if not any(word in command for word in KEYWORDS) and "private" not in cwd:
        return None
    for cmd in commands:
        what = command_problem(cmd.words, cmd.assigned.values(), cwd)
        if what:
            return "private-folder", what
    return None
