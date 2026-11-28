#!/usr/bin/env python3
"""Block subagent shell commands that publish, touch hosts, or act on the railroad.

Runs as a PreToolUse hook from .claude/agents/*.md, so the main session is not
affected. Matches programs by name in each command the line runs, as shell_parse.py
finds them (behind `$(...)`, backticks, a shell's -c text, find -exec and wrappers
such as timeout, sudo, env, xargs or if), so searching for these names still works.
This is a guardrail against mistakes, not a security boundary.

`ssh` is allowed when it only reads. The remote command may hold only plain
characters (REMOTE_TEXT: no quotes, `=`, `$`, `&`, backslash, redirect or
grouping), so it reads the same in a POSIX shell, cmd and PowerShell. Each part
must be a bare program name from READ_ONLY, or one from READ_ONLY_SUB with its
subcommand first. scp and rsync stay blocked.

`make ready` (tools/agent/ready.py) is how a subagent commits, pushes and opens its PR. It passes only with the
variables in READY_VARS (or, called directly, the options in READY_OPTIONS) and no assignments in front. The hook
reads the command line only, so the git and gh calls ready.py makes as its children are not checked here; ready.py
refuses the main checkout, other branches than agent/claude/*, pushes to another name, force and any gh call
but `pr view` and `pr create`.

Variables: a `$NAME` or `${NAME}` is replaced by the value a plain `NAME=value` earlier in the same line gives it
(unquoted, the value is split into words), and the command is checked as it would run. A name counts as resolved only
when that assignment is the one place the line names it, and its value holds only SAFE_VALUE characters. Any other
expansion (a variable from the environment or an earlier call, `$(...)`, a backtick, `${NAME:-x}`, `$1`, `$_`) is
unresolved: it blocks the command when it stands in the program word or in a command the guard reads the arguments
of (EXPANSION_GUARDED, the interpreters and the blocked programs). Quoted `'$x'` and escaped `\\$x` are plain text.
An assignment inside a subshell, a branch or a pipeline counts as made.

`git -c key=value` and `--config-env` with a key that names a program to run or a file to read (GIT_RUNNING_KEY) are
blocked, and so is a line that runs git and sets one of GIT_RUNNING_ENV (in front of a command, alone or by export).

Any error inside the guard blocks the command (exit 2).
"""
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:        # loaded by path from the tests
    sys.path.insert(0, HERE)
import shell_parse  # noqa: E402
from shell_parse import SimpleCommand, base  # noqa: E402

BLOCKED_PROGRAMS = {
    "deploy_hartrailroad.sh", "sync_hart_package.sh", "redeploy_commit.sh", "flash_nano.py",
    "ship_pi.sh", "ship_win.sh", "ship_mac.sh", "gate.sh",
    "serial_to_mqtt.py", "mosquitto_pub", "scp", "rsync", "pull_ops.sh",
    "pull_roster.sh", "land.py",   # tools/agent/land.py merges a PR: the coordinator's, never a subagent's
    "triage.py",                   # tools/agent/triage.py starts Claude processes: the coordinator's too
}
BLOCKED_PREFIXES = ("run_serial_mqtt", "pi_")  # pi_*.sh in tools/hosts act on the Pi
BLOCKED_MAKE = ("deploy-layout", "deploy-all", "deploy-site", "redeploy", "ops-pull", "roster-pull", "sts-pull",
                "mqtt-clean", "land", "triage")
BLOCKED_GIT = {"commit", "push", "pull", "merge", "rebase", "reset", "stash", "switch", "checkout", "restore",
               "clean", "cherry-pick", "revert", "am", "apply", "rm", "mv", "add", "fetch"}
GIT_WRITING = {"branch": {"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy", "-f", "--force"},
               "worktree": {"add", "remove", "move", "prune"}, "tag": {"-d", "--delete", "-a", "-s", "-f"},
               "submodule": {"update", "add", "deinit", "sync"}}
GH_WRITING = {"merge", "create", "close", "edit", "comment", "delete", "review", "reopen", "ready", "lock",
              "unlock", "rerun", "cancel", "run", "upload", "transfer", "archive", "fork", "sync"}
