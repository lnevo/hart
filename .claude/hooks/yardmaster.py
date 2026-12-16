from __future__ import annotations

import datetime
import json
import os
import re
import subprocess

import shell_parse
from shell_parse import base

TASK = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
OWNER_RUNS = (
    "only the owner grants, hands over or takes the Yardmaster flag. Ask the owner to run it in this session "
    "themselves: `! tools/hosts/operating.sh {args}`"
)
FLAG_NAMES = re.compile(r"\.hart_operating|HART_OPERATING_FLAG")
READERS = {"cat", "ls", "stat", "head", "tail", "grep", "rg", "test", "[", "wc", "file"}
WRITES_FILE = re.compile(r"(?<![0-9&])>(?!&)|\d>(?!&)")
COPIERS = {"cp", "mv", "ln", "install", "rsync", "ditto", "tee", "dd", "scp"}
LAYOUT_PATH = re.compile(r"/json/(turnouts?|signal\w*|routes?|lights?)\b", re.I)
# why: httpie and xh items (state:=4) make the request a POST
WRITE_MARK = re.compile(
    r"\b(POST|PUT)\b"
    r"|\s-[A-Za-z]*[dF]\b|--data|--form|--json|--post-(data|file)|--body-(data|file)|--upload-file|\s-T\b"
    r"|requests\.\w+|urlopen|\bdata\s*="
    r"|\s[\w.-]+(:=|==?)\S",
    re.I,
)


# why: D1215-b8e3: the owner's typed prompt is the grant; only the UserPromptSubmit hook writes this log
GRANT_PHRASE = re.compile(r"^\s*yardmaster agent:\s*([A-Za-z0-9._][A-Za-z0-9._-]*)\s*$", re.I | re.M)
GRANT_MINUTES = 30
LOG_NAMES = re.compile(r"yardmaster-(approvals|attempts)|HART_YARDMASTER_(APPROVALS|ATTEMPTS)", re.I)
ASK_OWNER = 'the owner types "yardmaster agent: {task}" in this session, then this session runs ' + (
    "`tools/hosts/operating.sh on --by agent {task} --approved <at>` with that grant's time"
)


def approvals_path() -> str:
    return os.environ.get("HART_YARDMASTER_APPROVALS") or os.path.expanduser("~/.cache/hart/yardmaster-approvals.jsonl")


def attempts_path() -> str:
    return os.environ.get("HART_YARDMASTER_ATTEMPTS") or os.path.expanduser("~/.cache/hart/yardmaster-attempts.jsonl")


def _append(path: str, record: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).astimezone()


def record_grant(raw: str) -> str | None:
    # why: UserPromptSubmit logs the owner's `yardmaster agent: <task>` prompt; returns the task or None
    data = json.loads(raw or "{}")
    prompt = str(data.get("prompt") or "") if isinstance(data, dict) else ""
    found = GRANT_PHRASE.search(prompt)
    if not found or not data.get("session_id"):
        return None
    at = _now().isoformat(timespec="seconds")
    record = {"at": at, "session": str(data["session_id"]), "task": found.group(1), "excerpt": prompt[:120]}
    _append(approvals_path(), record)
    return found.group(1)


def record_attempt(session: str, what: str) -> None:
    try:
        _append(attempts_path(), {"at": _now().isoformat(timespec="seconds"), "session": session, "what": what[:300]})
    except OSError:
        pass  # why: the refusal stands whether or not the record is written


def fresh_grant(session: str, task: str, approved: str) -> bool:
    # why: a grant counts for this session, this task and its own `at`, under GRANT_MINUTES old
    if not session or not task or not approved:
        return False
    try:
        with open(approvals_path(), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return False
    now = _now()
    for line in lines:
        try:
            rec = json.loads(line)
            at = datetime.datetime.fromisoformat(rec["at"])
        except (ValueError, KeyError, TypeError):
            continue
        if (rec.get("session"), rec.get("task"), rec.get("at")) != (session, task, approved):
            continue
        if datetime.timedelta(0) <= now - at <= datetime.timedelta(minutes=GRANT_MINUTES):
            return True
    return False


def _granted_on(args: list[str], session: str) -> bool:
    # why: `on --by agent T --approved AT ...` passes only with a fresh grant from this session
    if args[:3] != ["on", "--by", "agent"] or len(args) < 6 or args[4] != "--approved":
        return False
    return bool(TASK.fullmatch(args[3])) and fresh_grant(session, args[3], args[5])


def jmri_write(command: str) -> bool:
    return bool(LAYOUT_PATH.search(command) and WRITE_MARK.search(command))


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


def grant_problem(command: str, cwd: str, session: str = "") -> str | None:
    # why: no session (a subagent) never matches a grant
    if LOG_NAMES.search(command):
        record_attempt(session, command)
        return "this names the Yardmaster approvals log, which only the owner's typed prompt writes (D1215-b8e3)"
    if "operating.sh" not in command and not FLAG_NAMES.search(command):
        return None
    try:
        commands = shell_parse.spelled_commands(command)
    except shell_parse.ParseError:
        return "a command the guard cannot read names operating.sh or the flag file; " + OWNER_RUNS.format(args="...")
    own = session_task(cwd)
    for cmd in commands:
        if problem := _command_problem(cmd, command, own, session):
            return problem
    return None


def _command_problem(cmd, command: str, own: str, session: str) -> str | None:
    words = list(cmd.words)
    names = [base(w) for w in words]
    if FLAG_NAMES.search(" ".join(words) + " " + " ".join(f"{k}={v}" for k, v in cmd.assigned.items())):
        if not names or names[0] not in READERS or WRITES_FILE.search(command):
            return "this writes the Yardmaster flag file; " + OWNER_RUNS.format(args="...")
    if "operating.sh" not in names and not any("operating.sh" in w for w in words):
        return None
    if names[0] in READERS and not WRITES_FILE.search(command):
        return None
    if (
        cmd.from_input
        or (names and names[0] in COPIERS)
        or any(n != "operating.sh" and "operating.sh" in w for n, w in zip(names, words))
    ):
        return "this copies, renames or feeds operating.sh; " + OWNER_RUNS.format(args="...")
    at = names.index("operating.sh")
    return _args_problem(words[at + 1 :], own, session)


def _args_problem(args: list[str], own: str, session: str) -> str | None:
    if args[:3] == ["on", "--by", "agent"]:
        if _granted_on(args, session):
            return None
        task = args[3] if len(args) > 3 else "<task>"
        return "no fresh owner grant for this session and task; " + ASK_OWNER.format(task=task)
    if not _allowed(args, own):
        joined = " ".join(args)
        return f"`operating.sh {joined}` is not this session's to run; " + OWNER_RUNS.format(args=joined)
    return None
