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
# why: options whose value is the next word, checked against the grep and rg man pages; --color and grep's -T take none
# why: an unknown option counts as a flag, so a value wrongly left out is only checked as a path
GREP_VALUES = frozenset(
    "--type --type-not --glob --iglob --max-count --context --after-context --before-context "
    "--label --colors --encoding --max-depth --max-columns --threads --sort --sortr --type-add "
    "--binary-files --devices --directories --exclude --include --exclude-dir".split()
)
# why: short options with a value; -g -t -T -j -M take one only in rg, where -T is --type-not
SHORT_VALUES = frozenset("ABCmdD")
RG_SHORT_VALUES = frozenset("gtTjM")
# why: these programs may change directory, so a bare private/ argument is not safe for them
ROOT_OK = frozenset("ls echo printf stat test [ pwd mkdir touch tree".split())
_CHDIR = re.compile(r"(?:^|\s)(-C|--chdir|--directory|--cwd|--prefix)(?:\s+|=)(\S+)")
PATTERN_FLAGS = frozenset(("-e", "--regexp"))
FILE_FLAGS = frozenset(("-f", "--file"))
MESSAGE_FLAGS = ("-m", "--message", "--title", "-t", "--body", "-b", "--subject")


def _secret_name(name: str, slashed: bool) -> bool:
    low = name.lower()
    if low == ".env" or low.startswith((".env.", "secrets-")):
        return True
    # why: a glob such as .env* or id_* may reach these files
    if any(c in low for c in "*?[") and low.startswith((".env", "secrets-", "credentials", "id_")):
        return True
    # why: a bare x.key is often code (d.key); a key file is named with its folder
    if low in KEY_NAMES or low.endswith(KEY_SUFFIXES) or (slashed and low.endswith(".key")):
        return True
    return (low.startswith("credentials") and low.endswith(".json")) or ("google" in low and "credentials" in low)


def _in_private(rest: list[str], globs: bool = True) -> str | None:
    if not rest:
        return ROOT
    # why: a variable, brace list or substitution may stand for web-server, so it is not trusted
    if rest[0].lower() == OPEN and (".." in rest or (globs and any(c in r for r in rest for c in "*?["))):
        return SECRET  # why: api-jobs/ is open only for plain names; a glob or .. may leave it
    if any(c in r for r in (rest if rest[0].lower() == OPEN else rest[:1]) for c in "${`"):
        return SECRET
    # why: a glob such as private/*/x or private/** may reach private/web-server/
    # why: the Mac disk ignores case, so Web-Server and CONFIG.PHP are the same files
    # why: tested before OPEN: a link inside api-jobs/ may point at web-server/, so api-jobs/w/config.php is secret too
    lows = [r.lower() for r in rest]
    # why: inside api-jobs/ a glob is open, but a literal web-server or config.php there is not
    same: Callable[[str, str], bool] = (lambda n, r: n == r) if lows[0] == OPEN else fnmatchcase
    if any(same("web-server", r) for r in lows) or same("config.php", lows[-1]) or ("**" in rest and lows[0] != OPEN):
        return SECRET
    return None if lows[0] == OPEN else UNDER


def _parts(token: str, cwd: str) -> list[str]:
    path = os.path.expanduser("~" + token[5:] if token.startswith("$HOME") else token)
    if cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    return os.path.normpath(path).split(os.sep)


# why: ROOT is the private folder itself, UNDER a path inside it that is neither api-jobs nor secret
def classify(token: str, cwd: str = "", globs: bool = True) -> str | None:
    parts = _parts(token, cwd)
    names = [p for p in parts if p not in ("", ".")]
    if not names:
        return None
    lows = [n.lower() for n in names]
    if ".secrets" in lows or ".ssh" in lows or _secret_name(names[-1], "/" in token):
        return SECRET
    found: str | None = None
    for i, part in enumerate(parts):
        # why: macOS's own /private/var and /private/tmp sit at the top of the disk
        if part.lower() != "private" or (i == 1 and parts[0] == ""):
            continue
        kind = _in_private([p for p in parts[i + 1 :] if p], globs)
        if kind == SECRET:
            return SECRET
        found = kind or found
    return found


