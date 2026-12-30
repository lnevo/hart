#!/usr/bin/env hart-python
"""Remove agent worktrees whose PR is merged, or that hold nothing beyond origin/main, at session start. At session
start and after every Bash call it links the mirrors into a worktree (mirror_lines).

Session start does not wait for the sweep: start_sweep starts this file again as `sweep <project> <cwd>`, detached, one
at a time (one_sweep). That run calls factory/ship.py sweep from the session's working directory, which the sweep
keeps; it runs in the project itself, so the sweep finds the project in use too. The sweep runs under TIMEOUT; no
removal starts after BUDGET, which leaves each removal TIMEOUT - BUDGET seconds, so a long backlog waits for the next
sweep, or `make housekeeping`, instead of being cut off mid-delete. At session start it starts factory/repo/orient.py
--short (counts of what is in progress, no network) and factory/agent/lanes.py status --short (the lanes and warnings
of the session's own project). Their lines come first in the session context. The last finished sweep reaches it as
one summary line with its time (LAST; how many were removed, kept and need a look); its full
lines go to LOG in the main checkout, which the summary names. At session start it also checks the project's Claude
Code auto-memory folder (memory_folder; file reads only) and adds at most one warning line (memory_line). After a
/clear of a session that ran make clear-ready it gives its recap (clear_recap). A failure is one line; it never exits 2.
"""

from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

TIMEOUT = 45  # seconds for the whole sweep
BUDGET = TIMEOUT - 25  # no removal starts after this many seconds of removing
ORIENT_TIMEOUT = 10  # seconds orient may take, so the hook's total stays under 60 s
LANES_TIMEOUT = 25
LANES_SCRIPT = "factory/agent/lanes.py"
INFLIGHT_SCRIPT = "factory/agent/inflight.py"
UNLANDED_SCRIPT = "factory/agent/pr_unlanded.py"
UNLANDED_TIMEOUT = 20  # why: the hook's total stays under 60 s
UNLANDED_GH_TIMEOUT = 8
MIRROR_SCRIPT = "factory/agent/worktree_mirrors.py"
WORKTREES_SCRIPT = "factory/ship.py"
SESSION_SCRIPT = "factory/agent/session_line.py"
OWED_SCRIPT = "factory/agent/owed.py"
LOG = ".claude/logs/worktree-sweep.log"  # the last sweep's full lines (gitignored), overwritten each run
LAST = ".claude/logs/worktree-sweep-last.txt"  # when the last sweep finished, then its lines for the session context
RUNNING = ".claude/logs/worktree-sweep.lock"
MAIN_CHECKOUT = "The main checkout is read-only: start work with make wt TOPIC=<topic>"


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    event = data.get("hook_event_name", "")
    cwd = data.get("cwd") or os.getcwd()
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    linked = mirror_lines(project, cwd)
    if event != "SessionStart":
        if linked:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": linked[0]}}))
        return 0
    # why: first, so make clear-session sees the cleared line and the recap before a slow orient (its wait is 30 s)
    named = session_line(project, data)
    trim_block_log()
    context = linked
    orient = start_orient(project, cwd)
    lanes = start_lanes(project, args=("status", "--short", "--session", str(data.get("session_id") or "")))
    unlanded = start_unlanded(project)
    if unlanded is not None:
        context = unlanded_lines(*unlanded) + context
    if lanes is not None:
        context = lanes_lines(*lanes) + context
    if orient is not None:
        context = orient_lines(*orient) + context
    context += start_inflight(project) + last_sweep(project)
    context += start_sweep(project, cwd)  # why: started last, so it does not slow what the hook waits for
    owner = inbox_lines(project, str(data.get("session_id") or ""))
    context = owner + named + clock_line() + main_checkout_line(cwd) + context
    context += memory_line(memory_folder(project))
    if context:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": event,
                        "additionalContext": "\n".join(context),
                    }
                }
            )
        )
    return 0


def trim_block_log() -> None:
    try:
        import block_log

        block_log.prune(datetime.now().astimezone())
    except Exception:  # noqa: BLE001  # why: a log that cannot be trimmed must never break start-up
        return


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # why: main_guard's frozen dataclasses look up the module by name (PEP 563)
    spec.loader.exec_module(mod)
    return mod


def inbox_lines(project: str, session: str) -> list[str]:
    # why: factory-features L3: the owner's open tickets, and his info requests this session can answer
    try:
        return load("hart_owed", Path(project, OWED_SCRIPT)).bulletin_lines(session)
    except (
        ImportError,
        OSError,
        SyntaxError,
        AttributeError,
        TypeError,
        ValueError,
        KeyError,
    ):  # why: a missing or bad list must never break start-up
        return []


