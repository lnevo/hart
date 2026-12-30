#!/usr/bin/env hart-python
"""Stop the shell commands that act on the layout, its hosts, GitHub's main branch or private data, in every session.

Blocks a push to main, any force-push from this repo, a push of every branch, an admin merge (RULES: an id and a Do
instead line each), killall or `pkill -f` on a name shared with other worktrees, `git add` of everything,
a track/cmd publish or a JMRI JSON layout command outside the agent Yardmaster's session (R74) and a command that sends a secret file's name off the Mac (private_paths.py, R4). Submodules keep their own rules.
It also blocks a commit, tag, PR, issue, comment, review or release whose text or body file holds the railroad's private
name (checked by fingerprint, never spelled out); if that check cannot load, publishing is blocked. A running PanelPro
or CATS on this machine blocks nothing: the Mac is expendable, and what matters lives on the Pi (AGENTS.md).

While the Yardmaster flag is set (tools/hosts/operating.sh, R74), outside the agent holder's session (cwd in
.claude/worktrees/<task>), it blocks what reaches the layout hosts (host_control): a deploy to the Pi or Windows,
quitting or starting PanelPro on the Pi, an STS update there, an ssh command to the Pi that touches JMRI, PanelPro,
CATS, java, STS's docker, a shell, a kill or a reboot or opens a shell there, any ssh, scp or rsync with the Windows
box, and, unless speed matching holds it, a new speed-matching job. With the flag clear Windows is open as the Mac is
(R74); the Mac stays open under every flag. An ssh target the text does not show (a variable) counts as a layout host.
HART_GUARD_OPERATING=1 or 0 overrides the flag file, for tests.

In this repo's main checkout it blocks a commit and any checkout, switch or gh pr checkout that moves HEAD off main
(checkout_moves.py; file restores pass): agents work in their own worktree, and edit_guard.py blocks edits there.

This is a guardrail against honest mistakes, not a security boundary: command_line.py splits the line into plain
commands, and what a script, quoted code or a substitution does is not seen.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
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
import block_log  # noqa: E402
import checkout_moves  # noqa: E402
import hook_git  # noqa: E402
import private_paths  # noqa: E402
import subagent_git  # noqa: E402
import yardmaster  # noqa: E402
from block_log import Guard, Rule, refuse  # noqa: E402
from command_line import UNSHOWN, Command, base, commands, ssh_parts  # noqa: E402
from subagent_git import gh_api_writes, gh_words  # noqa: E402

# Commands that publish text: commits, tags, notes, PRs, issues, comments, reviews and releases.
GH_PUBLISHING = {("pr", v) for v in ("create", "edit", "comment", "review", "close", "merge", "reopen")} | {
    ("issue", v) for v in ("create", "edit", "comment", "close", "reopen")
}
GH_PUBLISHING |= {("release", "create"), ("release", "edit"), ("repo", "create"), ("repo", "edit")}
GH_PUBLISHING |= {("gist", "create"), ("label", "create")}
FILE_FLAGS = ("-F", "--file", "--body-file", "--notes-file")
# The operating flag file (tools/hosts/operating.sh) and what it rules out (host_control).
OPERATING_FLAG = os.environ.get("HART_OPERATING_FLAG") or os.path.expanduser("~/.hart_operating")
HOST_SCRIPTS = {"pi_quit_panelpro.sh", "pi_start_panelpro.sh", "pi_sts_update.sh"}
HOST_FLAGS = ("--pi", "--win", "--all")  # sync_hart_package.sh and redeploy_commit.sh: a layout host
# The deploy steps in tools/hosts/deploy/: the entry point's own steps. The ship steps for a host always reach one;
# the gate does with a host flag (it asks the hosts over ssh); the Mac step and staging never do.
DEPLOY_ENTRY = ("sync_hart_package.sh", "redeploy_commit.sh")
DEPLOY_SHIP_HOST = ("ship_pi.sh", "ship_win.sh")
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
    "force-push": Rule(
        "A force-push rewrites history others may have fetched.",
        "git push -u origin HEAD (add a new commit instead of replacing one)",
    ),
    "push-to-main": Rule(
        "A push to main skips the PR and its required check.", f"{AGENT_PUSH} (run the push as its own command)"
    ),
    "admin-merge": Rule(
        "An admin merge skips the required check; that override is the owner's.",
        "gh pr checks N --watch, then gh pr merge N --merge",
    ),
    "private-name": Rule(
        "The repo is public and the text holds the railroad's private name.",
        "the same command with the private name taken out of its text and body file "
        "(an option's value that is also a local file name is read as a file)",
    ),
    "operating-flag": Rule(
        "The Yardmaster flag is set: the layout has a holder, and this session is not its task.",
        "tools/hosts/operating.sh status, and wait for the holder to release it or ask the owner",
    ),
    "yardmaster-grant": Rule(
        "Only the owner grants or takes the Yardmaster flag (R74).", "the owner runs `! tools/hosts/operating.sh ...`"
    ),
    "field-command": Rule(
        "Publishing to the field command topics commands turnouts; only the session that holds the layout does (R74).",
        "ask the owner to hand this task the flag: tools/hosts/operating.sh on --by agent <worktree folder>; "
        "tests use a fake broker",
    ),
    "layout-command": Rule(
        "Only the current Yardmaster commands turnouts, signals or routes (R74).",
        "ask the owner to hand this task the flag: tools/hosts/operating.sh on --by agent <worktree folder>",
    ),
    "guard-error": Rule("The guard failed on this line.", "report the command and this message to the main session"),
    # why: the rule is written in wiki/AGENTS_GIT.md, and this guard holds it
    "kill-shared-name": Rule(
        "A name pattern also stops the same script run by other sessions and worktrees.",
        "kill <PID> (pgrep -fl <your worktree path> lists yours)",
    ),
    "owner-only": Rule(
        "Only the owner runs make mac-launch: it starts the Mac's PanelPro, which connects to the live Pi broker.",
        "ask the owner to run `! make mac-launch` (DRY=1 for the checks alone)",
    ),
    "stage-everything": Rule(
        "Staging everything can take in another session's files, .env.local or credentials.",
        "stage files by name: git add <file> <file>, or make ready (it stages by name)",
    ),
    "main-checkout": Rule(
        "The main checkout stays on main (R6); agents commit, switch branches and check out PRs in their own worktree.",
        "make wt TOPIC=<topic>, then work in .claude/worktrees/<topic>/; to review a PR, gh pr diff N, or "
        "make wt TOPIC=review-N and gh pr checkout N there",
    ),
    "subagent-land": Rule(
        "A subagent, named or not, never lands a PR: its lead lands it (AGENTS.md, Agents; R6).",
        "report `ready #N <head>` to your lead, which runs make land",
    ),
}
GUARD = Guard("main_guard", RULES | private_paths.RULES)
OWNER_ONLY_MAKE = {"mac-launch"}
OWNER_ONLY_SCRIPTS = {"mac_launch.sh"}
LAND_GOALS = {"land", "land-wait", "takeover", "housekeeping"}
LAND_SCRIPTS = {"ship.py": {"land", "land-wait"}, "lanes.py": {"takeover"}, "housekeeping.py": {"run"}}
MERGE_ENDPOINT = re.compile(r"/merges?/?(?:\?.*)?$")
ADD_ALL_CLUSTER = re.compile(r"-[nvfipeNAu]*[Au][nvfipeNAu]*")
# why: git takes a unique prefix of a long option; each pair is the name and its shortest unique prefix
ADD_ALL_LONG = (("--all", 3), ("--update", 3), ("--no-ignore-removal", 13))
ADD_VALUE_OPTS = {"--chmod", "--pathspec-from-file"}
# why: git pathspec magic comes long, :(top,glob), or short, :/ :! :^; exclude-only specs add the rest of the tree
ADD_MAGIC = re.compile(r":(?:\(([^)]*)\)|([/!^]*):?)")
ADD_SHORT = {"/": "top", "!": "exclude", "^": "exclude"}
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


def path_magic(spec: str) -> "tuple[set[str], str]":
    if not (m := ADD_MAGIC.match(spec)):
        return set(), spec
    words = {w.strip() for w in m[1].split(",")} if m[1] is not None else {ADD_SHORT[c] for c in m[2]}
    return words, spec[m.end() :]


def whole_tree(spec: str) -> bool:
    words, path = path_magic(spec)
    if not words <= {"top", "glob", "icase", "literal"}:
        return False
    stars = set() if "literal" in words else {"*", "**"}
    return set(os.path.normpath(path.lstrip("/") or ".").split("/")) <= {".", ".."} | stars


def stages_everything(args: Sequence[str]) -> bool:
    flags: list[str] = []
    specs: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            specs += list(args[i + 1 :])
            break
        if a in ADD_VALUE_OPTS:
            flags.append(a)
            i += 2
            continue
        (flags if a.startswith("-") and a != "-" else specs).append(a)
        i += 1
    from_file = any(f.split("=", 1)[0] == "--pathspec-from-file" for f in flags)
    every = any(
        ADD_ALL_CLUSTER.fullmatch(f) or any(n.startswith(f) and len(f) >= k for n, k in ADD_ALL_LONG) for f in flags
    )
    # why: -N records the names and stages no content
    if not every and any(f == "--intent-to-add" or re.fullmatch(r"-[nvfN]*N[nvfN]*", f) for f in flags):
        return False
    only_excludes = bool(specs) and all("exclude" in path_magic(s)[0] for s in specs)
    return any(whole_tree(s) for s in specs) or only_excludes or (every and not specs and not from_file)


def owner_only(cmd: Command) -> bool:
    head, args = cmd.ran
    return head in OWNER_ONLY_SCRIPTS or (head == "make" and bool(OWNER_ONLY_MAKE & set(args)))


def lands(cmd: Command) -> bool:
    """A landing or another of the lead's jobs: make land, ship.py land, gh pr merge, a merge through gh api."""
    head, args = cmd.ran
    if head == "make":
        return bool(LAND_GOALS & set(args))
    if head in LAND_SCRIPTS and not subagent_git.asks_help(args):
        return next((a for a in args if not a.startswith("-")), "") in LAND_SCRIPTS[head]
    if head != "gh":
        return False
    if gh_words(args, 1) != ["api"]:
        return gh_words(args) == ["pr", "merge"]
    rest = args[args.index("api") + 1 :]
    merges = any(MERGE_ENDPOINT.search(a) for a in rest) or ("graphql" in rest and "merge" in " ".join(rest).lower())
    return merges and gh_api_writes(rest)


