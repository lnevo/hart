#!/usr/bin/env hart-python
"""Stop or question the shell commands AGENTS.md rules out, in every session.

Blocks a commit on main, a push to main, any force-push from this repo, an admin merge,
staging everything (`git add -A`, `.`, `--all`, `git commit -a`), `pkill -f` on a pattern
naming neither a worktree nor this checkout, and killall (RULES: an id and a Do instead
line each), a track/cmd publish, a JMRI JSON layout command outside the agent Yardmaster's session (R74). A push or
gh pr create runs the docs checks when its commit has no recorded pass (push_gate.py). Submodules keep their own rules.

It also blocks a commit, tag, PR, issue, comment, review or release whose text or body
file holds the railroad's private name (checked by fingerprint, never spelled out); if that
check cannot load, publishing is blocked. A running PanelPro or CATS on this machine blocks
nothing: the Mac is expendable, and what matters lives on the Pi (AGENTS.md).

While the Yardmaster flag is set (tools/hosts/operating.sh, R74), outside the agent holder's session (cwd in
.claude/worktrees/<task>), it blocks what reaches the layout hosts (host_control): a deploy
to the Pi or Windows, quitting or starting PanelPro on the Pi, an STS update there, an ssh command to
either host that touches JMRI, PanelPro, CATS, java, STS's docker, a shell, a kill or a reboot, an ssh
shell on either host with no remote command, and, unless speed matching holds it, a new speed-matching job.
Windows stays guarded because it takes the layout deploys and runs LCOS MASTER; the Mac stays open. Every command the line runs
counts, as shell_parse.py finds them: behind `$(...)`, backticks, xargs, find -exec, a shell's -c text
and wrappers such as env, timeout or sudo. An ssh target the text does not show (xargs' `{}`, a
variable) counts as a layout host. A line shell_parse.py cannot split that names a layout host is
blocked. HART_GUARD_OPERATING=1 or 0 overrides the flag file, for tests.

In the main checkout of a repo that uses agent worktrees (it holds factory/agent/worktrees.py)
it blocks any commit and any checkout, switch or gh pr checkout that moves HEAD off main (file
restores pass): agents work in their own worktree, so no session moves HEAD under another.

This is a guardrail against mistakes, not a security boundary: it reads the command text,
so a script that publishes is not seen.
"""

import functools
import importlib.util
import json
import os
import re
import shlex
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from edit_guard.py, worktree_sweep.py and the tests
HERE = os.path.dirname(os.path.abspath(__file__))
import hook_git  # noqa: E402
import private_paths  # noqa: E402
import push_gate  # noqa: E402
import shell_parse  # noqa: E402
import yardmaster  # noqa: E402
from block_log import Guard, Rule, refuse  # noqa: E402
from cd_places import UNSHOWN, Place, cd_dest, places, uncommented, without_redirects  # noqa: E402
from shell_parse import SimpleCommand  # noqa: E402

SPLIT = shell_parse.ROUGH_SPLIT
PUBLISH = re.compile(r"\bmosquitto_pub\b.*track/cmd|track/cmd.*\bmosquitto_pub\b", re.S)
MERGE = re.compile(r"^\s*gh\s+pr\s+merge\b")
BRANCHED = re.compile(r"^\s*git\s+(checkout\s+(-q\s+)?-[bB]|switch\s+(-q\s+)?-[cC])\s+\S+")
# Commands that publish text: commits, tags, PRs, issues, comments, reviews and releases.
PUBLISHING = re.compile(
    r"^\s*(gh\s+(pr|issue)\s+(create|edit|comment|review)|gh\s+release\s+(create|edit)"
    r"|git\s+(-\S+\s+)*(commit|tag)|git\s+(-\S+\s+)*notes\s+(add|append|edit))\b"
)
FILE_FLAGS = ("-F", "--file", "--body-file", "--notes-file")
# The operating flag file (tools/hosts/operating.sh) and what it rules out (host_control).
OPERATING_FLAG = os.environ.get("HART_OPERATING_FLAG") or os.path.expanduser("~/.hart_operating")
HOST_SCRIPTS = {"pi_quit_panelpro.sh", "pi_start_panelpro.sh", "pi_sts_update.sh"}
HOST_FLAGS = ("--pi", "--win", "--all")  # sync_hart_package.sh and redeploy_commit.sh: a layout host
# The deploy steps in tools/hosts/deploy/: the entry point's own steps. The ship steps for a host always reach one;
# the gate does with a host flag (it asks the hosts over ssh); the Mac step and staging never do.
DEPLOY_ENTRY = ("sync_hart_package.sh", "redeploy_commit.sh")
DEPLOY_SHIP_HOST = ("ship_pi.sh", "ship_win.sh")
SSH_VALUE_OPTS = {
    "-b",
    "-c",
    "-D",
    "-E",
    "-e",
    "-F",
    "-I",
    "-i",
    "-J",
    "-L",
    "-l",
    "-m",
    "-O",
    "-o",
    "-p",
    "-Q",
    "-R",
    "-S",
    "-W",
    "-w",
}  # ssh options that take the next word as their value
HOST_TARGETS = {"deploy-layout", "deploy-all"}  # make targets that deploy to the hosts (redeploy: by HOSTS)
REMOTE_TOUCH = re.compile(
    r"PanelPro|JMRI|\bcats\b|\bjava\b|\bdocker\b|\breboot\b|\bshutdown\b|\bsystemctl\b|"
    r"\bkill(all)?\b|\bpkill\b|jmri_cmd|speedrun|\btaskkill\b|Stop-Process|Restart-Computer|"
    r"Stop-Computer|serial_to_mqtt|\bpython|(?<![.\w-])(ba|z|da|k)?sh\b|\bpowershell|"
    r"\bpwsh\b|\bcmd(\.exe)?\s+/[ck]\b",
    re.I,
)  # Windows runs LCOS MASTER and takes the deploys
HOST_KEYS = ("HART_PI_SSH", "HART_WIN_SSH", "HART_PI_WEB_HOST", "HART_MQTT_BROKER")
NOT_IN_DEFAULTS_ENV = ("HART_WIN_SSH", "HART_MQTT_BROKER")
ENV_FILES = [os.path.join(HERE, "..", "..", "tools", "env", n) for n in ("defaults.env", "hart.env")]


