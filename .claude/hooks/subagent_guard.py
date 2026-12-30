#!/usr/bin/env hart-python
"""Block subagent shell commands that reach a layout host, deploy, command the layout or write to GitHub.

Runs as a PreToolUse hook from .claude/agents/*.md, so the main session is not affected. Matches programs by name
in each command the line runs, as shell_parse.py finds them (behind `$(...)`, backticks, a shell's -c text, find
-exec and wrappers such as timeout, sudo, env, xargs or if), so searching for these names still works.
This is a guardrail against mistakes, not a security boundary.

`ssh` to the Pi is refused for every agent not in EDITING_AGENTS. Other `ssh` is allowed when it only reads: plain
characters only (REMOTE_TEXT), so it reads the same in a POSIX shell, cmd and PowerShell, and each part a bare
program from READ_ONLY, or from READ_ONLY_SUB with its subcommand first. scp and rsync to a host are blocked, local
copies pass; Windows: open with the flag clear, closed while set (R74). No git here. A guard error blocks (exit 2).
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from the tests
import acts  # noqa: E402
import block_log  # noqa: E402
import land_words  # noqa: E402
import python_acts  # noqa: E402
import shell_parse  # noqa: E402
import yardmaster  # noqa: E402
from subagent_git import asks_help, gh_problem  # noqa: E402
from subagent_interp import script_index  # noqa: E402
from block_log import Guard, Rule, refuse  # noqa: E402
from shell_parse import base  # noqa: E402

Found = tuple[str, str]
EDITING_AGENTS = {"data-lane", "docs-keeper", "process-engineer", "schematic-builder", "site-builder", "tool-fixer"}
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
    "pull_ops.sh",
    "pull_roster.sh",
}
BLOCKED_PROGRAMS |= {"lanes.py takeover"}  # why: "name operand" (P-L46); a lead's command
BLOCKED_PROGRAMS |= {"takeover_resync.py"}  # why: it merges and pushes outside make ready (S-L2)
BLOCKED_PROGRAMS |= {"mac_launch.sh"}  # why: make mac-launch's script, owner only (main_guard owner-only)
BLOCKED_PROGRAMS |= {"ship.py land", "ship.py land-wait"}  # why: it merges a PR: the lead's, never a subagent's
BLOCKED_PROGRAMS |= {"ship.py highball", "ship.py highball-wait"}  # why: a worktree from before the rename has these
BLOCKED_PROGRAMS |= {"clear_self.py", "clear_session.py"}  # why: run in a subagent, they clear its parent
BLOCKED_PROGRAMS |= {"clear_engineer.py"}  # why: it clears a cloud session; for the desk and the leads
# why: these print their usage and stop on a first word of --help; the other host scripts do not read it
HELP_FIRST = {"deploy_hartrailroad.sh", "sync_hart_package.sh", "redeploy_commit.sh", "pull_ops.sh"}
BLOCKED_PREFIXES = ("run_serial_mqtt", "pi_")  # pi_*.sh in tools/hosts act on the Pi
COPIES_TO_HOST = {"scp", "rsync"}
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
    "highball",
    "clear-",  # why: clear-self, clear-ready, clear-session; a subagent's shell has its parent's CLAUDE_PID
    "mac-launch",  # why: owner only; it starts the Mac's PanelPro, which connects to the live Pi broker
)
SHELLS = shell_parse.SHELLS
LOCAL_DIR = re.compile(r"\$\(\s*(?:mktemp|pwd)\b[^()]*\)|\$\{?(?:PWD|HOME|TMPDIR)\b\}?")
INTERPRETER = re.compile(r"(ba|z|da|k)?sh|fish|(hart-)?python[\d.]*|node|perl|ruby")
HARMLESS_REDIRECT = re.compile(r"(?<=\s)\d?>&\d(?=\s|$|[;|&])|(?<=\s)\d?>\s*/dev/null(?=\s|$|[;|&])")
REACH = re.compile(
    r"(?<![\w-])(ssh|scp|rsync|sftp|paho|mosquitto\w*|\w*serial_mqtt\w*|serial_to_mqtt\.py|pi_\w+\.sh|ship_\w+\.sh"
    r"|sync_hart_package\.sh|deploy_hartrailroad\.sh|redeploy_commit\.sh|pull_ops\.sh|pull_roster\.sh)(?![\w-])"
)
FOLLOW = re.compile(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*|--follow.*|--retry")
# why: on the Windows box (windows_act): the broker, field topics and the flag stay out; rsync's -e names plain ssh only
LAYOUT_TEXT = re.compile(r"track/|mqtt|\b1883\b|operating\.sh|\.hart_operating", re.I)
# why: only the distribution and user options, so no other program (wsl -e) hides in it; one parse (CodeQL py/redos)
RSYNC_PATH = re.compile(
    r"--rsync-path=(wsl(\.exe)?(\s+(-d|--distribution|-u|--user)\s+(?!-)[\w.-]+)*(\s+--)?\s+)?rsync"
)
SCP_HOP = re.compile(r"-[A-Za-z0-9]*[JSFo][A-Za-z0-9]*")  # why: a jump host, an ssh program, a config or -o
RSH = re.compile(r"ssh(\s+(-p\s*\d+|-o\s*(ConnectTimeout|BatchMode|Port|User)=[\w.-]+|-[46qTCv]+))*")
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
    "git": ("--output", "--ext-diff", "--textconv", "-O", "-c"),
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
TO_MAIN = "report it to the main session, which runs it"
RULES = {
    "gh-write": Rule(
        "A subagent does not merge, approve, close, create or rerun on GitHub; that is the lead's or the owner's.",
        f"gh pr view N, gh pr diff N or gh run view ID to read; gh pr edit and gh pr comment pass; for the rest, {TO_MAIN}",
    ),
    "layout-command": Rule("A subagent never commands a turnout, signal or route (the Yardmaster).", TO_MAIN),
    "yardmaster-grant": Rule(
        "Only the owner grants, hands over or takes the Yardmaster flag (R74); the owner runs it with "
        "`! tools/hosts/operating.sh ...`.",
        TO_MAIN,
    ),
    "host-program": Rule("This program deploys, publishes, reaches a host, merges or clears a session.", TO_MAIN),
    "operating-flag": Rule(
        "The Yardmaster flag is set: the layout has a holder, and agents do nothing on the Windows box.",
        "tools/hosts/operating.sh status, and wait for the flag to clear or run the work on the Mac",
    ),
    "ssh-not-read-only": Rule(
        "ssh runs only plain read-only commands from the guard's READ_ONLY list, and none on the Pi for a read-only agent.",
        "for the Pi, name the exact command in your report for the owner to run; for the Windows box, "
        "ssh <host> type <file> (one read-only command, no quotes or $)",
    ),
    "nested-shells": Rule(
        "The line nests shells or substitutions deeper than the guard reads.",
        "the same commands one level deep, one per line",
    ),
    "guard-error": Rule("The guard failed on this line.", "report the command and this message to the main session"),
}
GUARD = Guard("subagent_guard", RULES)


def blocked_name(word: str, args: list[str]) -> bool:
    name, ops = base(word), shell_parse.operands(args)[0]
    if (name.endswith(".py") and asks_help(ops)) or (name in HELP_FIRST and ops[:1] in (["-h"], ["--help"])):
        return False
    first = next((w for w in ops if not w.startswith("-")), "")
    return name in BLOCKED_PROGRAMS or f"{name} {first}" in BLOCKED_PROGRAMS or name.startswith(BLOCKED_PREFIXES)


def blocked_local(program: str, args: list[str]) -> str:
    if blocked_name(program, args) or (INTERPRETER.fullmatch(program) and runs_blocked_script(program, args)):
        return "host-program"
    if program == "make" and any(a.startswith(BLOCKED_MAKE) for a in args):
        return "host-program"
    if program in COPIES_TO_HOST and acts.remote_operand(args):
        return "host-program"
    return gh_problem(args) if program == "gh" else ""


def runs_blocked_script(program: str, args: list[str]) -> bool:
    ops = shell_parse.operands(args)[0]
    script = script_index(program, ops) if program not in SHELLS else (0 if ops else None)
    return script is not None and script >= 0 and blocked_name(ops[script], ops[script + 1 :])


def remote_command(args: list[str]) -> tuple[str, str, str]:
    """From ssh's arguments, return (target, remote command, problem)."""
    args = list(args)
    while args and args[0].startswith("-"):
        opt = args.pop(0)
        if opt in SSH_VALUE_OPTIONS or opt == "-o":
            if not args:
                return "", "", f"{opt} needs a value"
            value = args.pop(0)
            key = (value.split("=", 1)[0].split() or [""])[0].lower()
            if opt == "-o" and key not in SSH_O_KEYS:
                return "", "", f"-o {value}"
        elif opt[:2] in SSH_VALUE_OPTIONS:
            continue
        elif not set(opt[1:]) <= SSH_FLAGS:
            return "", "", f"option {opt}"
    if len(args) < 2:
        return args[0] if args else "", "", "no remote command"
    return args[0], " ".join(args[1:]), ""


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
    for opt in WRITING_OPTIONS.get(program, ()):
        if any(w == opt or w.startswith(opt) for w in args):
            return f"{program} {opt}"
    return ""


