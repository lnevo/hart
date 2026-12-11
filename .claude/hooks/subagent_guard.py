#!/usr/bin/env python3
"""Block subagent shell commands that publish, touch hosts, or act on the railroad.

Runs as a PreToolUse hook from .claude/agents/*.md, so the main session is not affected. Matches programs by name
in each command the line runs, as shell_parse.py finds them (behind `$(...)`, backticks, a shell's -c text, find
-exec and wrappers such as timeout, sudo, env, xargs or if), so searching for these names still works.
This is a guardrail against mistakes, not a security boundary.

`ssh` is allowed when it only reads. The remote command may hold only plain characters (REMOTE_TEXT: no quotes, `=`,
`$`, `&`, backslash, redirect or grouping), so it reads the same in a POSIX shell, cmd and PowerShell. Each part must
be a bare program name from READ_ONLY, or one from READ_ONLY_SUB with its subcommand first. scp and rsync stay blocked.

`make ready` (factory/agent/ready.py) is how a subagent commits, pushes and opens its PR. It passes only with the
variables in READY_VARS (or the options in READY_OPTIONS), redirects and no assignments in front. The hook
reads the command line only, so the git and gh calls ready.py makes as its children are not checked here; ready.py
refuses the main checkout, other branches than agent/claude/*, pushes to another name, force and any gh call
but `pr view`, `pr create` and `pr edit <its branch's PR> --body-file` (an update to its description after review fixes).
A subagent's own `gh pr edit` stays blocked (GH_WRITING).

`make sync-main` (factory/agent/sync_main.py) is how a subagent merges origin/main into its own worktree's branch: only
as `make sync-main` with CONTINUE=1 or ABORT=1 at most, or the script with `--continue`, `--abort` or `--help`, nothing
in front. sync_main.py refuses main and the main checkout; its git calls are fetch, merge origin/main, add or rm --cached
of the conflicted paths, commit and merge --abort; it never pushes. An edit payload goes to subagent_edit.py.

An interpreter's code is read for what acts (INLINE_ACTS): its arguments and the heredoc bodies it reads on stdin.

Variables are not resolved. An expansion (`$NAME`, `${...}`, `$(...)`, a backtick, `$'...'` with an escape) blocks
only where it decides what runs: the program word (an interpreter's or `source`'s script counts), git's subcommand
(and any word of a git subcommand in GIT_WRITING), gh's first two words and make's targets; in make an unquoted one
blocks anywhere, since its value may split into another target. Elsewhere it passes: `git log $REF`.

`git -c key=value` and `--config-env` pass only with a key in GIT_SAFE_KEY; any other key may name a program to
run or a file to read. A line that sets one of GIT_RUNNING_ENV (in front of a command, by export or as a `for`
name) and runs git, gh, make or ready.py is blocked. Any error inside the guard blocks the command (exit 2).
"""

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from the tests
import shell_parse  # noqa: E402
import subagent_allow  # noqa: E402
import subagent_edit  # noqa: E402
from subagent_git import (  # noqa: E402
    BLOCKED_GIT,
    GIT_WRITING,
    gh_api_spelled,
    gh_problem,
    gh_words,
    gh_write_hint,
    git_problem,
    git_runs,
    git_subcommand,
    git_subcommand_at,
    git_write_hint,
)
from block_log import Guard, Rule, refuse  # noqa: E402
from shell_parse import SimpleCommand, base  # noqa: E402