def main_checkout_env_file(checkout: str) -> str | None:
    try:
        with open(os.path.join(checkout, ".git"), encoding="utf-8") as f:
            gitdir = os.path.join(checkout, f.read().strip().removeprefix("gitdir: "))
        with open(os.path.join(gitdir, "commondir"), encoding="utf-8") as f:
            common = os.path.join(gitdir, f.read().strip())
    except OSError:
        return None
    return os.path.join(os.path.dirname(os.path.normpath(common)), "tools", "env", "hart.env")


NAME_CHECK = os.path.join(HERE, "..", "..", "ops", "hart-ops", "card_pipeline", "private_name.py")
AGENT_PUSH = "git push -u origin HEAD:agent/claude/<topic>"
RULES = {
    "main-checkout": Rule(
        "The main checkout stays on main; agents commit, switch branches and check out PRs in their own worktree.",
        "review a PR with gh pr diff N, or make wt TOPIC=review-N and gh pr checkout N there; "
        "other work: make wt TOPIC=<topic>, then work in .claude/worktrees/<topic>/",
    ),
    "force-push": Rule(
        "A force-push rewrites history others may have fetched.",
        "git push -u origin HEAD (add a new commit instead of replacing one)",
    ),
    "push-every-branch": Rule("A push of every branch also pushes main and stale branches.", "git push -u origin HEAD"),
    "push-to-main": Rule("A push to main skips the PR and its required check.", AGENT_PUSH),
    "commit-on-main": Rule(
        "A commit on main skips the PR and its required check.", "git switch -c agent/claude/<topic>, then commit there"
    ),
    "admin-merge": Rule(
        "An admin merge skips the required check; that override is the owner's.",
        "gh pr checks N --watch, then gh pr merge N --merge",
    ),
    "private-name": Rule(
        "The repo is public and the text holds the railroad's private name.",
        "the same command with the private name taken out of its text and body file",
    ),
    "docs-gate": Rule(
        f"{push_gate.DOCS_CHECKS} failed on the commit being pushed.",
        f"bash {push_gate.DOCS_CHECKS}, fix what it names, commit, then push again",
    ),
    "operating-flag": Rule(
        "The Yardmaster flag is set: the layout has a holder, and this session is not its task.",
        "tools/hosts/operating.sh status, and wait for the holder to release it or ask the owner",
    ),
    "yardmaster-grant": Rule(
        "Only the owner grants or takes the Yardmaster flag (R74).", "the owner runs `! tools/hosts/operating.sh ...`"
    ),
    "field-command": Rule(
        "Publishing to the field command topics commands turnouts directly; no one does that (the Yardmaster).",
        "the agent Yardmaster commands through JMRI; tests use a fake broker",
    ),
    "layout-command": Rule(
        "Only the current Yardmaster commands turnouts, signals or routes, through JMRI (the Yardmaster).",
        "ask the owner to hand this task the flag: tools/hosts/operating.sh on --by agent <worktree folder>",
    ),
    "stage-everything": Rule(
        "Staging everything can take in another session's files, .env.local or credentials.",
        'git add <file> <file>, or make ready FILES="<files>" MSG="<message>"',
    ),
    "nested-shells": Rule(
        "The line nests shells or substitutions deeper than the guard reads.",
        "the same commands one level deep, one per line",
    ),
    "private-folder": Rule(private_paths.RULE_WHY, private_paths.RULE_DO),
    "guard-error": Rule("The guard failed on this line.", "report the command and this message to the main session"),
    "kill-shared-name": Rule(
        "A name pattern also stops the same script run by other sessions and worktrees.",
        "kill <PID> (pgrep -fl <your worktree path> lists yours)",
    ),
}
GUARD = Guard("main_guard", RULES)
STAGE_ALL = {"-A", "--all", ".", "./", ":/"}
COMMIT_ALL = re.compile(r"-[avnsqe]*a[avnsqe]*m?")
PKILL_FULL = re.compile(r"-[a-zA-Z0-9]*f[a-zA-Z0-9]*")
PKILL_VALUE_OPTS = {
    "-P",
    "-g",
    "-G",
    "-s",
    "-t",
    "-u",
    "-U",
    "-F",
    "-J",
    "-j",
    "-L",
    "--signal",
    "--parent",
    "--pgroup",
    "--group",
    "--session",
    "--terminal",
    "--euid",
    "--uid",
    "--pidfile",
}