def ssh_host(target: str, values: Mapping[str, str]) -> str:
    import main_guard

    return re.sub(r"^ssh://|:\d+$", "", main_guard.expand_vars(target, values)).split("@")[-1].lower()


def may_be_pi(target: str) -> bool:
    # why: as main_guard.ssh_problem: a target the text hides, or any but Windows with no hart.env, may be the Pi
    import main_guard

    env = main_guard.layout_env()
    host = ssh_host(target, env.values)
    if env.win and host == env.win:
        return False
    return host in env.hosts or not env.private or bool(main_guard.UNSHOWN.search(host))


def windows_act(program: str, args: list[str], stdin: str) -> Found | None:
    # why: R74 (owner, 16:16 2026-12-21): with the flag clear a subagent does on the Windows box what it does on the
    # why: Mac; with any holder it does nothing there. None: the command is not aimed at the Windows box alone.
    import main_guard  # why: it reads hart.env; loaded only for an ssh, scp or rsync line

    env = main_guard.layout_env()
    win, clear = env.win, main_guard.operating() is None
    if program == "ssh":
        target, remote, wrong = remote_command(args)
        host = ssh_host(target, env.values)
        if not win or host != win or (clear and wrong):
            return None
        text = f"{remote}\n{stdin}"
    elif program == "sftp":
        hosts = {main_guard.expand_vars(a, env.values).split("@")[-1].split(":")[0].lower() for a in args}
        return ("operating-flag", "The Yardmaster flag is set (R74).") if win in hosts and not clear else None
    elif program == "scp" and any(SCP_HOP.fullmatch(a) for a in args):
        return None
    else:
        rsh = [a for i, a in enumerate(args) if i and args[i - 1] in ("-e", "--rsh")]
        rsh += [a.split("=", 1)[1] for a in args if a.startswith("--rsh=")]
        if not win or main_guard.copy_hosts(args, env.values) != {win} or not all(RSH.fullmatch(r) for r in rsh):
            return None
        kept = (a for a in args if a not in rsh and not a.startswith("--rsh=") and not RSYNC_PATH.fullmatch(a))
        text = "\n".join(kept)
    if not clear:
        return "operating-flag", "The Yardmaster flag is set: agents do nothing on the Windows box (R74)."
    if REACH.search(text) or LAYOUT_TEXT.search(text) or yardmaster.jmri_write(text):
        return "host-program", "On the Windows box too, no broker, layout command, JMRI write or hop to another host."
    return "", ""