def kill_problem(cmd: Command, top: str = "") -> "Found | None":
    head, args = cmd.program, cmd.args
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

    @property
    def win(self) -> str:
        return self.values.get("HART_WIN_SSH", "").split("@")[-1].lower()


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


def speedmatch_args(head: str, args: list[str], assigned: Mapping[str, str]) -> list[str]:
    """speedmatch.py's own words, run directly or by `make speedmatch ARGS=...`; [] for any other command."""
    if head == "speedmatch.py":
        return args
    if head != "make" or "speedmatch" not in args:
        return []
    given = [a[len("ARGS=") :] for a in args if a.startswith("ARGS=")] or [assigned.get("ARGS", "")]
    return given[-1].split()


def expand_vars(word: str, values: Mapping[str, str]) -> str:
    """`word` with $NAME and ${NAME} replaced where `values` knows NAME; unknown ones stay as written."""
    return re.sub(r"\$\{?(\w+)\}?", lambda m: values.get(m.group(1), m.group(0)), word)


def ssh_problem(cmd: Command, values: Mapping[str, str], env: LayoutEnv) -> str | None:
    """An ssh command to a layout host that touches the layout software or opens a shell there, or None.
    A target the text does not show counts as a layout host, as does any target with no hart.env."""
    target, words = ssh_parts(cmd.args)
    host = re.sub(r"^ssh://|:\d+$", "", expand_vars(target, values)).split("@")[-1].lower()
    if env.win and host == env.win:
        return f"an ssh command to the Windows box ({target}), where agents do nothing while the flag is set"
    if (guessed := not (UNSHOWN.search(host) or host in env.hosts)) and env.private:
        return None
    why = "\ntools/env/hart.env is missing or incomplete, so any ssh target counts as a layout host." if guessed else ""
    if not words:
        return f"an ssh shell on {target}, which runs whatever it reads{why}"
    if REMOTE_TOUCH.search("\n".join((" ".join(words), cmd.stdin))):
        return f"an ssh command to {target} that touches the layout software{why}"
    return None