@dataclass(frozen=True)
class OperatingFlag:
    """The operating flag file's fields (tools/hosts/operating.sh writes them as key=value lines)."""

    by: str = "?"
    since: str = ""
    reason: str = ""
    task: str = ""
    layout_off: str = ""


@dataclass(frozen=True)
class LayoutEnv:
    """The layout hosts' names (host part only, lower case) and the HART_ values they came from."""

    hosts: frozenset[str]
    values: Mapping[str, str]
    private: bool = True


# why: hook_git.git, with the 5 s limit this guard has always given git
git = functools.partial(hook_git.git, timeout=5)


def operating() -> OperatingFlag | None:
    """The operating flag when it is set, else None. A flag file that cannot be read counts as set."""
    forced = os.environ.get("HART_GUARD_OPERATING")
    if forced in ("0", "1"):
        return OperatingFlag(by="test") if forced == "1" else None
    try:
        with open(OPERATING_FLAG, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None
    except OSError:
        return OperatingFlag(reason="the flag file cannot be read")
    fields = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    return OperatingFlag(
        by=fields.get("by", "?"),
        since=fields.get("since", ""),
        reason=fields.get("reason", ""),
        task=fields.get("task", ""),
        layout_off=fields.get("layout_off", ""),
    )


def holds_layout(flag: OperatingFlag | None, cwd: str, session_id: str = "") -> bool:
    return bool(flag) and yardmaster.holds_layout(flag, cwd, session_id, OPERATING_FLAG)


def layout_env() -> LayoutEnv:
    """The ssh names of the Pi and Windows, the Pi's web name and the broker address (tools/env: environment,
    then hart.env, then defaults.env). Read once per hook call."""
    values: dict[str, str] = {}
    main_env = main_checkout_env_file(os.path.join(HERE, "..", ".."))
    for path in [ENV_FILES[0], *([main_env] if main_env else []), ENV_FILES[1]]:
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"\s*(HART_\w+)=(.*)", line)
                    if m:
                        values[m.group(1)] = m.group(2).strip().strip("\"'")
        except OSError:
            continue
    values.update({k: v for k, v in os.environ.items() if k.startswith("HART_")})
    private = all(values.get(k) for k in NOT_IN_DEFAULTS_ENV)
    names = {values.get(k, "") for k in HOST_KEYS}
    return LayoutEnv(frozenset(n.split("@")[-1].lower() for n in names if n), values, private)


def names_host(text: str, hosts: frozenset[str]) -> bool:
    """True when a layout host's name stands in `text` as a word of its own."""
    return any(re.search(r"(?<![\w.-])" + re.escape(h) + r"(?![\w-]|\.\w)", text, re.I) for h in hosts)


def speedmatch_sends(args: Sequence[str]) -> bool:
    """speedmatch.py's words after the script: True when they send to the Pi (drop JOB, pom ... --send)."""
    if args[:1] == ["drop"]:
        return len(args) > 1 and args[1] not in ("--fetch", "--kill", "-h", "--help")
    # any prefix of --send counts (an argparse abbreviation), though speedmatch.py turns abbreviations off
    return args[:1] == ["pom"] and any(len(a) > 2 and "--send".startswith(a) for a in args[1:])


