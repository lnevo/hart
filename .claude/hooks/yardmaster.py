from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from urllib.parse import unquote

import acts
import hook_git
import shell_parse
from shell_parse import base

TASK = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
OWNER_RUNS = (
    "only the owner grants, hands over or takes the Yardmaster flag. Ask the owner to run it in this session "
    "themselves: `! tools/hosts/operating.sh {args}`"
)
# why: the raw text, no parsing: a command that names one of these is refused unless all of it is a listed form.
# why: known limit: a name built from pieces, a glob, an escape or a variable is not matched. The Mac's file system
# why: ignores case, so the names do too
FLAG_NAMES = re.compile(r"\.hart_operating|HART_OPERATING_FLAG", re.I)
SCRIPT_NAME = re.compile(r"operating\.sh", re.I)
ALONE = (
    "a command that names operating.sh or the flag file runs only alone and in a listed form: operating.sh status, "
    "guard <word> or off --by agent <this session's task>, or a cat, git grep -n, git log or git diff of operating.sh "
    "with no quotes, redirect, pipe or second command (the operating-flag skill); "
)
LAYOUT_PATH = re.compile(r"/json/(turnouts?|signal\w*|routes?|lights?)\b", re.I)
# why: httpie and xh items (state:=4) make the request a POST
WRITE_MARK = re.compile(
    r"\b(POST|PUT)\b"
    r"|\s-[A-Za-z]*[dF]\b|--data|--form|--json|--post-(data|file)|--body-(data|file)|--upload-file|\s-T\b"
    r"|requests\.\w+|urlopen|\bdata\s*="
    r"|\s[\w.-]+(:=|==?)\S",
    re.I,
)


def jmri_write(command: str) -> bool:
    return bool(LAYOUT_PATH.search(command) and WRITE_MARK.search(command))


def layout_write(command: str) -> bool:
    # why: the act, not the text: an HTTP client's words or an interpreter's code; a heredoc for cat or a file is not
    found = acts.commands(command)
    if any(jmri_write(acts.with_input(found, cmd, acts.own_text(cmd))) for cmd in found):
        return True
    return jmri_write(command) and acts.unresolved(command)


def _git_common(path: str) -> str:
    out = hook_git.git(path, "rev-parse", "--path-format=absolute", "--git-common-dir", timeout=5)
    return os.path.realpath(out) if out else ""


def repo_root() -> str:
    common = _git_common(os.path.dirname(os.path.realpath(__file__)))
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not common and project:
        common = _git_common(project)
    return os.path.dirname(common) if common.endswith("/.git") else ""


# why: tests name the main checkout; None reads it from git, never from the cwd
ROOT = None


def session_task(cwd: str) -> str:
    if not cwd or not os.path.isdir(cwd):
        return ""
    root = ROOT if ROOT is not None else repo_root()
    if not root:
        return ""
    trees = os.path.join(os.path.realpath(root), ".claude", "worktrees") + os.sep
    real = os.path.realpath(cwd) + os.sep
    if not real.startswith(trees):
        return ""
    task = real[len(trees) :].split(os.sep, 1)[0]
    return task if TASK.fullmatch(task) else ""


def session_holds(flag_path: str, since: str, session_id: str) -> bool:
    if not session_id:
        return False
    record = flag_path + ".session"
    want = f"since={since}\nsession={session_id}\n"
    try:
        with open(record, encoding="utf-8") as fh:
            held = fh.read()
        if held.startswith(f"since={since}\n"):
            return held == want
    except FileNotFoundError:
        pass
    except OSError:
        return False
    tmp = f"{record}.{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(want)
        os.replace(tmp, record)
        with open(record, encoding="utf-8") as fh:
            return fh.read() == want
    except OSError:
        return False


def holds_layout(flag: object, cwd: str, session_id: str, flag_path: str) -> bool:
    task = getattr(flag, "task", "")
    if getattr(flag, "by", "") != "agent" or not TASK.fullmatch(task or ""):
        return False
    return session_task(cwd) == task and session_holds(flag_path, getattr(flag, "since", ""), session_id)


MIMIC = re.compile(r"(lcos_mqtt_mimic|mimic_bus|mimic_http)(\.py)?")
PYTHON = re.compile(r"(hart-)?python[0-9.]*")
LAUNCHERS = re.compile(rf"{PYTHON.pattern}|uv|pipx|env|exec|nohup|caffeinate")


def mimic_start(command: str) -> bool:
    return "mimic" in command and _starts(command, MIMIC)


def _starts(
    command: str,
    script: re.Pattern[str],
    harmless: Callable[[shell_parse.SimpleCommand], bool] = lambda cmd: False,
) -> bool:
    try:
        commands = shell_parse.spelled_commands(command)
    except shell_parse.ParseError:
        return True
    for cmd in commands:
        names = [base(w) for w in cmd.words]
        if not names or harmless(cmd):
            continue
        if script.fullmatch(names[0]):
            return True
        if LAUNCHERS.fullmatch(names[0]) and any(script.fullmatch(n) for n in names[1:]):
            return True
    return False