def _option(word: str, values: frozenset[str]) -> tuple[list[str], str, bool]:
    # why: returns the words to check, what the next word is ("pattern", "value", "other" or ""), and whether a pattern is given
    if word.startswith("--"):
        name, eq, tail = word.partition("=")
        kind = (
            "pattern"
            if name in PATTERN_FLAGS
            else "value"
            if name in FILE_FLAGS
            else "other"
            if name in GREP_VALUES
            else ""
        )
        if eq:
            return ([tail] if kind == "value" else []) if kind else [word], "", kind in ("pattern", "value")
        return [], kind, kind in ("pattern", "value")
    # why: -rnf FILE and -fFILE: the first option with a value ends the cluster
    for i, ch in enumerate(word[1:], 1):
        if ch in "ef" or ch in values:
            kind = "pattern" if ch == "e" else "value" if ch == "f" else "other"
            rest = word[i + 1 :]
            return ([rest] if kind == "value" and rest else []), ("" if rest else kind), kind != "other"
    return [word], "", False


def _grep_paths(args: list[str], program: str = "grep") -> list[str]:
    # why: the search pattern of grep or rg names no file, so a search for the word passes
    kept: list[str] = []
    given, skip = False, ""
    values = SHORT_VALUES | (RG_SHORT_VALUES if program == "rg" else frozenset())
    for i, word in enumerate(args):
        if skip:
            kept += [word] if skip == "value" else []
            skip = ""
        elif word == "--":
            return kept + args[i + 1 + (not given) :]
        elif word.startswith("-") and word != "-":
            words, skip, has = _option(word, values)
            kept += words
            given = given or has
        elif given:
            kept.append(word)
        else:
            given = True  # why: the first plain word is the pattern
    return kept


def _arguments(words: Sequence[str]) -> list[str]:
    program = os.path.basename(words[0]) if words else ""
    if program in GREPS:
        return _grep_paths(list(words[1:]), program)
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
    return any(p.lower() == "private" and not (i == 1 and parts[0] == "") for i, p in enumerate(parts))


def _word_problem(program: str, bulk: bool, token: str, cwd: str, mention: bool = False) -> str | None:
    kind = classify(token, cwd)
    if kind == ROOT and mention:
        kind = None  # why: private inside a longer word (--scope=private, free text) is a mention, not the folder
    if kind == SECRET:
        return f"{token!r} is a secret file or folder"
    if kind == ROOT and (bulk or program not in ROOT_OK):
        return f"{program} on {token!r} reads private/web-server/ too, or moves into it"
    if program in ("cd", "pushd") and (kind or _inside_private(token, cwd)):
        return f"{program} {token!r}: paths from there are not checked; use the full path"
    return None


def _argument_problem(program: str, bulk: bool, word: str, cwd: str) -> str | None:
    spaced = bool(re.search(r"\s", word))
    # why: a name with a space breaks ".." handling when split, so the whole word is judged too
    if spaced and "/" in word:
        what = _word_problem(program, bulk, word, cwd)
        if what:
            return what
    code = "chdir" in word or (not spaced and "(" in word)
    for token in _TOKEN.findall(word):
        if "/" not in token and spaced and not code:
            continue  # why: free text such as "the .env file" names no path
        # why: a standalone word private is the folder; only a part of a longer word is a mention
        what = _word_problem(program, bulk, token, cwd, "/" not in token and token != word and not code)
        if what:
            return what
    return None


# why: the program word may sit in private/; running it is allowed
def command_problem(words: Sequence[str], assigned: Iterable[str], cwd: str = "") -> str | None:
    program = os.path.basename(words[0]) if words else ""
    bulk = program in BULK
    if program == "ln" and any(_inside_private(w, cwd) for w in words[1:] if not w.startswith("-")):
        return "ln in private/ may link to private/web-server/, and later paths through the link are not checked"
    for word in _arguments(words):
        what = _argument_problem(program, bulk, word, cwd)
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
    if pattern and classify(os.path.join(path, pattern), globs=False) == SECRET:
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
    if not any(word in command.lower() for word in KEYWORDS) and "private" not in cwd.lower():
        return None
    # why: the parser drops a wrapper such as env, so its -C DIR is read from the text
    for _opt, folder in _CHDIR.findall(command):
        token = folder.strip("'\"")
        if classify(token, cwd) or _inside_private(token, cwd):
            return "private-folder", f"-C {token!r} moves into private/; paths from there are not checked"
    for cmd in commands:
        what = command_problem(cmd.words, cmd.assigned.values(), cwd)
        if what:
            return "private-folder", what
    return None