HOSTS_PI = re.compile(r"(^|\s|=)(" + "|".join(re.escape(f) for f in HOST_FLAGS) + r")\b")


def deploy_problem(head: str, args: list[str], assigned: Mapping[str, str]) -> str | None:
    """A deploy to the Pi or Windows, a Pi PanelPro or STS script, or make mqtt-clean, or None."""
    if head in DEPLOY_ENTRY and any(a == f or a.startswith(f + "=") for a in args for f in HOST_FLAGS):
        return "a deploy to the Pi or Windows"
    if head in DEPLOY_SHIP_HOST:
        return "a deploy to the Pi or Windows"
    if head == "gate.sh" and any(a in ("--pi", "--win") for a in args):
        return "a deploy to the Pi or Windows"
    if head == "make":
        hosts = " ".join([a for a in args if a.startswith("HOSTS=")] + [assigned.get("HOSTS", "")])
        if HOST_TARGETS & set(args) or ("redeploy" in args and HOSTS_PI.search(hosts)):
            return "a deploy to the Pi or Windows"
        if "mqtt-clean" in args:
            return "make mqtt-clean, which writes to the layout broker on the Pi"
    if head in HOST_SCRIPTS:
        return f"{head}, which acts on the Pi"
    return None


def speedmatch_call(head: str, args: list[str], assigned: Mapping[str, str]) -> tuple[str, list[str]]:
    """(program, its words) with `python3 [opts] [-m] speedmatch...` and `make speedmatch ARGS=...` read as
    speedmatch.py, which runs drop_job.sh itself; any other command comes back as it is."""
    if re.fullmatch(r"python[\d.]*", head):
        while args and args[0].startswith("-") and args[0] not in ("-c", "-m", "-"):
            # -W and -X take the next word as their value unless it is joined (-Wignore)
            args = args[2:] if args[0] in ("-W", "-X") else args[1:]
        if args[:1] == ["-m"]:
            args = args[1:]  # python3 -m speedmatch ...: the module stands for the script
        head, args = (os.path.basename(args[0]), args[1:]) if args and args[0] not in ("-c", "-") else (head, [])
        head = "speedmatch.py" if head == "speedmatch" else head
    if head == "make" and "speedmatch" in args:
        make_args = [a[len("ARGS=") :] for a in args if a.startswith("ARGS=")] or [assigned.get("ARGS", "")]
        try:
            return "speedmatch.py", shlex.split(make_args[-1])
        except ValueError:
            return "speedmatch.py", make_args[-1].split()
    return head, args


def assignments(words: Sequence[str]) -> dict[str, str]:
    """The VAR=value words among `words`, as {VAR: value}."""
    return {name: value for name, _, value in (w.partition("=") for w in words if shell_parse.ASSIGNMENT.fullmatch(w))}


def expand_vars(word: str, values: Mapping[str, str]) -> str:
    """`word` with $NAME and ${NAME} replaced where `values` knows NAME; unknown ones stay as written."""
    return re.sub(r"\$\{?(\w+)\}?", lambda m: values.get(m.group(1), m.group(0)), word)


def ssh_problem(
    cmd: SimpleCommand, args: list[str], values: Mapping[str, str], env: LayoutEnv, line: str
) -> str | None:
    """An ssh command to a layout host that touches the layout software or opens a shell there, or None.
    A target the text does not show counts as a layout host, as does any target with no hart.env; xargs may
    add remote words from its input, so then the whole line counts as the remote command."""
    i, target = 0, ""
    while i < len(args):
        if args[i] in SSH_VALUE_OPTS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            target = args[i]
            break
    host = re.sub(r"^ssh://|:\d+$", "", expand_vars(target, values)).split("@")[-1].lower()
    unshown = (cmd.from_input and (not target or "{}" in target)) or bool(UNSHOWN.search(host))
    if (guessed := not (unshown or host in env.hosts)) and env.private:
        return None
    where = target or "a host from xargs' input"
    why = "\ntools/env/hart.env is missing or incomplete, so any ssh target counts as a layout host." if guessed else ""
    remote = " ".join(args[i + 1 :]) if target else ""
    if not remote and not cmd.from_input:
        return f"an ssh shell on {where}, which runs whatever it reads{why}"
    if REMOTE_TOUCH.search("\n".join((remote, cmd.stdin, line if cmd.from_input else ""))):
        return f"an ssh command to {where} that touches the layout software{why}"
    return None