# make ready (tools/agent/ready.py): the one way a subagent commits, pushes and opens a PR. The guard sees only this
# command line; the git and gh calls the script makes are child processes it never sees, so ready.py holds their rules.
READY_SCRIPT = "tools/agent/ready.py"
READY_VARS = {"FILES", "MSG", "TITLE", "BODY", "BODY_FILE", "BRANCH"}
# make expands $(...) and ${...} (a $(shell ...) among them) in a command-line value before ready.py starts, where
# this hook never sees it; the Makefile reads the values with $(value V), and a value holding one is refused here too.
MAKE_EXPANSION = re.compile(r"\$[({]|`|\n")
READY_OPTIONS = {"--files", "--msg", "--title", "--body", "--body-file", "--branch", "-h", "--help"}
# git config keys whose value is a program git runs or another config file to read; matched on the lower-cased key.
GIT_RUNNING_KEY = re.compile(
    r"core\.(fsmonitor|pager|sshcommand|editor|hookspath|askpass|gitproxy)|diff\.external|diff\..+\.(textconv|command)"
    r"|filter\..+\.(clean|smudge|process)|alias\..+|credential\.(.+\.)?helper|sequence\.editor|pager\..+"
    r"|gpg\.(.+\.)?program|merge\..+\.driver|interactive\.difffilter|include\.path|includeif\..+\.path", re.S)
GIT_RUNNING_ENV = re.compile(r"GIT_CONFIG.*|GIT_(PAGER|EDITOR|SEQUENCE_EDITOR|SSH|SSH_COMMAND|EXTERNAL_DIFF|ASKPASS"
                             r"|EXEC_PATH|DIR|WORK_TREE)|PAGER|EDITOR|VISUAL")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