def check_command(cmd: shell_parse.SimpleCommand, agent: str) -> Found | None:
    words = cmd.words
    if not words:
        return None
    program, args = base(words[0]), list(words[1:])
    if program in ("ssh", "sftp", *COPIES_TO_HOST) and (box := windows_act(program, args, cmd.stdin)):
        return box if box[0] else None
    if program == "ssh":
        target, remote, wrong = remote_command(args)
        if target and agent not in EDITING_AGENTS and may_be_pi(target):
            return "ssh-not-read-only", "A read-only agent runs no ssh on the Pi, not even a read."
        wrong = wrong or read_only_problem(remote)
        return ("ssh-not-read-only", f"ssh is for read-only commands only ({wrong}).") if wrong else None
    rule = blocked_local(program, args)
    return (rule, f"{shlex.join(words)} is blocked for subagents.") if rule else None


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


def find(command: str, cwd: str = "", agent: str = "") -> Found | None:
    # why: an id with no registry row is noted and skipped, so the checks after it still run
    found = shell_parse.readings(lambda: finds(command, cwd, agent))
    return next((f for f in found if block_log.listed(f[0], GUARD.hook)), None)


def finds(command: str, cwd: str = "", agent: str = "") -> Iterator[Found]:
    command = strip_harmless_redirects(command)
    if yardmaster.layout_write(command) or yardmaster.mimic_start(command):
        yield "layout-command", ""
    if yardmaster.grant_problem(command, cwd):
        yield "yardmaster-grant", ""
    try:
        parsed = acts.commands(command)
    except shell_parse.TooDeep:
        yield "nested-shells", ""
        return
    values = land_words.assigned(parsed)
    yield from (found for cmd in parsed if (found := check_command(filled(cmd, values), agent)))
    if any(acts.program(c) in COPIES_TO_HOST and c.from_input for c in parsed):
        yield "host-program", "scp or rsync with operands from xargs' input, which may name a host."
    if any(code_reaches(cmd, agent) for cmd in parsed):
        yield "host-program", "Inline code that runs a host or broker tool."
    # why: R74: a program word the text does not show may be ssh, scp or a host script
    hidden = [c for c in parsed if not acts.program(filled(c, values))]
    if any(REACH.search(acts.hidden_text(parsed, c, command)) for c in hidden):
        yield "host-program", "An expanded program word in a command that names a host or broker tool."


