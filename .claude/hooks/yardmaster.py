from __future__ import annotations

import os
import re

import acts
import hook_git
import shell_parse
import shell_scan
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
    "a line that only reads operating.sh passes (cat, grep, git show and the like, pipes included); any other command "
    "that names it or the flag file runs only alone and in a listed form: operating.sh status, guard <word> or "
    "off --by agent <this session's task> (the operating-flag skill); "
)
READERS = frozenset(
    "cat head tail grep egrep fgrep rg wc nl cut tr ls stat diff cmp shasum sha256sum md5 echo true cd pwd sed git find".split()
)
GIT_READS = frozenset("show log diff grep blame ls-files ls-tree cat-file rev-parse".split())
QUIET = re.compile(r"(?<=\s)(?:2>&1|[12&]?> ?/dev/null)(?=\s|$|[;|&])")
QUOTED = re.compile(r"\\[^\n]|'[^']*'|\"(?:[^\"\\$`]|\\[^\n])*\"")
ACTING = {
    "rg": re.compile(r"--(pre|hostname-bin)\b.*"),
    "git": re.compile(r"--(ou|ext|op).*|-[A-Za-z0-9]*O.*"),
    "find": re.compile(r"-(delete|exec|ok|fprint|fls).*"),
}
SED_PRINT = re.compile(r"(\d+|\$)(,(\d+|\$))?p")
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
LAUNCHERS = re.compile(r"(hart-)?python[0-9.]*|uv|pipx|env|exec|nohup|caffeinate")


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


def _reader(words: list[str]) -> bool:
    program, args = words[0], words[1:]
    if program == "git":
        while args[:1] in (["-C"], ["--no-pager"]):
            args = args[2:] if args[0] == "-C" else args[1:]
        if not args or args[0] not in GIT_READS:
            return False
    if program == "sed":
        rest = [a for a in args[2:] if a.startswith("-")]
        return args[:1] == ["-n"] and len(args) > 1 and bool(SED_PRINT.fullmatch(args[1])) and not rest
    return program in READERS and not (program in ACTING and any(ACTING[program].fullmatch(a) for a in args))


def only_reads(command: str) -> bool:
    text = QUIET.sub(" ", command)
    if FLAG_NAMES.search(command) or re.search(r"[$`<>(){}#\\'\"]|(?<!&)&(?!&)|&&&", QUOTED.sub("Q", text)):
        return False
    try:
        parts = shell_scan._Scanner(text).scan()[0]
    except shell_parse.ParseError:
        return False
    return all(_reader([w.translate(shell_scan.UNMARK) for w in part.words]) for part in parts)


def grant_problem(command: str, cwd: str) -> str | None:
    if not SCRIPT_NAME.search(command) and not FLAG_NAMES.search(command):
        return None
    script = _script()
    if _listed(command, script, session_task(cwd)) or only_reads(command):
        return None
    run = re.fullmatch(rf"{script}((?: [\w./-]+)*)", command, re.ASCII)
    return ALONE + OWNER_RUNS.format(args=run[1].strip() if run and run[1] else "...")
