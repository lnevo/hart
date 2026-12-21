from __future__ import annotations

import os
import re
import subprocess

import acts
import shell_parse
from shell_parse import base

TASK = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
OWNER_RUNS = (
    "only the owner grants, hands over or takes the Yardmaster flag. Ask the owner to run it in this session "
    "themselves: `! tools/hosts/operating.sh {args}`"
)
FLAG_NAMES = re.compile(r"\.hart_operating|HART_OPERATING_FLAG")
READERS = {"cat", "ls", "stat", "head", "tail", "grep", "rg", "test", "[", "wc", "file"}
# why: bash's [[ evaluates the operands of -eq, -v and the like as arithmetic, and an array subscript there runs $(...)
DOUBLE_TEST_EVAL = {"-eq", "-ne", "-lt", "-le", "-gt", "-ge", "-v", "-R"}
COPIERS = {"cp", "mv", "ln", "install", "rsync", "ditto", "tee", "dd", "scp"}
SOURCES = {"source", "."}
CONTENT = {"sed", "awk", "tr", "cut", "git", "base64", "xxd"}  # why: with a redirect to a file, a copy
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
    try:
        out = subprocess.run(
            ["git", "-C", path, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return os.path.realpath(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else ""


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


def _allowed(args: list[str], own_task: str) -> bool:
    if not args or args[0] in ("status", "guard", "-h", "--help"):
        return True
    if args[0] != "off":
        return False
    rest = args[1:]
    # why: a speedmatch holder is cleared by drop_job.sh itself or by the owner (--owner), never by an agent
    return len(rest) == 3 and rest[:2] == ["--by", "agent"] and bool(own_task) and rest[2] == own_task


MIMIC = re.compile(r"(lcos_mqtt_mimic|mimic_bus|mimic_http)(\.py)?")
LAUNCHERS = re.compile(r"python[0-9.]*|uv|pipx|env|exec|nohup|caffeinate")


def mimic_start(command: str) -> bool:
    if "mimic" not in command:
        return False
    try:
        commands = shell_parse.spelled_commands(command)
    except shell_parse.ParseError:
        return True
    for cmd in commands:
        names = [base(w) for w in cmd.words]
        if not names:
            continue
        if MIMIC.fullmatch(names[0]):
            return True
        if LAUNCHERS.fullmatch(names[0]) and any(MIMIC.fullmatch(n) for n in names[1:]):
            return True
    return False


def _script_args(cmd: shell_parse.SimpleCommand) -> list[str] | None:
    # why: operating.sh run as the program, a shell's script or sourced (bash or . tools/hosts/operating.sh on)
    words = list(cmd.words)
    if acts.program(cmd) == "operating.sh":
        return words[1:]
    if acts.program(cmd) in shell_parse.SHELLS | SOURCES:
        ops = shell_parse.operands(words[1:])[0]
        if ops and base(ops[0]) == "operating.sh":
            return ops[1:]
    return None


def _reads(name: str, words: list[str]) -> bool:
    evals = any(w in DOUBLE_TEST_EVAL or "$(" in w or "`" in w or "$[" in w for w in words[1:])
    return name in READERS or (name == "[[" and not evals)


def _grant_act(cmd: shell_parse.SimpleCommand, own: str) -> str | None:
    words, name = list(cmd.words), acts.program(cmd)
    names = {base(w) for w in words[1:]}
    if any(FLAG_NAMES.search(f"{k}={v}") for k, v in cmd.assigned.items()):
        return "this points the Yardmaster flag at another file; " + OWNER_RUNS.format(args="...")
    hits = any(FLAG_NAMES.search(w) or (name == "[[" and "operating.sh" in w) for w in words[1:])
    flag_named = hits and not _reads(name, words)
    written = acts.written_files(words)
    if any(FLAG_NAMES.search(t) or base(t) == "operating.sh" for t in written) or flag_named:
        return "this writes the Yardmaster flag file or operating.sh; " + OWNER_RUNS.format(args="...")
    copies = name in COPIERS or (name in READERS | CONTENT and written)
    if "operating.sh" in names and copies:
        return "this copies or renames operating.sh; " + OWNER_RUNS.format(args="...")
    code = acts.inline_code(cmd)
    if code and ("operating.sh" in code or FLAG_NAMES.search(code)):
        return "this code runs operating.sh or writes the flag file; " + OWNER_RUNS.format(args="...")
    args = _script_args(cmd)
    if args is None:
        return None
    if cmd.from_input:
        return "this feeds operating.sh words the guard cannot see; " + OWNER_RUNS.format(args="...")
    if not _allowed(args, own):
        return f"`operating.sh {' '.join(args)}` is not this session's to run; " + OWNER_RUNS.format(
            args=" ".join(args)
        )
    return None


def grant_problem(command: str, cwd: str) -> str | None:
    if "operating.sh" not in command and not FLAG_NAMES.search(command):
        return None
    own = session_task(cwd)
    found = next((found for cmd in acts.commands(command) if (found := _grant_act(cmd, own))), None)
    if not found and acts.unresolved(command):
        return "a command the guard cannot read names operating.sh or the flag file; " + OWNER_RUNS.format(args="...")
    return found