def mirror_lines(project: str, cwd: str) -> list[str]:
    # why: harness worktrees (isolation: "worktree") are made without make wt, so the first Bash call links media/
    script = Path(project, MIRROR_SCRIPT)
    try:
        if not script.is_file():
            return []
        return load("hart_worktree_mirrors", script).link_for(cwd)
    except Exception as err:  # why: this hook never blocks; a failed link is one line and the next call retries
        return [f"Mirror links (media/) not made in {cwd}: {err}"]


def session_line(project: str, data: dict) -> list[str]:
    # why: after a /clear the model knows its name only from this line (factory/agent/session_line.py)
    script = Path(project, SESSION_SCRIPT)
    if not script.exists():
        return []
    try:
        mod = load("hart_session_line_for_sweep", script)
        sid = str(data.get("session_id") or "")
        if hasattr(mod, "started"):  # why: resets the tab title and logs a /clear
            mod.started(sid, str(data.get("source") or ""))
        lines = [mod.line(sid, Path(project))]
    except Exception as err:  # noqa: BLE001 - the session start never fails on this line
        lines = [f"This session: name not read ({type(err).__name__}: {err}); ListAgents lists the names in use"]
    return lines + clear_recap(data)  # why: a failed name line must not drop the recap


def clear_recap(data: dict) -> list[str]:
    # why: make clear-session (D1214-a2b3) recap; loading session_line already put factory/agent on sys.path
    if data.get("source") != "clear":
        return []
    try:
        import clear_session

        text = clear_session.recap(data, clear_session.World())
    except Exception as err:  # noqa: BLE001 - the session start never fails on the recap
        return [f"clear-session: no recap ({type(err).__name__}: {err})"]
    return [text] if text else []


def clock_line() -> list[str]:
    # why: the session has no clock until its first prompt; eta_nudge.py prints the same line every turn (D1214-67c2)
    try:
        return [load("hart_eta_nudge_for_sweep", Path(__file__).with_name("eta_nudge.py")).clock_line()]
    except Exception:  # noqa: BLE001 - the session start never fails on this line
        return []


def main_checkout_line(cwd: str) -> list[str]:
    try:
        guard = load("hart_main_guard_for_sweep", Path(__file__).with_name("main_guard.py"))
        return [MAIN_CHECKOUT] if guard.main_checkout(cwd) else []
    except Exception:  # noqa: BLE001 - the session start never fails on this line
        return []