BLOCKED_PROGRAMS = {
    "deploy_hartrailroad.sh",
    "sync_hart_package.sh",
    "redeploy_commit.sh",
    "flash_nano.py",
    "ship_pi.sh",
    "ship_win.sh",
    "ship_mac.sh",
    "gate.sh",
    "serial_to_mqtt.py",
    "mosquitto_pub",
    "scp",
    "rsync",
    "pull_ops.sh",
    "pull_roster.sh",
    "land.py",  # factory/agent/land.py merges a PR: the lead's, never a subagent's
}
BLOCKED_PROGRAMS |= {"takeover_ship.py", "lanes.py takeover"}  # why: they run land.py; "name operand" (P-L46)
BLOCKED_PROGRAMS |= {"takeover_resync.py"}  # why: it merges and pushes outside make ready (S-L2)
BLOCKED_PROGRAMS |= {"worktrees.py remove"}  # why: make wt-rm's script removes any named worktree, others' too
BLOCKED_PREFIXES = ("run_serial_mqtt", "pi_")  # pi_*.sh in tools/hosts act on the Pi
BLOCKED_MAKE = (
    "deploy-layout",
    "deploy-all",
    "deploy-site",
    "redeploy",
    "ops-pull",
    "roster-pull",
    "sts-pull",
    "mqtt-clean",
    "land",
    "takeover",
    "wt-rm",
)
# why: W5 of ADR-044 moved tools/agent to factory/agent; a worktree from before the move runs its scripts from tools/
AGENT_DIRS = ("factory/agent/", "tools/agent/")
READY_SCRIPTS = tuple(d + "ready.py" for d in AGENT_DIRS)
READY_VARS = {
    "FILES",
    "MSG",
    "MSG_FILE",
    "TITLE",
    "BODY",
    "BODY_FILE",
    "BRANCH",
    "TOPIC",
    "REMOTE",
    "REPLACE_BODY",
    "NEW_PR",
    "PR",
    "BG",
    "ETA",
}
MAKE_EXPANSION = re.compile(r"\$[({]")
READY_OPTIONS = {
    "--files",
    "--msg",
    "--msg-file",
    "--title",
    "--body",
    "--body-file",
    "--branch",
    "--topic",
    "--remote",
    "--replace-body",
    "--new-pr",
    "--pr",
    "--eta",
    "-h",
    "--help",
}
# why: make ready BG=1 runs ready.py through bgjob.py, so its line is read as ready's
BGJOB_SCRIPTS = tuple(d + "bgjob.py" for d in AGENT_DIRS)
PANELS = {"--check", "--full"}
BG_FORMS = {("wait", "ready"): set(), ("wait", "panels"): set(), ("start", "panels"): PANELS, ("run", "panels"): PANELS}
SYNC_SCRIPTS = tuple(d + "sync_main.py" for d in AGENT_DIRS)
SYNC_VARS = {"CONTINUE=1", "ABORT=1"}
SYNC_OPTIONS = {"--continue", "--abort", "-h", "--help"}
SYNC_PR = re.compile(r"PR=[1-9][0-9]{0,6}")  # why: a fix agent continues PR N (lane workflow)
GIT_RUNNING_ENV = re.compile(
    r"GIT_CONFIG.*|GIT_(PAGER|EDITOR|SEQUENCE_EDITOR|SSH|SSH_COMMAND|EXTERNAL_DIFF|ASKPASS"
    r"|EXEC_PATH|DIR|WORK_TREE|PROXY_COMMAND|TEMPLATE_DIR)|PAGER|EDITOR|VISUAL|HOME"
    r"|XDG_CONFIG_HOME|PATH|LD_PRELOAD|LD_LIBRARY_PATH|DYLD_.*|SSH_ASKPASS",
    re.S,
)
RUNS_GIT = {"git", "gh", "make"}
SHELLS = shell_parse.SHELLS
INTERPRETER = re.compile(r"(ba|z|da|k)?sh|fish|python[\d.]*|node|perl|ruby")
HARMLESS_REDIRECT = re.compile(r"(?<=\s)\d?>&\d(?=\s|$|[;|&])|(?<=\s)\d?>\s*/dev/null(?=\s|$|[;|&])")
FOLLOW = re.compile(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*|--follow.*|--retry")
EXPANDS = re.compile("[$" + shell_parse.QUOTED_DOLLAR + r"][A-Za-z_{(0-9@*#?!$=~^+-]|`")
SPLITS = re.compile(r"\$[A-Za-z_{(0-9@*#?!$=~^+-]|`")
UNSEEN = re.compile("[$`()" + shell_parse.QUOTED_DOLLAR + shell_parse.ANSI_C + "]")
SOURCES = {"source", "."}
REMOTE_TEXT = re.compile(r"[A-Za-z0-9_./~:,@+* \t;|-]+")
# Programs a subagent may run on a layout host. None of them can write a file or run another program.
READ_ONLY = {
    "cat",
    "head",
    "tail",
    "ls",
    "grep",
    "egrep",
    "fgrep",
    "stat",
    "wc",
    "cut",
    "sha256sum",
    "shasum",
    "md5sum",
    "cmp",
    "ps",
    "pgrep",
    "uptime",
    "df",
    "du",
    "free",
    "uname",
    "whoami",
    "id",
    "readlink",
    "realpath",
    "test",
    "true",
    "echo",
    "journalctl",
    "find",
    "type",
    "dir",
    "Get-Content",
    "Get-ChildItem",
    "Get-FileHash",
    "Get-Process",
}
# Programs that stay read-only only when one of these subcommands is their first argument.
READ_ONLY_SUB = {
    "systemctl": {"status", "is-active", "is-enabled", "list-units", "show"},
    "docker": {"ps", "logs", "inspect", "images"},
    "git": {"log", "show", "rev-parse"},  # not status: it can rewrite the index
}
WRITING_OPTIONS = {
    "find": ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fls"),
    "journalctl": ("--vacuum", "--rotate", "--flush", "--setup-keys", "--update-catalog"),
}
SSH_FLAGS = set("46qTnCv")
SSH_VALUE_OPTIONS = {"-p", "-l"}
SSH_O_KEYS = {
    "connecttimeout",
    "batchmode",
    "connectionattempts",
    "serveraliveinterval",
    "serveralivecountmax",
    "port",
    "user",
    "loglevel",
    "stricthostkeychecking",
}
INLINE_ACTS = re.compile(
    r"\bssh\b|subprocess|os\.(system|popen|exec|spawn)|\bsystem\s*\(|\bexec\s*\(|"
    r"git\s+("
    + "|".join(sorted(BLOCKED_GIT))
    + r")\b|make\s+(deploy|redeploy)|"
    + r"(?<![\w.-])("
    + "|".join(map(re.escape, sorted(BLOCKED_PROGRAMS)))
    + ")"
)
INTERPRETER_VALUES = {
    "python": frozenset({"-W", "-X", "--check-hash-based-pycs"}),
    "node": frozenset({"-r", "--require", "--import"}),
    "perl": frozenset({"-I"}),
    "ruby": frozenset({"-I", "-r", "-E", "-C"}),
}
PYTHON_LONG_FLAGS = frozenset({"--", "--help", "--help-all", "--help-env", "--help-xoptions", "--version"})
# why: perl -lI lib $s runs $s (-l takes digits only, then -I takes lib); a regex is what a letter takes before its cluster goes on
CLUSTERS = {
    "python": {**dict.fromkeys("cmVh", "code"), **dict.fromkeys("WX", "next")},
    "node": {**dict.fromkeys("ceph", "code"), "r": "next"},
    "perl": {
        **dict.fromkeys("eEVh", "code"),
        "I": "next",
        **dict.fromkeys(["i", "M", "m", "x", "C", "F", "-", "tab"], "rest"),
        **{"l": "0[0-7]{0,3}|[0-7]{0,3}", "0": "x.+|[0-7]{0,3}", "d": "[:=].*|", "D": r"\w*", "space": r"\x20*-|.*"},
    },
    "ruby": {
        **dict.fromkeys("eh", "code"),
        **dict.fromkeys("IrECX", "next"),
        **dict.fromkeys("xiF-", "rest"),
        **{"0": "[0-7]{0,3}", "T": "[0-7]{0,2}", "W": ":.*|[0-7]?", "K": "."},
    },
}
INTERPRETER_CODE = {"--eval", "--print", "--version", "--help", "--test", "--check"}
READY = 'make ready TITLE="<title>" BODY_FILE=<file>'
TO_MAIN = "report it to the main session, which runs it"
UNRESOLVED = (
    "A value from $(...), a read, or a loop over a glob or an expansion never resolves here; a literal NAME=value"
    " at the line's start does, and so does `for NAME in <plain words>` inside its own do ... done."
)
LOOKUP_FIRST = (
    "run the lookup ($(...), the glob or the read) as its own command, then paste its literal value into the next"
    " one: gh api repos/o/r/actions/jobs/123/logs; a literal id=123; ... $id passes"
)
GH_API_EXPANSION = (
    "An expansion stands in a gh api argument; the guard never resolves $(...), a glob or a read. A loop over plain"
    ' words passes: for f in a.py b.py; do gh api "r/o/contents/$f?ref=<sha>"; done. Without gh api:'
    " a PR's files: git fetch -q origin pull/N/head, then git show FETCH_HEAD:<path> (a loop over paths passes);"
    " CI logs: gh run view <run-id> --log-failed, or gh run view --job <id> --log (a loop over ids passes)."
)
RULES = {
    "make-ready-options": Rule(
        f"make ready takes only {', '.join(sorted(READY_VARS))}, output to /tmp or /dev/null, and nothing in front:"
        " no NAME=value prefix, no make -C.",
        f"{READY} run from your worktree, each word from that list: no env prefix (NAME=value in front), no -C"
        " <dir>, no other variable. A missing attribution file is the main session's to write: report it",
    ),
    "make-sync-main-options": Rule(
        "make sync-main takes CONTINUE=1 or ABORT=1 at most.",
        "make sync-main, then make sync-main CONTINUE=1 (or ABORT=1); when it asks for KEEP=<path>, leave the merge"
        " in progress and report the path to the session that launched you, which runs it",
    ),
    "git-write": Rule(
        "A subagent commits, pushes and merges only through make ready and make sync-main; stash, worktree,"
        " submodule, apply (except --check, --stat, --numstat, --summary) and other index writes are blocked too.",
        f"{READY} to ship; make sync-main to merge origin/main. Put back a file tracked in HEAD with git show"
        " HEAD:./<path> > <scratchpad>/x && cat <scratchpad>/x > <path> (git restore <path> also passes in your own"
        " agent-<id> worktree with no cd: each call already starts there; wiki/AGENTS_GIT.md). Read a PR: gh pr"
        " diff N, or git fetch -q origin pull/N/head then git show FETCH_HEAD:<path>",
    ),
    "git-fetch-form": Rule(
        "git fetch passes only with -q, --prune, --tags, --no-tags or --depth N, and refspecs "
        "with no ':' and no leading '+'.",
        "git fetch origin (or git fetch --prune origin main); to read a PR: gh pr diff N or git show <ref>:<path>",
    ),
    "git-runs-program": Rule(
        "This git option or config key writes a file or runs a program.", "the same git command without that option"
    ),
    "git-environment": Rule(
        "git reads a program, config or code from this variable.", "the same command without that variable"
    ),
    "gh-write": Rule(
        "A subagent's gh only reads; merges, edits, comments and reruns are the main session's.",
        f"gh pr view N, gh pr diff N or gh run view ID to read; for a comment, merge or rerun, {TO_MAIN}",
    ),
    "make-target": Rule(
        "This make target deploys, merges, pulls from a host, publishes to the broker or removes a worktree.", TO_MAIN
    ),
    "host-program": Rule("This program deploys, publishes, reaches a host, merges or removes a worktree.", TO_MAIN),
    "ssh-not-read-only": Rule(
        "ssh runs only plain read-only commands from the guard's READ_ONLY list.",
        "ssh <host> tail -n 50 <file> (one read-only command, no quotes or $)",
    ),
    "interpreter-code": Rule(
        "The interpreter's code names a command that acts (ssh, subprocess, exec(, a git write, a deploy). The whole"
        " text is read, strings included, so a word that is only in text the script writes into a file matches too.",
        f"to edit a file, use the Edit or Write tool on that file, not an interpreter script; run the read-only part"
        f" as its own shell command; for a script that must act, {TO_MAIN}",
    ),
    "stdin-code": Rule(
        "The shell or interpreter reads code from a pipe, file or stdin the guard cannot see.",
        "the code written in the line: a heredoc, -c text or a script path",
    ),
    "hash-program": Rule("hash gives a program a name the guard cannot follow.", "call the program by its name"),
    "expansion-program": Rule(
        f"An expansion decides which program or script runs. {UNRESOLVED}",
        "name the program and script on each line, or loop over plain words: for s in a b; do python3"
        " factory/audit/$s.py; done passes, a list from $(ls) or *.py does not; tests in a loop: python3 -m"
        " unittest -q $t passes (the module, unittest, is written out; an expanded module is blocked), or name"
        " every file in one python3 -m unittest call."
        " Short options, -X or -W with its value, and long options written with = before -m (python3 -u -m"
        " unittest, python3 -X dev -m unittest) change nothing: the module word after -m is the one read. An"
        " expansion among a written-out runner's arguments passes"
        f" (python3 -m unittest $t, pytest $f): the runner's name decides what runs; {LOOKUP_FIRST}",
    ),
    "expansion-subcommand": Rule(
        f"An expansion decides the git, gh or make subcommand, or a gh api argument. {UNRESOLVED}",
        f"{LOOKUP_FIRST}; git log $REF passes, git $SUB does not; in gh api, set Q='<filter or query>' "
        'at the line\'s start, then --jq "$Q" or (graphql) -f query="$Q"',
    ),
    "make-split": Rule(
        "An unquoted expansion in make may split into another target.",
        'the value in double quotes: make ready FILES="$f"',
    ),
    "nested-shells": Rule(
        "The line nests shells or substitutions deeper than the guard reads.",
        "the same commands one level deep, one per line",
    ),
    "guard-error": Rule("The guard failed on this line.", "report the command and this message to the main session"),
}
GUARD = Guard("subagent_guard", {**RULES, **subagent_edit.RULES})
Found = tuple[str, str]


def blocked_name(word: str, args: list[str]) -> bool:
    name, first = base(word), next((w for w in shell_parse.operands(args)[0] if not w.startswith("-")), "")
    return name in BLOCKED_PROGRAMS or f"{name} {first}" in BLOCKED_PROGRAMS or name.startswith(BLOCKED_PREFIXES)


READY_LOG_TARGET = re.compile(r"/dev/null|&[12]|/(private/)?tmp/[^\s]*")


def ready_redirects_safe(args: list[str]) -> bool:
    words = list(args)
    while words:
        redirect = shell_parse.REDIRECT.fullmatch(words.pop(0))
        if redirect is None or redirect.group(1).startswith("<"):
            continue
        target = redirect.group(2) or (words.pop(0) if words else "")
        if not READY_LOG_TARGET.fullmatch(target):
            return False
    return True


def ready_call(program: str, args: list[str]) -> bool | None:
    """For `make ready ...` or `python3 factory/agent/ready.py ...`: True when allowed, False when it adds anything
    beyond READY_VARS or READY_OPTIONS (another target, a make flag, an option ready.py lacks). None for any other
    command."""
    words = shell_parse.operands(args)[0]
    if program == "make" and "ready" in words:
        rest = [a for a in words if a != "ready"]
        return (
            ready_redirects_safe(args)
            and words.count("ready") == 1
            and all(
                a.split("=", 1)[0] in READY_VARS and "=" in a and not MAKE_EXPANSION.search(a.split("=", 1)[1])
                for a in rest
            )
        )
    interpreted = words[:1] and INTERPRETER.fullmatch(program) and program not in SHELLS
    script, action, job = os.path.normpath(words[0]) if interpreted else "", *(words[1:3] + ["", ""])[:2]
    if script in READY_SCRIPTS or (script in BGJOB_SCRIPTS and (action, job) == ("start", "ready")):
        opts = words[1:] if script in READY_SCRIPTS else words[3:]
        return ready_redirects_safe(args) and all(
            a.split("=", 1)[0] in READY_OPTIONS for a in opts if a.startswith("-")
        )
    if script in BGJOB_SCRIPTS:
        form = BG_FORMS.get((action, job)) if len(words) >= 3 else None
        return ready_redirects_safe(args) and form is not None and set(words[3:]) <= form
    return None


def sync_call(program: str, args: list[str]) -> bool | None:
    """For `make sync-main ...` or `python3 factory/agent/sync_main.py ...`: True when it is one of the allowed forms
    (SYNC_VARS or SYNC_OPTIONS, one at most), False when it adds anything else. None for any other command."""
    if program == "make" and "sync-main" in args:
        rest = [a for a in args if a != "sync-main"]
        prs = [a for a in rest if SYNC_PR.fullmatch(a)]
        others = [a for a in rest if a not in prs]
        return (
            args.count("sync-main") == 1
            and len(prs) <= 1
            and len(others) <= (0 if prs else 1)
            and all(a in SYNC_VARS for a in others)
        )
    if (
        INTERPRETER.fullmatch(program)
        and program not in SHELLS
        and args[:1]
        and os.path.normpath(args[0]) in SYNC_SCRIPTS
    ):
        rest = args[1:]
        if len(rest) == 2 and rest[0] == "--pr" and SYNC_PR.fullmatch(f"PR={rest[1]}"):
            return True
        return len(rest) <= 1 and all(a in SYNC_OPTIONS for a in rest)
    return None


def blocked_local(program: str, args: list[str]) -> str:
    if blocked_name(program, args) or (INTERPRETER.fullmatch(program) and runs_blocked_script(program, args)):
        return "host-program"
    if program == "make" and any(a.startswith(BLOCKED_MAKE) for a in args):
        return "make-target"
    if program == "gh":
        return gh_problem(args)
    return git_problem(args) if program == "git" else ""


def runs_blocked_script(program: str, args: list[str]) -> bool:
    ops = shell_parse.operands(args)[0]
    script = script_index(program, ops) if program not in SHELLS else (0 if ops else None)
    return script is not None and script >= 0 and blocked_name(ops[script], ops[script + 1 :])


def ssh_target_index(args: list[str]) -> int:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in SSH_VALUE_OPTIONS or args[i] == "-o" else 1
    return i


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
        elif opt[:2] in SSH_VALUE_OPTIONS:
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
        found = remote_part_problem(words[0], words[1:]) if words else ""
        if found:
            return found
    return ""


def remote_part_problem(program: str, args: list[str]) -> str:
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


def cluster(word: str, name: str) -> tuple[str, int]:
    spec, at = CLUSTERS.get(name, {}), 1
    while at < len(word) and not word.startswith("--"):
        letter = word[at] if not word[at].isspace() else "space" if word[at] == " " else "tab"
        how = spec.get(letter, "")
        if how == "code" or (how == "next" and at == len(word) - 1):
            return how, at
        if how in ("next", "rest"):
            break
        match = re.match(how, word[at + 1 :]) if how else None
        at += 1 + (len(match.group()) if match else 0)
    return "", 0


def script_index(program: str, args: list[str]) -> int | None:
    name = program.rstrip("0123456789.")
    values = INTERPRETER_VALUES.get(name, frozenset())
    i = 0
    while i < len(args):
        word = args[i]
        if word in shell_parse.STDIN_PATHS:
            return None
        if not word.startswith("-"):
            return i
        kind = cluster(word, name)[0]
        if word in INTERPRETER_CODE or kind == "code":
            return -1
        i += 2 if word in values or kind == "next" else 1
    return None


def reads_stdin(program: str, args: list[str]) -> bool:
    """For an interpreter other than a shell: True when its arguments name no script, no module and no code, so
    it runs what it reads on stdin (`python3 -u -`, `python3 -W ignore`, `perl -I lib`)."""
    return script_index(program, shell_parse.operands(args)[0]) is None


def inline_code(args: list[str], stdin: str) -> str:
    code = [stdin, *shell_parse.operands(args)[1]]
    for i, word in enumerate(args):
        if word in INTERPRETER_CODE or re.fullmatch(r"-[A-Za-z]*[ceE]", word):
            code += args[i + 1 : i + 2]
        elif re.fullmatch(r"-[ceE].+", word):
            code.append(word[2:])
    return " ".join(code)


def expands(word: str) -> bool:
    return bool(EXPANDS.search(word)) or (shell_parse.ANSI_C in word and "\\" in word)


def plain(word: str) -> str:
    return word.replace(shell_parse.ANSI_C, "").translate(shell_parse.UNMARK)


def expansion_problem(marked: list[str], program: str) -> Found | None:
    if expands(marked[0]) and ("/" not in marked[0] or UNSEEN.search(marked[0].rsplit("/", 1)[1])):
        return "expansion-program", f"An expansion stands in the program word: {plain(marked[0])}."
    args, plain_args = marked[1:], [plain(w) for w in marked[1:]]
    if program == "git" and git_expands(args, plain_args):
        return "expansion-subcommand", ""
    if program == "gh" and gh_words(plain_args, 1) == ["api"] and any(map(expands, args)):
        return "expansion-subcommand", GH_API_EXPANSION
    if program == "gh" and any(expands(w) for w in gh_words(args)):
        return "expansion-subcommand", ""
    if program == "ssh" and any(expands(w) for w in args[: ssh_target_index(plain_args) + 1]):
        return "expansion-program", "An expansion stands in ssh's options or host."
    if program == "make":
        if any(SPLITS.search(w) for w in args):
            return "make-split", ""
        if any(expands(w) for w in shell_parse.operands(args)[0] if "=" not in w and not w.startswith("-")):
            return "expansion-subcommand", ""
    if program in SOURCES or (INTERPRETER.fullmatch(program) and program not in SHELLS):
        return script_expansion(program, args)
    return None


def git_expands(args: list[str], plain_args: list[str]) -> bool:
    sub, at = git_subcommand(plain_args), git_subcommand_at(plain_args)
    return bool(args[at : at + 1] and expands(args[at])) or (
        (sub in GIT_WRITING or sub == "stash") and any(map(expands, args[at:]))
    )


def script_expansion(program: str, args: list[str]) -> Found | None:
    ops = shell_parse.operands(args)[0]
    script = 0 if program in SOURCES else script_index(program, [plain(w) for w in ops])
    if script is not None and script >= 0 and ops[script : script + 1] and expands(ops[script]):
        return "expansion-program", f"An expansion names the script {program} runs: {plain(ops[script])}."
    module = module_word(program, ops)
    if module and expands(module):
        return (
            "expansion-program",
            f"An expansion names the module {program} -m runs: {plain(module)}. Write the module out after -m;"
            " an expansion may stand in its arguments.",
        )
    return None


def module_word(program: str, ops: list[str]) -> str:
    if program.rstrip("0123456789.") != "python":
        return ""
    found = module_words(ops)
    return next((w for w in found if expands(w)), found[0] if found else "")


def module_words(ops: list[str]) -> list[str]:
    values, found, todo, seen = INTERPRETER_VALUES["python"], [], [0], set()
    while todo:
        i = todo.pop()
        if i in seen or i >= len(ops) or not plain(ops[i]).startswith("-"):
            continue
        seen.add(i)
        word = plain(ops[i])
        if word.startswith("--"):
            # why: an unlisted long option may or may not take the next word as its value, so both are scanned
            known = word in values or "=" in word or word in PYTHON_LONG_FLAGS
            todo += [i + 2] if word in values else [i + 1] if known else [i + 1, i + 2]
            continue
        kind, at = cluster(word, "python")
        if kind == "code" and word[at] == "m":
            # why: an attached module (-m$x) is in the same word; the whole word is checked for an expansion
            found += [ops[i]] if len(word) > at + 1 else ops[i + 1 : i + 2]
        elif kind != "code":
            todo.append(i + (2 if kind == "next" else 1))
    return found


def check_command(marked_cmd: SimpleCommand) -> Found | None:
    if not marked_cmd.words:
        return None
    program = base(plain(marked_cmd.words[0]))
    found = expansion_problem(list(marked_cmd.words), program)
    if found:
        return found
    words = [plain(w) for w in marked_cmd.words]
    args = words[1:]
    allowed = ready_call(program, args)
    if allowed is not None:
        return None if allowed and not marked_cmd.assigned else ("make-ready-options", "")
    allowed = sync_call(program, args)
    if allowed is not None:
        return None if allowed and not marked_cmd.assigned else ("make-sync-main-options", "")
    stdin = marked_cmd.stdin.translate(shell_parse.UNMARK)
    if INTERPRETER.fullmatch(program) and program not in SHELLS and INLINE_ACTS.search(inline_code(args, stdin)):
        return "interpreter-code", ""
    if program == "ssh":
        remote, wrong = remote_command(args)
        wrong = wrong or read_only_problem(remote)
        return ("ssh-not-read-only", f"ssh is for read-only commands only ({wrong}).") if wrong else None
    script, here, redirected = shell_parse.operands(args)
    if program in SOURCES and (redirected or not script or script[0] in shell_parse.STDIN_PATHS):
        return "stdin-code", ""
    if (
        INTERPRETER.fullmatch(program)
        and not stdin.strip()
        and not here
        and (marked_cmd.input_unseen or redirected)
        and (program in SHELLS or reads_stdin(program, args))
    ):
        return "stdin-code", ""
    if program == "hash" and any((a.startswith("-") and "p" in a) or "=" in a for a in args):
        return "hash-program", ""
    rule = blocked_local(program, args)
    hint = git_write_hint(args) if rule == "git-write" else gh_write_hint(args) if rule == "gh-write" else ""
    return (rule, f"{shlex.join(words)} is blocked for subagents. {hint}".rstrip()) if rule else None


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
        if not any(quoted[match.start() : match.end()]):
            kept.append(command[last : match.start()])
            last = match.end()
    kept.append(command[last:])
    return " ".join(kept)


def git_env_names(cmd: SimpleCommand) -> list[str]:
    names = [*cmd.assigned, cmd.loop_name]
    if cmd.words and cmd.words[0] in shell_parse.SETTERS:
        names += [w.split("=", 1)[0] for w in cmd.words[1:] if shell_parse.NAME.match(w)]
    return names


def find(command: str, cwd: str = "", agent: str = "", agent_id: str = "") -> Found | None:
    command = strip_harmless_redirects(command)
    try:
        try:
            parsed = shell_parse.spelled_commands(command)
        except shell_parse.TooDeep:
            raise
        except shell_parse.ParseError:
            parsed = shell_parse.rough_commands(command)
    except shell_parse.TooDeep:
        return "nested-shells", ""
    runs_git, git_env = "", ""
    quoted = shell_parse.lead_values(command, quoted=True)
    for cmd in parsed:
        cmd = gh_api_spelled(cmd, quoted)
        found = check_command(cmd)
        program = base(plain(cmd.words[0])) if cmd.words else ""
        args = [plain(w) for w in cmd.words[1:]]
        own = (
            program == "git"
            and not any(map(expands, cmd.words))
            and subagent_allow.own_worktree_git(command, args, cwd, agent, agent_id)
        )
        if found and not (found[0] == "git-write" and own):
            return found
        if program in RUNS_GIT or (
            cmd.words and (ready_call(program, args) is not None or sync_call(program, args) is not None)
        ):
            runs_git = runs_git or program
        git_env = git_env or next((n for n in git_env_names(cmd) if GIT_RUNNING_ENV.fullmatch(n)), "")
    if runs_git and git_env:
        return "git-environment", f"{git_env} is set in a line that runs {runs_git}."
    return None


def problem(command: str, cwd: str = "", agent: str = "", agent_id: str = "") -> str:
    """'' when a subagent may run `command`, else the rule id that blocks it and why."""
    found = find(command, cwd, agent, agent_id)
    return f"[{found[0]}] {found[1] or RULES[found[0]].why}" if found else ""


def stop_answer(payload: dict[str, object]) -> int:
    try:
        import progress_stop

        why = progress_stop.reason(payload)
        if why:
            print(json.dumps({"decision": "block", "reason": why}))
    except Exception:
        pass
    return 0


def main() -> int:
    payload: object = {}
    command = ""
    try:
        loaded = json.load(sys.stdin)
        payload = loaded
        if isinstance(loaded, dict) and loaded.get("hook_event_name") == "SubagentStop":
            return stop_answer(loaded)
        if loaded.get("tool_name") in subagent_edit.TOOLS:
            found = subagent_edit.problem(loaded)
        else:
            command = loaded.get("tool_input", {}).get("command", "")
            found = find(command, *(str(loaded.get(k) or "") for k in ("cwd", "agent_type", "agent_id")))
    except Exception as exc:  # a broken guard must block, not wave the command through
        found = ("guard-error", f"The guard failed ({exc!r}).")
    if found:
        return refuse(payload, GUARD, found[0], command, found[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
