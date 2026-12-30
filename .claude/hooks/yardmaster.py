from __future__ import annotations

import os
import re
from collections.abc import Sequence

import hook_git
from command_line import Command, with_remote

TASK = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
OWNER_RUNS = (
    "only the owner grants, hands over or takes the Yardmaster flag. Ask the owner to run it in this session "
    "themselves: `! tools/hosts/operating.sh {args}`"
)
FLAG_FILE = re.compile(r"\.hart_operating|\$\{?HART_OPERATING_FLAG")
CHANGES_ITS_FILES = {"mv", "rm", "unlink", "tee", "touch", "truncate"}
COPIES_TO_LAST = {"cp", "ln", "install", "rsync", "ditto", "scp"}
SED_IN_PLACE = re.compile(r"-[A-Za-z]*[iI].*|--in-place.*")
# why: the option that names the file each of these writes; its value is attached or the next word
OUTPUT_OPTION = {
    "sort": re.compile(r"-[A-Za-z]*o|--output"),
    "curl": re.compile(r"-[A-Za-z]*o|--output"),
    "wget": re.compile(r"-[A-Za-z]*O|--output-document"),
    "dd": re.compile(r"of="),
}
READS = (
    "reading operating.sh or the flag file passes, and so do operating.sh status, guard and off --by agent <this "
    "session's task> (the operating-flag skill); "
)
HTTP_CLIENTS = {"curl", "wget", "http", "https", "xh"}
FIELD_TOPIC = "track/cmd"
LAYOUT_PATH = re.compile(r"/json/(turnouts?|signal\w*|routes?|lights?)\b", re.I)
# why: httpie and xh items (state:=4) make the request a POST
WRITE_MARK = re.compile(
    r"\s-[A-Za-z]*[dF]\b|\s-T\b|\s-[A-Za-z]*X(POST|PUT)\b"
    r"|(?i:\b(POST|PUT)\b|--data|--form|--json|--post-(data|file)|--body-(data|file)|--upload-file"
    r"|requests\.\w+|urlopen|\bdata\s*="
    r"|\s[\w.-]+(:=|==?)\S)"
)


def jmri_write(command: str) -> bool:
    return bool(LAYOUT_PATH.search(command) and WRITE_MARK.search(command))


def layout_write(found: Sequence[Command]) -> bool:
    return any(c.program in HTTP_CLIENTS and jmri_write(" ".join(c.words)) for c in with_remote(found))


def field_publish(found: Sequence[Command]) -> bool:
    return any(c.program == "mosquitto_pub" and FIELD_TOPIC in " ".join(c.words) for c in with_remote(found))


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


MIMIC = {"lcos_mqtt_mimic.py", "mimic_bus.py", "mimic_http.py"}


def mimic_start(found: Sequence[Command]) -> bool:
    return any(c.ran[0] in MIMIC for c in found)


def files_written(cmd: Command) -> list[str]:
    name, args = cmd.program, cmd.args
    files = [a for a in args if not a.startswith("-")]
    if name in OUTPUT_OPTION:
        files = [" ".join(args[k : k + 2]) for k, a in enumerate(args) if OUTPUT_OPTION[name].match(a)]
    elif name in COPIES_TO_LAST:
        files = files[-1:]
    elif name not in CHANGES_ITS_FILES and not (name == "sed" and any(SED_IN_PLACE.fullmatch(a) for a in args)):
        files = []
    return [*cmd.writes, *files]


def grant_problem(found: Sequence[Command], cwd: str) -> str | None:
    for cmd in found:
        script, args = cmd.ran
        if any(FLAG_FILE.search(name) for name in files_written(cmd)):
            return READS + OWNER_RUNS.format(args="...")
        # why: a speedmatch holder is cleared by drop_job.sh itself or by the owner (--owner), never by an agent
        own = (task := session_task(cwd)) and args == ["off", "--by", "agent", task]
        if script == "operating.sh" and args[:1] not in (["status"], ["guard"]) and not own:
            return READS + OWNER_RUNS.format(args=" ".join(args) or "...")
    return None