SHELLS = shell_parse.SHELLS
INTERPRETER = re.compile(r"(ba|z|da|k)?sh|fish|python[\d.]*|node|perl|ruby")
# Local redirects that only send output to a descriptor or nowhere; removed outside quotes.
HARMLESS_REDIRECT = re.compile(r"(?<=\s)\d?>&\d(?=\s|$|[;|&])|(?<=\s)\d?>\s*/dev/null(?=\s|$|[;|&])")
FOLLOW = re.compile(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*|--follow.*|--retry")

# Variables (see the module text). The marks come from shell_parse.simple_commands(marked=True).
DOLLARS = "$" + shell_parse.QUOTED_DOLLAR
EXPANSION = re.compile(r"(?P<sigil>[" + DOLLARS + r"])(?:\{(?P<brace>[^}]*)\}|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
                       r"|[0-9@*#?!-]|[" + DOLLARS + "])")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SAFE_VALUE = re.compile(r"[A-Za-z0-9_./,:=@%+~ \t-]*")
SETS_VARIABLES = {"export", "declare", "typeset", "local", "readonly"}
EXPANSION_GUARDED = {"git", "gh", "make", "ssh", "scp", "rsync", "source", "."}
REMOTE_TEXT = re.compile(r"[A-Za-z0-9_./~:,@+* \t;|-]+")
# Programs a subagent may run on a layout host. None of them can write a file or run another program.
READ_ONLY = {
    "cat", "head", "tail", "ls", "grep", "egrep", "fgrep", "stat", "wc", "cut",
    "sha256sum", "shasum", "md5sum", "cmp", "ps", "pgrep", "uptime", "df", "du", "free",
    "uname", "whoami", "id", "readlink", "realpath", "test", "true", "echo", "journalctl", "find",
    "type", "dir", "Get-Content", "Get-ChildItem", "Get-FileHash", "Get-Process",
}
# Programs that stay read-only only when one of these subcommands is their first argument.
READ_ONLY_SUB = {
    "systemctl": {"status", "is-active", "is-enabled", "list-units", "show"},
    "docker": {"ps", "logs", "inspect", "images"},
    "git": {"log", "show", "rev-parse"},  # not status: it can rewrite the index
}
# Options that make an allowed program write or run something (matched as a prefix). git's are checked by git_runs.
WRITING_OPTIONS = {
    "find": ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"),
    "journalctl": ("--vacuum", "--rotate", "--flush", "--setup-keys", "--update-catalog"),
}
# Reading git subcommands, here and over ssh, and the long options that make them write a file (--output) or run a
# program (-O / --open-files-in-pager, --ext-diff, --textconv, --exec-path). git takes a unique abbreviation of a
# long option, so a word that is the start of one of these (4 letters or more, --text excepted) counts too.
GIT_READING = {"show", "grep", "log", "diff", "rev-parse"}
GIT_RUNNING_LONG = ("output", "open-files-in-pager", "ext-diff", "textconv", "exec-path")
GIT_LONG_ALLOWED = {"text"}  # git grep/diff --text: an option of its own, not --textconv cut short
# ssh options: flags without a value, options with a value, and the -o keys allowed.
SSH_FLAGS = set("46qTnCv")
SSH_VALUE_OPTIONS = {"-p", "-l"}
SSH_O_KEYS = {"connecttimeout", "batchmode", "connectionattempts", "serveraliveinterval",
              "serveralivecountmax", "port", "user", "loglevel", "stricthostkeychecking"}


def git_subcommand(args: list[str]) -> str:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    return args[i] if i < len(args) else ""


def git_runs(args: list[str]) -> str:
    """For a reading git subcommand (GIT_READING), the first word of its arguments, global options included, that
    writes a file or runs a program, else ''. git grep takes bundled short options (`-iOsh`), so for grep any
    single-dash word holding O counts; for the others a word starting with -O."""
    sub = git_subcommand(args)
    if sub not in GIT_READING:
        return ""
    for word in args:
        if word == "--":
            break
        if word.startswith("--"):
            name = word[2:].split("=", 1)[0]
            if any(name.startswith(opt) or (len(name) >= 4 and name not in GIT_LONG_ALLOWED and opt.startswith(name))
                   for opt in GIT_RUNNING_LONG):
                return word
        elif word.startswith("-O") or (sub == "grep" and word.startswith("-") and "O" in word):
            return word
    return ""


def git_config_runs(args: list[str]) -> str:
    """The `-c key=value` or `--config-env` among git's global options whose key runs a program, else ''."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opt = args[i]
        if opt in ("-c", "--config-env") and i + 1 < len(args):
            setting = args[i + 1]
        elif opt.startswith("--config-env="):
            setting = opt.split("=", 1)[1]
        else:
            setting = ""
        if GIT_RUNNING_KEY.fullmatch(setting.split("=", 1)[0].strip().lower()):
            return f"{opt} {setting}" if opt in ("-c", "--config-env") else opt
        i += 2 if opt in GIT_VALUE_OPTIONS else 1
    return ""


def blocked_name(word: str) -> bool:
    name = base(word)
    return name in BLOCKED_PROGRAMS or name.startswith(BLOCKED_PREFIXES)


def ready_call(program: str, args: list[str]) -> bool | None:
    """For `make ready ...` or `python3 tools/agent/ready.py ...`: True when allowed, False when it adds anything
    beyond READY_VARS or READY_OPTIONS (another target, a make flag, an option ready.py lacks). None for any other
    command."""
    if program == "make" and "ready" in args:
        rest = [a for a in args if a != "ready"]
        return args.count("ready") == 1 and all(a.split("=", 1)[0] in READY_VARS and "=" in a
                                                and not MAKE_EXPANSION.search(a.split("=", 1)[1]) for a in rest)
    if INTERPRETER.fullmatch(program) and program not in SHELLS and args[:1] and \
            os.path.normpath(args[0]) == READY_SCRIPT:
        return all(a.split("=", 1)[0] in READY_OPTIONS for a in args[1:] if a.startswith("-"))
    return None


def blocked_local(program: str, args: list[str]) -> bool:
    if blocked_name(program):
        return True
    if INTERPRETER.fullmatch(program) and any(blocked_name(a) for a in args):
        return True
    if program == "make" and any(a.startswith(BLOCKED_MAKE) for a in args):
        return True
    if program == "gh":
        if args[:1] == ["api"]:
            return any(a in ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input")
                       or a.startswith(("-X", "--method=")) for a in args)
        return any(a in GH_WRITING for a in args[:3])
    if program != "git":
        return False
    if git_config_runs(args):
        return True
    sub = git_subcommand(args)
    rest = args[args.index(sub) + 1:] if sub in args else []
    if git_runs(args):
        return True
    return sub in BLOCKED_GIT or bool(set(rest) & GIT_WRITING.get(sub, set()))


def remote_command(args: list[str]) -> tuple[str, str]:
    """From ssh's arguments, return (remote command, problem)."""
    args = list(args)
    while args and args[0].startswith("-"):
        opt = args.pop(0)
        if opt in SSH_VALUE_OPTIONS or opt == "-o":
            if not args:
                return "", f"{opt} needs a value"
            value = args.pop(0)
            key = (value.split("=", 1)[0].split() or [""])[0].lower()
            if opt == "-o" and key not in SSH_O_KEYS:
                return "", f"-o {value}"
        elif opt[:2] in SSH_VALUE_OPTIONS:  # -p2222
            continue
        elif not set(opt[1:]) <= SSH_FLAGS:
            return "", f"option {opt}"
    if len(args) < 2:
        return "", "no remote command"
    return " ".join(args[1:]), ""


def read_only_problem(remote: str) -> str:
    """'' when every command in the remote line only reads, else what is wrong."""
    if not REMOTE_TEXT.fullmatch(remote):
        return "only letters, digits, spaces and / . _ - ~ : , @ + * ; | are allowed"
    for part in re.split(r"[;|]", remote):
        words = part.split()
        if not words:
            continue
        program, args = words[0], words[1:]
        if program in READ_ONLY_SUB:
            rest = args[2:] if program == "git" and args[:1] == ["-C"] else args
            if not rest or rest[0] not in READ_ONLY_SUB[program]:
                return f"{program} {' '.join(rest[:1])}".strip()
        elif program not in READ_ONLY:
            return program
        if program in ("tail", "journalctl", "docker") and any(FOLLOW.fullmatch(w) for w in args):
            return f"{program} following output"
        if program == "git" and git_runs(args):
            return f"git {git_runs(args)}"
        for opt in WRITING_OPTIONS.get(program, ()):
            if any(w == opt or w.startswith(opt) for w in args):
                return f"{program} {opt}"
    return ""


def set_here(cmd: SimpleCommand) -> list[tuple[str, str]]:
    """The (name, value) pairs a command sets for the rest of the line: a command of assignments only, or
    `export NAME=value` and its kin. A bare `export NAME` gives NUL, a value that never resolves."""
    if not cmd.words:
        return list(cmd.assigned.items())
    if cmd.words[0] not in SETS_VARIABLES:
        return []
    return [(w.split("=", 1)[0], w.split("=", 1)[1] if "=" in w else "\0") for w in cmd.words[1:]
            if NAME.match(w)]


def line_variables(command: str, parsed: list[SimpleCommand]) -> dict[str, str]:
    """The variables the line sets once, by a plain assignment, and names nowhere else, as their values; each
    value is resolved against those set before it."""
    found: dict[str, str] = {}
    times: dict[str, int] = {}
    for cmd in parsed:
        for name, value in set_here(cmd):
            times[name] = times.get(name, 0) + 1
            words, unresolved = expand_word(value, found, split=False)
            if unresolved or not SAFE_VALUE.fullmatch(words[0]):
                found.pop(name, None)
            else:
                found[name] = words[0]
    plain = command.translate(shell_parse.UNMARK)
    return {name: value for name, value in found.items() if times[name] == 1 and name != "_"
            and len(re.findall(r"(?<![\w${])" + name + r"(?!\w)", plain)) == 1}


def expand_word(word: str, variables: dict[str, str], split: bool = True) -> tuple[list[str], list[str]]:
    """A marked word with the `variables` put in: (the words it gives, unmarked; the expansions left unresolved).
    An unquoted expansion splits the word at spaces, as the shell does."""
    unresolved: list[str] = []
    splits = False

    def put(match: re.Match[str]) -> str:
        nonlocal splits
        name = match["name"] or match["brace"]
        if name is not None and NAME.fullmatch(name) and name in variables:
            splits = splits or match["sigil"] == "$"
            return variables[name]
        unresolved.append(match[0].translate(shell_parse.UNMARK))
        return match[0]
    out = EXPANSION.sub(put, word)
    if "$(" in out or "`" in out:
        unresolved.append("$(...)" if "$(" in out else "`...`")
    out = out.translate(shell_parse.UNMARK)
    return (out.split() if split and splits else [out]), unresolved


def expanded(cmd: SimpleCommand, variables: dict[str, str]) -> tuple[SimpleCommand, str]:
    """The command with the line's variables put in, and '' or why it is blocked: an unresolved expansion in its
    program word, or in a command whose arguments the guard reads."""
    words: list[str] = []
    unresolved: list[str] = []
    for i, word in enumerate(cmd.words):
        got, left = expand_word(word, variables)
        if left and i == 0:
            if "/" not in word or re.search(r"[$`()" + shell_parse.QUOTED_DOLLAR + "]", word.rsplit("/", 1)[1]):
                return cmd, f"a program name the guard cannot resolve ({left[0]}); write the command out"
            left = []                       # only the folder is unknown, as in $(git rev-parse --show-toplevel)/x.sh
        words += got
        unresolved += left
    assigned = {}
    for name, value in cmd.assigned.items():
        got, left = expand_word(value, variables, split=False)
        assigned[name] = got[0]
        unresolved += left
    done = SimpleCommand(tuple(words), assigned, cmd.stdin, cmd.from_input)
    program = base(words[0]) if words else ""
    if unresolved and (program in EXPANSION_GUARDED or INTERPRETER.fullmatch(program) or blocked_name(program)):
        return done, (f"{unresolved[0]} is a value the guard cannot resolve in a {program} command (set it with "
                      f"NAME=value earlier in the same line, or write it out): {shlex.join(words)}")
    return done, ""


def check_command(cmd: SimpleCommand) -> str:
    """'' when one command (shell_parse.py has removed its wrappers) is allowed, else why not."""
    if not cmd.words:
        return ""
    words = list(cmd.words)
    program, args = base(words[0]), words[1:]
    allowed = ready_call(program, args)
    if allowed is not None:
        return "" if allowed and not cmd.assigned else f"make ready takes only {sorted(READY_VARS)}: {shlex.join(words)}"
    if INTERPRETER.fullmatch(program) and program not in SHELLS:  # inline code: refuse it if it names what acts
        code = " ".join(args)
        if re.search(r"\bssh\b|subprocess|os\.(system|popen|exec|spawn)|\bsystem\s*\(|\bexec\s*\(|"
                     r"git\s+(" + "|".join(sorted(BLOCKED_GIT)) + r")\b|make\s+(deploy|redeploy)|"
                     + r"(?<![\w.-])(" + "|".join(map(re.escape, sorted(BLOCKED_PROGRAMS))) + ")", code):
            return f"{program} code that runs a blocked command"
    if program == "ssh":
        remote, wrong = remote_command(args)
        wrong = wrong or read_only_problem(remote)
        return f"ssh is for read-only commands only ({wrong}): {shlex.join(words)}" if wrong else ""
    return shlex.join(words) if blocked_local(program, args) else ""


def strip_harmless_redirects(command: str) -> str:
    """Remove 2>&1 and >/dev/null where they stand outside quotes (they are local redirects)."""
    quoted, quote = [], None
    for ch in command:
        if quote:
            quote = None if ch == quote else quote
            quoted.append(True)
        else:
            quote = ch if ch in "'\"" else None
            quoted.append(bool(quote))
    kept, last = [], 0
    for match in HARMLESS_REDIRECT.finditer(command):
        if not any(quoted[match.start():match.end()]):
            kept.append(command[last:match.start()])
            last = match.end()
    kept.append(command[last:])
    return " ".join(kept)


def problem(command: str) -> str:
    """'' when a subagent may run `command`, else the message saying why not. A line shell_parse.py cannot
    split is read with its rough split, which ignores quotes."""
    command = strip_harmless_redirects(command)
    try:
        try:
            parsed = shell_parse.simple_commands(command, marked=True)
        except shell_parse.TooDeep:
            raise
        except shell_parse.ParseError:
            parsed = shell_parse.rough_commands(command)
    except shell_parse.TooDeep:
        return "nested shells"
    variables = line_variables(command, parsed)
    runs_git, git_env = False, ""
    for cmd in parsed:
        cmd, found = expanded(cmd, variables)
        found = found or check_command(cmd)
        if found:
            return found
        runs_git = runs_git or bool(cmd.words) and base(cmd.words[0]) == "git"
        names = list(cmd.assigned) + [name for name, _value in set_here(cmd)]
        git_env = git_env or next((n for n in names if GIT_RUNNING_ENV.fullmatch(n)), "")
    if runs_git and git_env:
        return f"{git_env} set in a line that runs git (git reads a program or config from it)"
    return ""


def main() -> int:
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
        found = problem(command)
    except Exception as exc:  # a broken guard must block, not wave the command through
        found = f"the guard failed ({exc!r})"
    if found:
        print(f"Blocked for subagents: {found}. Report it to the main session instead.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