def host_control(
    cmd: SimpleCommand, flag: OperatingFlag, exported: Mapping[str, str], env: LayoutEnv, line: str = ""
) -> str | None:
    """What this command reaches on a layout host while the operating flag `flag` is set, or None: a host
    deploy, a Pi PanelPro or STS script, an ssh command to the Pi or Windows that touches the layout software,
    or (under the owner's flag) a new speed-matching job. `line` is the whole command line."""
    if not cmd.words:
        return None
    assigned = {**exported, **cmd.assigned}
    assigned.update(assignments(cmd.words[1:]))
    head, args = shell_parse.base(cmd.words[0]), list(cmd.words[1:])
    found = deploy_problem(head, args, assigned)
    if found:
        return found
    if (
        head == "drop_job.sh"
        and flag.by != "speedmatch"
        and args
        and args[0] not in ("--fetch", "--kill", "-h", "--help")
    ):
        return f"a speed-matching job while {flag.by} holds the layout"
    head, args = speedmatch_call(head, args, assigned)
    if head == "speedmatch.py" and flag.by != "speedmatch" and speedmatch_sends(args):
        return f"a speed-matching job while {flag.by} holds the layout"
    if head == "ssh":
        return ssh_problem(cmd, args, {**env.values, **assigned}, env, line)
    if re.search(r"[$`]", cmd.words[0]):  # a program the text does not show may be ssh
        rest = " ".join(args)
        if names_host(rest, env.hosts) and REMOTE_TOUCH.search(rest):
            return f"{cmd.words[0]}, a program the guard cannot see, aimed at a layout host"
    return None


def host_problem(command: str, flag: OperatingFlag, env: LayoutEnv) -> str | None:
    """The first command in `command` that host_control blocks, or None. A line that cannot be split is
    blocked when it names a layout host, and its rough split is checked as well."""
    try:
        commands = shell_parse.simple_commands(command)
    except shell_parse.TooDeep:
        return "a command nested too deep for the guard to read"
    except shell_parse.ParseError as err:
        if names_host(command, env.hosts):
            return f"a command the guard cannot split ({err}) that names a layout host"
        commands = shell_parse.rough_commands(command)
    exported: dict[str, str] = {}  # VAR=value and export VAR=value commands seen so far (make redeploy's HOSTS)
    for cmd in commands:
        if not cmd.words:
            exported.update(cmd.assigned)
        elif cmd.words[0] == "export":
            exported.update(assignments(cmd.words[1:]))
        found = host_control(cmd, flag, exported, env, command)
        if found:
            return found
    return None