def copy_hosts(args: Sequence[str], values: Mapping[str, str]) -> set[str]:
    # why: an operand names a host by a colon before its first slash, or as a scp:// or rsync:// URL
    words = [re.sub(r"^(scp|rsync)://([^/]+)", r"\2:", expand_vars(a, values)) for a in args if not a.startswith("-")]
    heads = [w.split("/", 1)[0] for w in words]
    return {h.split(":", 1)[0].split("@")[-1].lower() for h in heads if ":" in h}


def host_control(cmd: Command, flag: OperatingFlag, env: LayoutEnv) -> str | None:
    """What this command reaches on a layout host while the operating flag `flag` is set, or None: a host
    deploy, a Pi PanelPro or STS script, an ssh command to the Pi or Windows that touches the layout software,
    or (under the owner's flag) a new speed-matching job."""
    head, args = cmd.ran
    if found := deploy_problem(head, args, cmd.assigned):
        return found
    drops = head == "drop_job.sh" and args and args[0] not in ("--fetch", "--kill", "-h", "--help")
    if flag.by != "speedmatch" and (drops or speedmatch_sends(speedmatch_args(head, args, cmd.assigned))):
        return f"a speed-matching job while {flag.by} holds the layout"
    values = {**env.values, **cmd.assigned}
    if head == "ssh":
        return ssh_problem(cmd, values, env)
    hosts = copy_hosts([a + ":" for a in args] if head == "sftp" else args, values)
    if head in ("scp", "rsync", "sftp") and env.win and env.win in hosts:
        return f"a {head} copy with the Windows box, where agents do nothing while the flag is set"
    return None


