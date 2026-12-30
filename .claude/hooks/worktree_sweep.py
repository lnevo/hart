#!/usr/bin/env hart-python
"""What a starting session needs to see. It cleans nothing up: `make housekeeping` sweeps the worktrees.

At session start and after every Bash call it links the mirrors into a worktree (mirror_lines). At session start it
runs factory/repo/orient.py --short (the main checkout and what waits on the owner, no network) and
factory/agent/lanes.py status --short (the lanes and warnings of the session's own project). It also checks the project's Claude Code auto-memory
folder (memory_folder; file reads only) and adds at most one warning line (memory_line). After a /clear of a session
that ran make clear-ready it gives its recap (clear_recap). A failure is one line; it never exits 2.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

ORIENT_TIMEOUT = 10  # seconds orient may take, so the hook's total stays under 60 s
LANES_TIMEOUT = 25
LANES_SCRIPT = "factory/agent/lanes.py"
INFLIGHT_SCRIPT = "factory/agent/inflight.py"
UNLANDED_SCRIPT = "factory/agent/pr_unlanded.py"
UNLANDED_TIMEOUT = 20  # why: the hook's total stays under 60 s
UNLANDED_GH_TIMEOUT = 8
MIRROR_SCRIPT = "factory/agent/worktree_mirrors.py"
SESSION_SCRIPT = "factory/agent/session_line.py"
OWED_SCRIPT = "factory/agent/owed.py"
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
    orient = start_orient(project, cwd)
    lanes = start_lanes(project, args=("status", "--short", "--session", str(data.get("session_id") or "")))
    unlanded = start_unlanded(project)
    refresh = start_inflight(project)
    # why: these reads run while the scripts above do, so they add nothing to the wait
    head = inbox_lines(project, str(data.get("session_id") or "")) + named + clock_line() + main_checkout_line(cwd)
    memory = memory_line(memory_folder(project))
    context = linked
    if unlanded is not None:
        context = unlanded_lines(*unlanded) + context
    if lanes is not None:
        context = lanes_lines(*lanes) + context
    if orient is not None:
        context = orient_lines(*orient) + context
    context = head + context + refresh + memory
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
    recap: list[str] = []
    try:
        mod = load("hart_session_line_for_sweep", script)
        sid = str(data.get("session_id") or "")
        recap, loaded = clear_recap(data)
        # why: logs a /clear, and resets the tab title unless a recap carries the session's work on
        mod.started(sid, str(data.get("source") or ""), recap=loaded)
        lines = [mod.line(sid, Path(project))]
    except Exception as err:  # noqa: BLE001 - the session start never fails on this line
        lines = [f"This session: name not read ({type(err).__name__}: {err}); ListAgents lists the names in use"]
    return lines + recap  # why: a failed name line must not drop the recap


def clear_recap(data: dict) -> tuple[list[str], bool]:
    # why: make clear-session (D1214-a2b3) recap; loading session_line already put factory/agent on sys.path
    if data.get("source") != "clear":
        return [], False
    try:
        import clear_session

        text = clear_session.recap(data, clear_session.World())
    except Exception as err:  # noqa: BLE001 - the session start never fails on the recap
        return [f"clear-session: no recap ({type(err).__name__}: {err})"], False
    return ([text], True) if text else ([], False)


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
    return ["Repo state (make orient lists who is working on what):", *out.splitlines()]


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
        return [f"In-flight list not refreshed ({err}); the next session start tries again"]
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
    sys.exit(main())