def start_orient(project: str, cwd: str) -> tuple[subprocess.Popen | str, float] | None:
    """Start orient --short from the session's folder (so it marks the session's own worktree), or the line saying
    why it could not start; None for a checkout from before orient."""
    script = Path(project) / "factory" / "repo" / "orient.py"
    if not script.exists():
        return None
    try:
        proc = subprocess.Popen(
            [sys.executable, str(script), "--short"],
            cwd=cwd if os.path.isdir(cwd) else project,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as err:
        return f"Orient did not start ({err}); run make orient", time.monotonic()
    return proc, time.monotonic()


def orient_lines(proc: subprocess.Popen | str, started: float) -> list[str]:
    """Orient's lines, under a heading; one line when it failed or ran past ORIENT_TIMEOUT (counted from its start)."""
    if isinstance(proc, str):
        return [proc]
    try:
        out, err = proc.communicate(timeout=max(0.1, ORIENT_TIMEOUT - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return [f"Orient took over {ORIENT_TIMEOUT} s and was stopped; run make orient"]
    if proc.returncode != 0:
        # orient's own errors start "orient:"; an uncaught one ends in a traceback whose last line names it
        lines = [l for l in err.splitlines() if l.strip()]
        message = next((l for l in lines if l.startswith("orient:")), lines[-1] if lines else f"exit {proc.returncode}")
        return [f"Orient failed: {message.strip()}; run make orient"]
    return ["Who is working on what (make orient for the detail):", *out.splitlines()]


def start_inflight(project: str) -> list[str]:
    script = Path(project, INFLIGHT_SCRIPT)
    if not script.exists():
        return []
    try:
        subprocess.Popen(
            [sys.executable, str(script), "refresh", "--quiet"],
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # why: the hook does not wait; the edit guard reads the list once it is written
        )
    except OSError as err:
        return [f"In-flight list not refreshed ({err}); run make inflight"]
    return []


def start_lanes(
    project: str, script_path: str = LANES_SCRIPT, args: tuple[str, ...] = ("status", "--short"), name: str = "Lanes"
) -> tuple[subprocess.Popen | str, float] | None:
    script = Path(project, script_path)
    if not script.exists():
        return None
    try:
        proc = subprocess.Popen(
            [sys.executable, str(script), *args],
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,  # why: a timeout kills the group, so the gh it started goes too
        )
    except OSError as err:
        return f"{name} not read ({err}); run make orient", time.monotonic()
    return proc, time.monotonic()


def lanes_lines(
    proc: subprocess.Popen | str, started: float, timeout: float | None = None, name: str = "Lanes"
) -> list[str]:
    if isinstance(proc, str):
        return [proc]
    limit = LANES_TIMEOUT if timeout is None else timeout
    try:
        out, err = proc.communicate(timeout=max(0.1, limit - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        proc.communicate()
        return [f"{name} took over {limit} s and were stopped; run make orient"]
    if proc.returncode != 0:
        errors = [l.strip() for l in err.splitlines() if l.strip()]
        return [f"{name} not read: {errors[-1] if errors else f'exit {proc.returncode}'}; run make orient"]
    return out.splitlines()


def start_unlanded(project: str) -> tuple[subprocess.Popen | str, float] | None:
    # why: the backstop for a PR nobody is landing (pr_unlanded.py sweep)
    return start_lanes(project, UNLANDED_SCRIPT, ("sweep", "--gh-timeout", str(UNLANDED_GH_TIMEOUT)), "Unlanded PRs")


def unlanded_lines(proc: subprocess.Popen | str, started: float) -> list[str]:
    return lanes_lines(proc, started, UNLANDED_TIMEOUT, "Unlanded PRs")


ASIDE = ("moved", "partly removed")
SWEEP_WORDS = ("removed", "kept", "waiting", "left", *ASIDE)


class Lines(NamedTuple):
    details: list[str]  # the script's own lines, for LOG and the summary
    problems: list[str]  # why it failed, did not run or was stopped: shown as they are


def start_sweep(project: str, cwd: str) -> list[str]:
    if not Path(project, WORKTREES_SCRIPT).exists():
        return []
    main = main_folder(project)
    try:
        (main / LOG).parent.mkdir(parents=True, exist_ok=True)
        for name in (RUNNING, f"{LAST}.part"):  # why: the detached run could tell nobody that it cannot write them
            os.close(os.open(main / name, os.O_RDWR | os.O_CREAT, 0o600))
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "sweep", project, cwd],
            cwd=project,  # why: the sweep keeps a worktree that a process uses, so the project stays
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # why: the hook does not wait; the next session start shows what it did
        )
    except OSError as err:
        return [f"Worktree sweep did not start ({err}); run make housekeeping"]
    return []


@contextlib.contextmanager
def one_sweep(lock: Path) -> Iterator[int | None]:
    """The held lock's file descriptor, or None while another session's sweep holds it."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        yield fd
    finally:
        os.close(fd)


def run_sweep(project: str, cwd: str) -> int:
    """The detached sweep: LAST gets its time and its lines for the next session start."""
    main = main_folder(project)
    with one_sweep(main / RUNNING) as held:
        if held is None:
            return 0
        try:
            lines = report(sweep_lines(project, cwd, (held,)), main / LOG)
        except Exception as err:  # noqa: BLE001  # why: nobody reads this run's stderr; the next session start says it
            lines = [f"Worktree sweep failed: {type(err).__name__}: {err}; run make housekeeping"]
        part = main / f"{LAST}.part"
        part.write_text("".join(f"{l}\n" for l in [f"{datetime.now():%Y-%m-%d %H:%M}", *lines]), encoding="utf-8")
        os.replace(part, main / LAST)
    return 0


def last_sweep(project: str) -> list[str]:
    last = main_folder(project) / LAST
    try:
        at, *lines = last.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as err:
        return [f"Last worktree sweep: {last} not read ({err})"]
    return [f"Last finished {at}: {line}" for line in lines]


def sweep_lines(project: str, cwd: str, keep_open: tuple[int, ...] = ()) -> Lines:
    """Run the sweep, keeping `cwd` and `project`: its SWEEP_WORDS lines, and one problem line when it
    failed or ran past TIMEOUT; nothing when the checkout predates it."""
    script = Path(project, WORKTREES_SCRIPT)
    if not script.exists():
        return Lines([], [])
    try:
        done = subprocess.run(
            [sys.executable, str(script), "sweep", "--budget", str(BUDGET)],
            cwd=cwd if os.path.isdir(cwd) else project,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            pass_fds=keep_open,  # why: a sweep that outlives this run still holds the lock
        )
    except subprocess.TimeoutExpired:
        return Lines([], [f"Worktree sweep took over {TIMEOUT} s and was stopped; run make housekeeping"])
    except (OSError, subprocess.SubprocessError) as err:
        return Lines([], [f"Worktree sweep did not run ({err}); run make housekeeping"])
    lines = [l for l in done.stdout.splitlines() if l.startswith(SWEEP_WORDS)]
    if done.returncode != 0:
        errors = [l.strip() for l in done.stderr.splitlines() if l.strip()]
        return Lines(
            lines,
            [f"Worktree sweep failed: {errors[-1] if errors else f'exit {done.returncode}'}; run make housekeeping"],
        )
    return Lines(lines, [])


def summary(swept: list[str]) -> str:
    """One line: how many worktrees were removed and kept, and how many of those need a look (a later sweep removes
    the others by itself)."""

    def count(lines: list[str], word: str) -> int:
        return sum(1 for l in lines if l.startswith(word + " "))

    look = count(swept, "kept")
    text = f"Worktree sweep: removed {count(swept, 'removed')}, kept {look + count(swept, 'waiting')}"
    if look:
        text += f" ({look} need a look)"
    for word in ASIDE:
        if names := [l[len(word) :].split()[0].rstrip(":") for l in swept if l.startswith(word + " ")]:
            text += f"; {word}: {', '.join(names)}"
    if count(swept, "left"):
        text += "; some left for the next sweep (make housekeeping)"
    return text


def report(swept: Lines, log: Path) -> list[str]:
    """The summary line, naming `log` (which gets every line), then the problem lines; no summary when the log holds
    only plain removed lines."""
    details = swept.details
    if not details:
        return swept.problems
    # why: the sweep adds after a ";" what it saved, copied or could not delete
    quiet = all(l.startswith("removed ") and ";" not in l for l in details)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("".join(f"{l}\n" for l in [f"{datetime.now():%Y-%m-%d %H:%M:%S}", *details]), encoding="utf-8")
        saved = f"details: {log}"
    except OSError as err:
        saved, quiet = f"details not saved ({err})", False
    line = [] if quiet else [f"{summary(swept.details)}; {saved}"]
    return [*line, *swept.problems]


MEMORY_CAP = 40  # memory files (MEMORY.md aside) before the warning asks for rulings to move out
MEMORY_ENV = "HART_MEMORY_DIR"  # a memory folder to check instead of the project's (the tests set it)
WIKI_LINK = re.compile(r"\[\[([^\]|#]+)")
INDEX_LINK = re.compile(r"\]\(([^)\s]+\.md)\)")
SHOWN = 3  # names per problem in the warning, then "and N more"


def main_folder(project: str) -> Path:
    main = Path(project).resolve()
    try:
        common = subprocess.run(
            ["git", "-C", project, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if common.returncode == 0 and common.stdout.strip():
            main = Path(common.stdout.strip()).parent  # the main checkout, also from inside a worktree
    except (OSError, subprocess.SubprocessError):
        pass
    return main


def memory_folder(project: str) -> Path:
    """The auto-memory folder of the project's main checkout: ~/.claude/projects/<slug>/memory/, where the slug is
    the checkout's absolute path with each character other than a letter or digit made "-" (/Users/x/hart is
    -Users-x-hart). MEMORY_ENV, when set, names the folder instead."""
    if os.environ.get(MEMORY_ENV):
        return Path(os.environ[MEMORY_ENV])
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(main_folder(project)))
    return Path.home() / ".claude" / "projects" / slug / "memory"


def shown(names: list[str]) -> str:
    more = f" and {len(names) - SHOWN} more" if len(names) > SHOWN else ""
    return ", ".join(names[:SHOWN]) + more


def memory_line(folder: Path) -> list[str]:
    """One warning line when the memory folder holds more than MEMORY_CAP files, a [[name]] link with no name.md,
    a MEMORY.md entry whose file is missing, or a file MEMORY.md does not list; none when all is well or there is
    no folder."""
    if not folder.is_dir():
        return []
    try:
        files = {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md"))}
    except (OSError, UnicodeDecodeError) as err:
        return [f"Memory: {folder} not read ({err})"]
    index = files.pop("MEMORY.md", "")
    listed = {os.path.basename(m) for m in INDEX_LINK.findall(index)}
    dangling = sorted(
        {
            f"[[{n.strip()}]]"
            for text in [index, *files.values()]
            for n in WIKI_LINK.findall(text)
            if f"{n.strip()}.md" not in files
        }
    )
    problems = []
    if len(files) > MEMORY_CAP:
        problems.append(f"{len(files)} files (cap {MEMORY_CAP})")
    if dangling:
        problems.append(f"{len(dangling)} dangling link(s) {shown(dangling)}")
    if missing := sorted(listed - set(files)):
        problems.append(
            f"{len(missing)} MEMORY.md entr{'y' if len(missing) == 1 else 'ies'} with no file: {shown(missing)}"
        )
    if unlisted := sorted(set(files) - listed):
        problems.append(f"{len(unlisted)} file(s) not in MEMORY.md: {shown(unlisted)}")
    if not problems:
        return []
    return [f"Memory: {', '.join(problems)}; move rulings into the skill or wiki they govern."]


if __name__ == "__main__":
    sys.exit(run_sweep(*sys.argv[2:]) if sys.argv[1:2] == ["sweep"] else main())