def filled(cmd: shell_parse.SimpleCommand, values: Mapping[str, Sequence[str]]) -> shell_parse.SimpleCommand:
    # why: "$S/mut/" is a local folder when the line sets S to one, and mktemp, pwd and $PWD never name a host
    if acts.program(cmd) and acts.program(cmd) not in COPIES_TO_HOST:
        return cmd
    read = [land_words.readings(w, values) for w in cmd.words]
    words = [LOCAL_DIR.sub("/tmp", r[0]) if len(r) == 1 else w for w, r in zip(cmd.words, read)]
    # why: G="git -C /x" splits into a program and its words
    return replace(cmd, words=(*words[0].split(), *words[1:])) if words else cmd


def code_reaches(cmd: shell_parse.SimpleCommand, agent: str) -> bool:
    if not python_acts.is_python(cmd):
        return bool(REACH.search(acts.inline_code(cmd)))
    return python_acts.starts(cmd, lambda text: text_reaches(text, agent)) or python_acts.imports_broker(cmd)


def text_reaches(text: str, agent: str) -> bool:
    return any(check_command(c, agent) or c.from_input for c in acts.commands(text)) and bool(REACH.search(text))


def problem(command: str, cwd: str = "", agent: str = "") -> str:
    """'' when a subagent may run `command`, else the rule id that blocks it and why."""
    found = find(command, cwd, agent)
    return f"[{found[0]}] {found[1] or RULES[found[0]].why}" if found else ""


def main() -> int:
    payload: object = {}
    command = ""
    try:
        loaded = json.load(sys.stdin)
        payload = loaded
        if isinstance(loaded, dict) and loaded.get("hook_event_name") == "SubagentStop":
            return 0
        command = loaded.get("tool_input", {}).get("command", "")
        found = find(command, str(loaded.get("cwd") or ""), str(loaded.get("agent_type") or ""))
    except Exception as exc:  # a broken guard must block, not wave the command through
        found = ("guard-error", f"The guard failed ({exc!r}).")
    if found:
        return refuse(payload, GUARD, found[0], command, found[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