def host_problem(found: Sequence[Command], flag: OperatingFlag, env: LayoutEnv) -> str | None:
    """The first command that host_control blocks, or None."""
    return next((what for cmd in found if (what := host_control(cmd, flag, env))), None)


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


def publishes(words: Sequence[str]) -> bool:
    call = git_call(words)
    if call:
        return call[1] in ("commit", "tag", "notes", "merge", "revert", "cherry-pick")
    if not words or base(words[0]) != "gh":
        return False
    verbs = gh_words(list(words[1:]))
    return tuple(verbs) in GH_PUBLISHING or (
        verbs[:1] == ["api"] and gh_api_writes(list(words[words.index("api") + 1 :]))
    )


def private_name_problem(words: Sequence[str], text: str, cwd: str) -> str | None:
    """A publishing command's message (its text and what feeds it) or body file holding the name."""
    if not publishes(words):
        return None
    try:
        if contains_private_name(text):
            return "the private name in a commit, tag, PR, issue or release text"
    except Exception as err:  # noqa: BLE001 - any failure to load the check blocks publishing
        return f"the private-name check could not load ({err})"
    for value in words[1:] if not git_call(words) and gh_words(list(words[1:]), 1) == ["gist"] else file_values(words):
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


GIT_VALUES = set("-c --git-dir --work-tree --namespace --config-env --attr-source --shallow-file".split())


def git_call(words: Sequence[str]) -> tuple[str | None, str, list[str]] | None:
    """Return (extra -C dir, subcommand, args after it), or None for anything but git."""
    if not words or base(words[0]) != "git":
        return None
    i, where = 1, None
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            where = os.path.join(where or "", os.path.expanduser(words[i + 1]))
            i += 2
        elif words[i] in GIT_VALUES:
            i += 2
        else:
            i += 1
    if i >= len(words):
        return None
    return where, words[i], words[i + 1 :]


# why: factory/ship.py stays when worktrees.py goes; the two old paths cover a checkout from either side of the W5 move
WORKTREE_TOOLS = (
    os.path.join("factory", "ship.py"),
    os.path.join("factory", "agent", "worktrees.py"),
    os.path.join("tools", "agent", "worktrees.py"),
)


def common_dir(path: str) -> str:
    """The real git common dir of `path` (git may print it relative to `path`), shared by linked worktrees, or ""."""
    return os.path.realpath(os.path.join(path, c)) if (c := git(path, "rev-parse", "--git-common-dir")) else ""


def main_checkout(target: str) -> bool:
    """True when `target` is in the main checkout (not a worktree) of a repo using agent worktrees."""
    git_dir, common = git(target, "rev-parse", "--absolute-git-dir"), common_dir(target)
    if not git_dir or os.path.realpath(git_dir) != common:
        return False
    top = git(target, "rev-parse", "--show-toplevel")
    return bool(top) and any(os.path.exists(os.path.join(top, tool)) for tool in WORKTREE_TOOLS)


Found = tuple[str, str]


def in_project(target: str, project: str) -> bool:
    """False when `target` is in another repo (a submodule or clone); a linked worktree shares its git common dir."""
    return not (project and (mine := common_dir(target)) and (theirs := common_dir(project)) and mine != theirs)


def main_of(cwd: str) -> str:
    common = common_dir(cwd)
    return os.path.dirname(common) if common else ""


def in_repo(target: str, root: str) -> bool:
    path, top = os.path.realpath(target), os.path.realpath(root) if root else ""
    return not root or path == top or path.startswith(top + os.sep) or common_dir(path) == common_dir(root)


def message_text(found: Sequence[Command], at: int) -> str:
    # why: the message may stand in the command, in what is piped to it, or in a variable set before it
    held = [c for c in found[:at] if not c.words]
    while at >= 0:
        held.append(found[at])
        at = at - 1 if found[at].piped else -1
    return "\n".join(f"{c.text}\n{c.stdin}" for c in held)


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
        return "push-to-main"
    if any(r.split(":")[-1] in ("main", "refs/heads/main") for r in refs):
        return "push-to-main"
    if on_main(target, branched) and (not refs or any(r.split(":")[-1] == "HEAD" for r in refs)):
        return "push-to-main"
    return None