def contains_private_name(text: str) -> bool:
    """The repo's fingerprint check. Raises when it cannot be loaded, so publishing fails closed."""
    spec = importlib.util.spec_from_file_location("hart_private_name", NAME_CHECK)
    if spec is None or spec.loader is None:
        raise ImportError(f"no name check at {NAME_CHECK}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return bool(module.contains_private_name(text))


def file_values(words: Sequence[str]) -> Iterator[str]:
    """Values given to -F / --body-file style flags, as separate words, --flag=value or -Fvalue."""
    for i, word in enumerate(words):
        for flag in FILE_FLAGS:
            if word == flag and i + 1 < len(words):
                yield words[i + 1]
            elif flag.startswith("--") and word.startswith(flag + "="):
                yield word[len(flag) + 1 :]
            elif flag == "-F" and word.startswith("-F") and len(word) > 2 and not word.startswith("--"):
                yield word[2:]


def private_name_problem(part: str, rest: str, cwd: str) -> str | None:
    """The publishing text (this part to the end, for heredocs) or a body file holding the private name."""
    call = git_call(part)
    if not (PUBLISHING.search(part) or (call and call[1] in ("commit", "tag", "notes"))):
        return None
    try:
        if contains_private_name(rest):
            return "the private name in a commit, tag, PR, issue or release text"
        words = shlex.split(part)
    except ValueError:
        words = part.split()
    except Exception as err:  # noqa: BLE001 - any failure to load the check blocks publishing
        return f"the private-name check could not load ({err})"
    for value in file_values(words):
        if value == "-":
            continue
        try:
            with open(os.path.join(cwd, os.path.expanduser(value)), encoding="utf-8", errors="ignore") as f:
                if contains_private_name(f.read()):
                    return f"the private name in {value}"
        except OSError:
            pass
        except Exception as err:  # noqa: BLE001
            return f"the private-name check could not load ({err})"
    return None


def git_call(part: str) -> tuple[str | None, str, list[str]] | None:
    """Return (extra -C dir, subcommand, args after it), or None for anything but git."""
    try:
        words = shlex.split(part)
    except ValueError:
        return None
    while words and re.fullmatch(r"\w+=.*", words[0]):
        words.pop(0)
    if not words or words[0] != "git":
        return None
    i, where = 1, None
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            where = os.path.join(where or "", os.path.expanduser(words[i + 1]))
            i += 2
        elif words[i] == "-c":
            i += 2
        else:
            i += 1
    if i >= len(words):
        return None
    return where, words[i], words[i + 1 :]


# why: W5 of ADR-044 moved tools/agent to factory/agent; a checkout from either side of the move holds one of them
WORKTREE_TOOLS = (os.path.join("factory", "agent", "worktrees.py"), os.path.join("tools", "agent", "worktrees.py"))
OWN_HOOK = os.path.join(".claude", "hooks", "main_guard.py")


class WorktreeToolMissing(Exception):
    pass


def common_dir(path: str) -> str:
    """The real git common dir of `path` (git may print it relative to `path`), shared by linked worktrees, or ""."""
    return os.path.realpath(os.path.join(path, c)) if (c := git(path, "rev-parse", "--git-common-dir")) else ""


def main_checkout(target: str) -> bool:
    """True when `target` is in the main checkout (not a worktree) of a repo using agent worktrees."""
    git_dir, common = git(target, "rev-parse", "--absolute-git-dir"), common_dir(target)
    if not git_dir or os.path.realpath(git_dir) != common:
        return False
    top = git(target, "rev-parse", "--show-toplevel")
    if not top:
        return False
    if any(os.path.exists(os.path.join(top, tool)) for tool in WORKTREE_TOOLS):
        return True
    if os.path.exists(os.path.join(top, OWN_HOOK)):
        # why: a repo holding this guard uses worktrees; the error is a refusal, so a moved tool leaves nothing open
        raise WorktreeToolMissing(
            f"{top} holds {OWN_HOOK} but none of {', '.join(WORKTREE_TOOLS)}, so the guard cannot tell its main "
            "checkout; commits, checkouts and edits there are refused until WORKTREE_TOOLS in "
            ".claude/hooks/main_guard.py names where worktrees.py is"
        )
    return False


def switch_problem(target: str, sub: str, args: Sequence[str]) -> str | None:
    """A git switch/checkout that would move the main checkout off main, or None.

    Allowed: main itself, and restoring files (paths after `--`, `<tree-ish> <path>...`, or one
    name that is an existing path and no commit). Anything else is a branch, commit or revision.
    """
    kept = uncommented(args)
    args, comment = kept, args[len(kept) :]
    after: list[str] = []
    if "--" in args:
        # why: `<ref> --` with no path after it moves HEAD like `<ref>` alone; with paths it restores them.
        if sub == "checkout" and args[args.index("--") + 1 :]:
            return None
        args, after = args[: args.index("--")], args[args.index("--") + 1 :]
    clusters = "".join(a[1:] for a in args if re.fullmatch(r"-[A-Za-z]+", a))
    if {"--create", "--force-create", "--orphan"} & set(args) or set(clusters) & set(
        "bB" if sub == "checkout" else "cC"
    ):
        return "a new branch"
    if "--detach" in args or (sub == "switch" and "d" in clusters):
        return "a detached HEAD"
    if sub == "checkout" and any(a.startswith("--pathspec-from-file") for a in args):
        return None
    # why: git switch has no paths; what follows its `--` is the branch.
    names = [a for a in args if a == "-" or not a.startswith("-")] + after
    # why: a quoted `#name` reads as a comment here, and git takes it as a name.
    if not names and comment:
        return f"a {sub} to {comment[0]}"
    if not names or names == ["main"]:
        return None
    if sub == "checkout" and names[0] != "-" and restores_files(target, names):
        return None
    return f"a {sub} to {names[0]}"


def restores_files(target: str, names: list[str]) -> bool:
    if len(names) > 1:
        return True
    commit = git(target, "rev-parse", "--verify", "--quiet", names[0] + "^{commit}")
    return os.path.exists(os.path.join(target, names[0])) and not commit


def gh_pr_checkout(words: Sequence[str]) -> bool:
    plain = [w for w in words[1:] if not w.startswith("-")]
    return any(plain[i : i + 2] == ["pr", "checkout"] for i in range(len(plain)))


Found = tuple[str, str]


def main_of(cwd: str) -> str:
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    common = common_dir(cwd) or (common_dir(project) if project else "")
    return os.path.dirname(common) if common else ""


def place_problem(where: str, head: str, words: Sequence[str]) -> str | None:
    if head == "gh":
        return "a gh pr checkout" if gh_pr_checkout(words) and main_checkout(where) else None
    call = git_call(shlex.join(words))
    if not call or call[1] not in ("switch", "checkout"):
        return None
    target = os.path.join(where, call[0]) if call[0] else where
    if call[0] and UNSHOWN.search(call[0]):
        target = main_of(where)
    return switch_problem(target, call[1], call[2]) if target and main_checkout(target) else None


# why: shell_parse's commands cover `&&`, `;`, pipes, subshells, `bash -c` and `$(...)`; a `cd` moves where later ones run.
def checkout_problem(commands: Sequence[SimpleCommand], cwd: str) -> Found | None:
    cds: list[tuple[tuple[str, ...], Place]] = []
    for cmd in commands:
        words = without_redirects(cmd.words)
        head = shell_parse.base(words[0]) if words else ""
        if head in ("cd", "pushd", "popd"):
            cds.append((cmd.scope, cd_dest(words)))
            continue
        if head not in ("git", "gh"):
            continue
        for where in places(cwd, cds, cmd.scope):
            # why: a directory the text does not show may be the main checkout.
            what = place_problem(where if where is not None else main_of(cwd), head, words)
            if what:
                return "main-checkout", f"{what[0].upper()}{what[1:]} in the main checkout, which stays on main."
    return None


def in_project(target: str, project: str) -> bool:
    """False when `target` is in another repo (a submodule or clone); a linked worktree shares its git common dir."""
    return not (project and (mine := common_dir(target)) and (theirs := common_dir(project)) and mine != theirs)


def on_main(target: str, branched: bool) -> bool:
    """True when `target` is on main and no earlier step of the command left it."""
    return not branched and git(target, "symbolic-ref", "--short", "HEAD") == "main"


def push_problem(target: str, args: Sequence[str], branched: bool) -> str | None:
    """A force-push, a push of every branch or a push to main, or None."""
    if any(a.startswith("--force") or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a) for a in args):
        return "force-push"
    refs = [a for a in args if not a.startswith("-")][1:]
    if any(a.startswith("+") for a in refs):
        return "force-push"
    if any(a == "--all" or a == "--mirror" for a in args):
        return "push-every-branch"
    if any(r.split(":")[-1] in ("main", "refs/heads/main") for r in refs):
        return "push-to-main"
    if on_main(target, branched) and (not refs or any(r.split(":")[-1] == "HEAD" for r in refs)):
        return "push-to-main"
    return None