# why: R74's one exception: tools/mqtt/signal_debug.py alone sends to a signal topic, for the layout's agent holder
SIGNAL_DEBUG = re.compile(r"signal_debug(\.py)?")
SIGNAL_TOPIC = re.compile(r"track/(signal|bridge/sml_)")
PUBLISHERS = {"mosquitto_pub", "mosquitto_rr"}
MQTT_JS = {"mqtt", "mqtt_pub", "npx"}
MQTT_JS_SEND = re.compile(r"(?<![\w-])mqtt(@\S+)?\s+pu|mqtt_pub")
CURL_URL = re.compile(r"mqtts?://", re.I)
CURL_DATA = re.compile(r"(?:^|\s)(-[A-Za-z]*[dT]|--(da|js|up))")
PUBLISH_WORD = re.compile(r"mosquitto_(pub|rr)|publish|set_retained|mosquitto_cli|--remove-retained")
# why: it clears every retained topic its filter matches, and a filter such as track/# names no signal topic
CLEARERS = {"mosquitto_sub", "mosquitto_rr"}
CLEARS = re.compile(r"mosquitto_(sub|rr)\b.*--remove-retained", re.S)


def names_a_send(text: str) -> bool:
    curl = CURL_URL.search(text) and CURL_DATA.search(text)
    return bool(PUBLISH_WORD.search(text) or MQTT_JS_SEND.search(text) or curl)


def mqtt_send(found: Sequence[shell_parse.SimpleCommand], cmd: shell_parse.SimpleCommand) -> tuple[str, bool]:
    # why: a command's text and whether it is itself an MQTT sender; inline code is given back for its reader to judge
    # why: the parser reads npx mqtt@5 as the program mqtt@5
    name = acts.program(cmd).split("@")[0]
    if name not in PUBLISHERS | MQTT_JS | {"curl"}:
        return acts.with_input(found, cmd, acts.inline_code(cmd)), False
    # why: curl decodes %2F in the topic
    text = unquote(acts.with_input(found, cmd, " ".join(cmd.words)))
    if name == "curl":
        sends = bool(CURL_URL.search(text) and CURL_DATA.search(text))
    else:
        sends = name in PUBLISHERS or bool(MQTT_JS_SEND.search(text))
    return (text, True) if sends else ("", False)


# why: these modules read or import a file they are given and never run its main
CHECKERS = {("-m", "ruff"), ("-m", "py_compile"), ("-m", "unittest")}


def _checks(cmd: shell_parse.SimpleCommand) -> bool:
    return bool(cmd.words) and bool(PYTHON.fullmatch(base(cmd.words[0]))) and tuple(cmd.words[1:3]) in CHECKERS


def signal_test(command: str) -> bool:
    if "signal_debug" not in command:
        return False
    return _starts(command, SIGNAL_DEBUG, _checks) or any(
        SIGNAL_DEBUG.search(acts.inline_code(cmd)) for cmd in acts.commands(command) if not _checks(cmd)
    )


def signal_publish(command: str) -> bool:
    found = acts.commands(command)
    for cmd in found:
        text, direct = mqtt_send(found, cmd)
        if SIGNAL_TOPIC.search(text) and (direct or names_a_send(text)):
            return True
        if acts.program(cmd) in CLEARERS:
            text = acts.with_input(found, cmd, " ".join(cmd.words))
        if CLEARS.search(text):
            return True
    if CLEARS.search(command) and acts.unresolved(command):
        return True
    return bool(SIGNAL_TOPIC.search(command)) and names_a_send(command) and acts.unresolved(command)


def _script() -> str:
    root = os.path.realpath(found) if (found := ROOT if ROOT is not None else repo_root()) else ""
    tree = rf"(?:{re.escape(root)}/(?:\.claude/worktrees/{TASK.pattern}/)?)?" if root else ""
    return rf"{tree}tools/hosts/operating\.sh"


def _listed(command: str, script: str, own_task: str) -> bool:
    # why: a speedmatch holder is cleared by drop_job.sh itself or by the owner (--owner), never by an agent
    clear = rf"|off --by agent {re.escape(own_task)}" if own_task else ""
    word = r"[A-Za-z0-9_][\w./-]*"
    acts_on = rf"{script} (?:status|guard {word}{clear})"
    reads = (
        rf"cat {script}|git grep -n (?:{word} )?{script}|git grep -n operating\.sh"
        rf"|git log(?: --oneline)?(?: -\d+)?(?: --)? {script}|git diff(?: --stat)?(?: {word})?(?: --)? {script}"
    )
    return bool(re.fullmatch(rf"{acts_on}|{reads}", command, re.ASCII)) and not FLAG_NAMES.search(command)


def grant_problem(command: str, cwd: str) -> str | None:
    if not SCRIPT_NAME.search(command) and not FLAG_NAMES.search(command):
        return None
    script = _script()
    if _listed(command, script, session_task(cwd)):
        return None
    run = re.fullmatch(rf"{script}((?: [\w./-]+)*)", command, re.ASCII)
    return ALONE + OWNER_RUNS.format(args=run[1].strip() if run and run[1] else "...")