def git_problems(cmd: Command, cwd: str, project: str, left: set[str]) -> Iterator[Found]:
    """What a git or gh command does to main or the main checkout. `left` holds the git dirs of the checkouts that an
    earlier command of the line put on a new branch."""
    call = git_call(cmd.words)
    folder, sub, args = call if call else (None, "", [])
    target = os.path.join(cmd.where or cwd, folder or "")
    # why: a folder the line does not show ($D, cd -) is not taken for the main checkout; a push counts in the cwd
    shown = not UNSHOWN.search(folder or "") and (cmd.where is not None or os.path.isabs(folder or ""))
    if sub == "push" and in_project(target, project):
        if found := push_problem(target, args, git(target, "rev-parse", "--absolute-git-dir") in left):
            every = {"--all", "--mirror"} & set(args)
            yield found, "A push of every branch also pushes main and stale branches." if every else ""
    # why: git stage is a built-in alias of git add
    if sub in ("add", "stage") and shown and stages_everything(args) and in_repo(target, main_of(project)):
        yield "stage-everything", ""
    what = "a commit" if sub == "commit" else ""
    if sub in checkout_moves.NEW_BRANCH:
        what = checkout_moves.switch_problem(target, sub, args)
        if checkout_moves.new_head(sub, args) == "a new branch":
            left.add(git(target, "rev-parse", "--absolute-git-dir"))
    elif cmd.program == "gh" and checkout_moves.gh_pr_checkout(cmd.words):
        what = "a gh pr checkout"
    if what and shown and not checkout_moves.own_clone() and main_checkout(target) and in_project(target, project):
        yield "main-checkout", f"{what[0].upper()}{what[1:]} in the main checkout, which stays on main (R6)."


def repo_problems(found: Sequence[Command], cwd: str, project: str) -> Iterator[Found]:
    # why: every finding, not the first: decide skips one whose id has no registry row and goes on
    left: set[str] = set()
    for at, cmd in enumerate(found):
        yield from git_problems(cmd, cwd, project, left)
        if named := private_name_problem(cmd.words, message_text(found, at), cmd.where or cwd):
            yield "private-name", f"{named[0].upper()}{named[1:]}: the repo is public."
        admin = any(w == "--admin" or w.startswith("--admin=") for w in cmd.words)
        if admin and cmd.program == "gh" and gh_words(cmd.args) == ["pr", "merge"]:
            yield "admin-merge", ""


def line_problems(found: Sequence[Command], cwd: str = "", agent: str = "") -> Iterator[Found]:
    top = git(cwd, "rev-parse", "--show-toplevel") if cwd and any(c.program == "pkill" for c in found) else ""
    for cmd in found:
        if kill := kill_problem(cmd, top):
            yield kill
        if owner_only(cmd):
            yield "owner-only", ""
        # why: the payload carries agent_id only inside a subagent; the agent frontmatter hook covers named agents
        if agent and lands(cmd):
            yield "subagent-land", ""
    if secret := private_paths.problem(found):
        yield secret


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
    session, agent = str(data.get("session_id") or ""), str(data.get("agent_id") or "")
    for rule, why in findings(commands(command, cwd), cwd, project, session, agent):
        # why: an id with no registry row is noted and skipped, so the checks after it still run
        if block_log.listed(rule, GUARD.hook):
            return refuse(data, GUARD, rule, "" if rule == "private-name" else command, why)
    return 0


def findings(found: Sequence[Command], cwd: str, project: str, session: str, agent: str = "") -> Iterator[Found]:
    yield from line_problems(found, cwd, agent)
    yield from repo_problems(found, cwd, project)
    if grant := yardmaster.grant_problem(found, cwd):
        yield "yardmaster-grant", grant
    flag = operating()
    if holds_layout(flag, cwd, session):
        return
    if yardmaster.field_publish(found):
        yield "field-command", f"This publishes to {yardmaster.FIELD_TOPIC}, which commands field turnouts."
    act = "sends a layout command through JMRI" if yardmaster.layout_write(found) else ""
    act = act or ("starts the sensor mimic" if yardmaster.mimic_start(found) else "")
    if act:
        holder = f"the flag is held by {flag.by}" if flag else "no one holds the flag"
        yield "layout-command", f"This {act}; {holder}."
    if flag is not None and (what := host_problem(found, flag, layout_env())):
        yield "operating-flag", operating_message(what, flag)


if __name__ == "__main__":
    sys.exit(main())