def git_problem(part: str, cwd: str, project: str, branched: bool) -> Found | None:
    """(rule id, why) for a commit in the main checkout, or a commit or push on main, or None."""
    call = git_call(part)
    if call and call[1] == "commit":
        target = os.path.join(cwd, call[0]) if call[0] else cwd
        if main_checkout(target):
            return "main-checkout", "A commit in the main checkout, which stays on main."
    if call and call[1] in ("push", "commit"):
        target = os.path.join(cwd, call[0]) if call[0] else cwd
        if in_project(target, project):
            if call[1] == "push":
                problem = push_problem(target, call[2], branched)
                if problem:
                    return problem, ""
            elif on_main(target, branched):
                return "commit-on-main", ""
    return None


def staging_problem(cmd: SimpleCommand, top: str = "") -> Found | None:
    if not cmd.words:
        return None
    head, args = shell_parse.base(cmd.words[0]), list(cmd.words[1:])
    if head == "git":
        call = git_call(shlex.join(cmd.words))
        if call and call[1] == "add" and STAGE_ALL & set(call[2]):
            return "stage-everything", ""
        if call and call[1] == "commit" and any(a == "--all" or COMMIT_ALL.fullmatch(a) for a in call[2]):
            return "stage-everything", ""
    if head == "killall":
        return "kill-shared-name", ""
    if head == "pkill" and any(PKILL_FULL.fullmatch(a) or a == "--full" for a in args):
        patterns = [
            a for k, a in enumerate(args) if not a.startswith("-") and (k == 0 or args[k - 1] not in PKILL_VALUE_OPTS)
        ]
        tops = {t + "/" for t in (top, os.path.realpath(top)) if t}
        if not patterns or not all(".claude/worktrees/" in p or p.startswith(tuple(tops)) for p in patterns):
            return "kill-shared-name", ""
    return None


def gate_problem(part: str, cwd: str, project: str, commits_first: bool = False) -> Found | None:
    call = git_call(part)
    if call and call[1] == "push":
        target, revs = (os.path.join(cwd, call[0]) if call[0] else cwd), push_gate.pushed_revs(call[2])
    elif push_gate.creates_pr(part):
        target, revs = cwd, ["HEAD"]
    else:
        return None
    if not revs or not in_project(target, project):
        return None
    found = push_gate.problem(target, revs, commits_first=commits_first)
    return ("docs-gate", found) if found else None


def repo_problem(command: str, cwd: str, project: str) -> Found | None:
    """(rule id, why) for the first part of `command` that breaks a repo rule (git, private name, admin merge)."""
    branched = False
    committed = False
    pos = 0
    for part in SPLIT.split(command):
        start = command.find(part, pos)
        pos = start + len(part) if start >= 0 else pos
        rest = command[start:] if start >= 0 else part
        moved = re.match(r"\s*cd\s+(\S+)\s*$", part)
        if moved:
            cwd = os.path.join(cwd, os.path.expanduser(moved.group(1).strip("\"'")))
            continue
        if BRANCHED.search(part):
            branched = True
        found = git_problem(part, cwd, project, branched)
        if found:
            return found
        found_name = private_name_problem(part, rest, cwd)
        if found_name:
            return "private-name", f"{found_name[0].upper()}{found_name[1:]}: the repo is public."
        if MERGE.search(part) and re.search(r"(^|\s)--admin\b", part):
            return "admin-merge", ""
        found = gate_problem(part, cwd, project, committed)
        if found:
            return found
        committed = committed or (git_call(part) or ("", "", []))[1] == "commit"
    return None


def line_problem(command: str, cwd: str = "") -> Found | None:
    try:
        try:
            commands = shell_parse.simple_commands(command)
        except shell_parse.TooDeep:
            raise
        except shell_parse.ParseError:
            commands = shell_parse.rough_commands(command)
    except shell_parse.TooDeep:
        return "nested-shells", ""
    top = git(cwd, "rev-parse", "--show-toplevel") if cwd and any(c.words[:1] == ("pkill",) for c in commands) else ""
    found = next((found for cmd in commands if (found := staging_problem(cmd, top))), None)
    found = found or private_problem(command, commands, cwd)
    return found or (checkout_problem(commands, cwd) if cwd else None)


def private_problem(command: str, commands: Sequence[SimpleCommand], cwd: str) -> Found | None:
    if not any(name in command for name in private_paths.FOLDERS):
        return None
    tops = [main_of(cwd), git(cwd, "rev-parse", "--show-toplevel")] if cwd else []
    for cmd in commands:
        what = private_paths.command_problem(cmd.words, cmd.assigned.values(), tops)
        if what:
            return "private-folder", what
    return None


def operating_message(what: str, flag: OperatingFlag) -> str:
    since = f", since {flag.since}" if flag.since else ""
    reason = f": {flag.reason}" if flag.reason else ""
    task = f" for task {flag.task}" if flag.task else ""
    what, _, more = what.partition("\n")
    if flag.by == "agent":
        more = (
            f"Only the session that took task {flag.task or '?'} in its worktree (.claude/worktrees/{flag.task or '?'} "
            f"of the main checkout) acts on the layout hosts now; this session is not matched to it.\n{more}"
        )
    return f"While the Yardmaster flag is set (by {flag.by}{task}{since}{reason}), {what} must wait.\n{more}".rstrip()


def main() -> int:
    data: dict = {}
    try:
        data = json.load(sys.stdin)
        return decide(data)
    except Exception as exc:  # noqa: BLE001 - a broken guard must block, not wave the command through
        return refuse(data, GUARD, "guard-error", "", f"The guard failed ({exc!r}).")


def decide(data: dict) -> int:
    command = data.get("tool_input", {}).get("command", "")
    cwd = data.get("cwd") or os.getcwd()
    project = os.environ.get("CLAUDE_PROJECT_DIR", cwd)
    found = line_problem(command, cwd) or repo_problem(command, cwd, project)
    if found:
        shown = "" if found[0] == "private-name" else command
        return refuse(data, GUARD, found[0], shown, found[1])
    if PUBLISH.search(command):
        return refuse(
            data, GUARD, "field-command", command, "This publishes to track/cmd, which commands field turnouts."
        )
    if grant := yardmaster.grant_problem(command, cwd):
        return refuse(data, GUARD, "yardmaster-grant", command, grant)
    flag, session = operating(), str(data.get("session_id") or "")
    acts = "sends a layout command through JMRI" if yardmaster.jmri_write(command) else ""
    acts = acts or ("starts the sensor mimic" if yardmaster.mimic_start(command) else "")
    if acts and not holds_layout(flag, cwd, session):
        holder = f"the flag is held by {flag.by}" if flag else "no one holds the flag"
        return refuse(data, GUARD, "layout-command", command, f"This {acts}; {holder}.")
    if flag is not None and not holds_layout(flag, cwd, session):
        what = host_problem(command, flag, layout_env())
        if what:
            return refuse(data, GUARD, "operating-flag", command, operating_message(what, flag))
    return 0


if __name__ == "__main__":
    sys.exit(main())
