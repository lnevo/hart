#!/usr/bin/env hart-python
"""Remove agent worktrees whose PR is merged, or that hold nothing beyond origin/main: at session start and after
`gh pr merge` (gh as the command word; is_merge). Each call first links the mirrors into a worktree (mirror_lines).

Calls factory/agent/worktrees.py sweep, keeping the session's working and project directories. A merge done
on GitHub is caught at the next session start. The sweep also covers the worktrees of the checked-out submodules
(agent/* branches only). The sweep runs under TIMEOUT (keep it below the hook's own 60 s in
.claude/settings.json); no removal starts and no submodule is looked at after BUDGET, which leaves each removal TIMEOUT - BUDGET seconds, so a long
backlog waits for the next sweep, or `make housekeeping`, instead of being cut off mid-delete. At session start it
removes the git config sections of the repo's old merge drivers (OLD_DRIVERS; one line names what it removed), and
starts factory/repo/orient.py --short (claims and worktrees in progress, no network) and factory/agent/lanes.py status
--short (lanes from PR bodies, coordinator and ETA warnings) beside the sweep. Their lines come first in the
session context; it reads the worktrees while the sweep runs, so it may list one the sweep then removes. At session
start factory/agent/progress_prune.py also runs beside the sweep, under PRUNE_TIMEOUT: it archives the progress files of
lanes that are done. The sweep and the prune reach the session context as one summary line (what was removed, kept
and archived, naming only the worktrees that need a look); their full lines go to LOG in the project, which the
summary names. At session start it also checks the project's Claude Code auto-memory folder (memory_folder; file
reads only) and adds at most one warning line (memory_line). Before the sweep it gives the session line and, after a
/clear of a session that ran make clear-ready, its recap (clear_recap). A failure is one line; it never exits 2.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

TIMEOUT = 45  # seconds for the whole sweep, under the hook's 60 s
BUDGET = TIMEOUT - 25  # no removal starts after this many seconds of removing
ORIENT_TIMEOUT = 10  # seconds orient may take; it runs beside the sweep, so the hook's total stays under 60 s
PRUNE_TIMEOUT = 25  # seconds the progress prune may take (one GitHub call); it runs beside the sweep
BULLETIN_ENV = "HART_BULLETINS"  # why: tests point this at a sample board
BULLETIN_CAP = 1500  # why: a session's preview shows only the first ~2 KB of the start-up text
BULLETIN_HEAD = "BULLETIN BOARD (Timetable = wiki/rulings.toml; SI = special instruction; BO = bulletin order. Ack new ones to the desk.)"
PRUNE_SCRIPT = "factory/agent/progress_prune.py"
LANES_TIMEOUT = 25
LANES_SCRIPT = "factory/agent/lanes.py"
RECONCILE_SCRIPT = "factory/agent/reconcile.py"
RECONCILE_TIMEOUT = 25  # why: it runs beside the sweep, so the hook's total stays under 60 s
RECONCILE_GH_TIMEOUT = 8  # why: a slow GitHub means no PR list, and the reconcile then closes nothing
RECONCILE_WORDS = ("closed ", "cleared ", "unowned project ")
INFLIGHT_SCRIPT = "factory/agent/inflight.py"
UNLANDED_SCRIPT = "factory/agent/pr_unlanded.py"
UNLANDED_TIMEOUT = 20  # why: it runs beside the sweep, so the hook's total stays under 60 s
UNLANDED_GH_TIMEOUT = 8
MIRROR_SCRIPT = "factory/agent/worktree_mirrors.py"
WORKTREES_SCRIPT = "factory/agent/worktrees.py"
SESSION_SCRIPT = "factory/agent/session_line.py"
OWED_SCRIPT = "factory/agent/owed.py"
LOG = ".claude/logs/worktree-sweep.log"  # the last sweep's full lines (gitignored), overwritten each run
# the merge drivers the repo once set in the shared git config (.gitattributes and tools/ops/merge_drivers.py are gone)
OLD_DRIVERS = ("hand-tables", "pipeline-map", "pipeline-map-page")
# why: merge by TOML entry for the files .gitattributes names; a branch without the script merges by line
DRIVER_NAME = "toml-entries"
DRIVER = (
    'f=factory/agent/toml_entry_merge.py; if [ -f "$f" ]; then python3 "$f" %O %A %B %L %P; '
    "else git merge-file --marker-size=%L %A %O %B; fi"
)
# why: merge by CSV row (union, sorted, header first) for the files .gitattributes names; same fallback as above
CSV_DRIVER_NAME = "csv-rows"
CSV_DRIVER = (
    'f=factory/agent/csv_rows_merge.py; if [ -f "$f" ]; then python3 "$f" %O %A %B %L %P; '
    "else git merge-file --marker-size=%L %A %O %B; fi"
)
DRIVERS = (
    (DRIVER_NAME, "merge by TOML [[table]] entry", DRIVER, "factory/agent/toml_entry_merge.py"),
    (CSV_DRIVER_NAME, "merge by CSV row, sorted", CSV_DRIVER, "factory/agent/csv_rows_merge.py"),
)
CONFIG_TIMEOUT = 5  # seconds for each git config call
SEPARATORS = ";&|()<>\n"  # shell punctuation that ends one command and starts the next
MERGE = re.compile(r"(^|[;&|\n]\s*)gh\s+pr\s+merge\b")  # fallback for a command shlex cannot split
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
MAIN_CHECKOUT = "The main checkout is read-only: start work with make wt TOPIC=<topic>"


def agent_script(project: str, rel: str) -> Path:
    # why: W5 of ADR-044 moved tools/agent to factory/agent; a checkout from before the move holds the old place
    new = Path(project) / rel
    old = Path(project) / rel.replace("factory/agent/", "tools/agent/", 1)
    return old if not new.exists() and old.exists() else new


def is_merge(command: str) -> bool:
    """True when a command in `command` (split by shlex at ;, &&, ||, |, parentheses, redirects and newlines) is
    `gh pr merge ...`: gh as the command word (after any VAR=value, env and command words), pr and merge as its
    first arguments (after any -R/--repo value). The words inside a quoted argument, such as grep "gh pr merge", do
    not count, and # starts no comment (shlex would drop the rest of the input). A command with unbalanced quotes
    falls back to MERGE. Known extra sweeps: a quoted separator such as echo "&&" gh pr merge, and a heredoc line
    that reads gh pr merge."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=SEPARATORS)
    lexer.whitespace = lexer.whitespace.replace("\n", "")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return bool(MERGE.search(command))
    words: list[str] = []
    for token in [*tokens, ";"]:
        if token and all(c in SEPARATORS for c in token):
            if gh_args(words)[:2] == ["pr", "merge"]:
                return True
            words = []
        else:
            words.append(token)
    return False


def gh_args(words: list[str]) -> list[str]:
    """The arguments of one command when its command word is gh, past gh's -R/--repo flag; [] for any other."""
    words = list(words)
    while words and (ASSIGNMENT.match(words[0]) or words[0] in ("env", "command")):
        words.pop(0)
    if not words or os.path.basename(words[0]) != "gh":
        return []
    args = words[1:]
    while args and (args[0] in ("-R", "--repo") or args[0].startswith("--repo=")):
        args = args[1:] if "=" in args[0] else args[2:]
    return args


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    event = data.get("hook_event_name", "")
    cwd = data.get("cwd") or os.getcwd()
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    linked = mirror_lines(project, cwd)
    if event == "PostToolUse" and not is_merge(data.get("tool_input", {}).get("command", "")):
        if linked:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": linked[0]}}))
        return 0
    # why: first, so make clear-session sees the cleared line and the recap before a slow sweep (its wait is 30 s)
    named = session_line(project, data) if event == "SessionStart" else []
    context = linked + (old_drivers_line(project) + driver_line(project) if event == "SessionStart" else [])
    orient = start_orient(project, cwd) if event == "SessionStart" else None
    prune = start_prune(project) if event == "SessionStart" else None
    lanes = start_lanes(project) if event == "SessionStart" else None
    reconciled = start_reconcile(project) if event == "SessionStart" else None
    unlanded = start_unlanded(project) if event == "SessionStart" else None
    context += start_inflight(project) if event == "SessionStart" else []
    swept = sweep_lines(project, cwd)
    pruned = prune_lines(*prune) if prune is not None else Lines([], [])
    if reconciled is not None:
        context += reconcile_lines(*reconciled)
    if unlanded is not None:
        context = unlanded_lines(*unlanded) + context
    if lanes is not None:
        context = lanes_lines(*lanes) + context
    if orient is not None:
        context = orient_lines(*orient) + context
    context += report(swept, pruned, Path(project) / LOG)
    if event == "SessionStart":
        context = bulletin_lines() + owed_lines(project) + named + clock_line() + main_checkout_line(cwd) + context
        context += memory_line(memory_folder(project))
    if context and event in ("PostToolUse", "SessionStart"):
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


def bulletin_lines(now: datetime | None = None) -> list[str]:
    import tomllib  # why: not at load, so a Python without it still starts the hook

    try:
        path = Path(os.environ.get(BULLETIN_ENV) or Path.home() / ".cache/hart/bulletins.toml")
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("bulletin", [])
        today = (now or datetime.now()).date()
        out: list[str] = []
        used = len(BULLETIN_HEAD) + 1
        for e in entries:
            expires = str(e.get("expires", ""))
            try:
                if datetime.fromisoformat(expires).date() < today:
                    continue
            except ValueError:
                pass  # why: free text such as "when written into the agents" stays active
            line = f"{e['no']} ({e['decision']}, expires {expires}): {e['text']}"
            if used + len(line) + 1 > BULLETIN_CAP:
                line = line[: max(0, BULLETIN_CAP - used - 4)].rstrip() + "..."
                if len(line) > 3:
                    out.append(line)
                break
            out.append(line)
            used += len(line) + 1
        return [BULLETIN_HEAD, *out] if out else []
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):  # why: a missing or bad board must never break start-up
        return []


def owed_lines(project: str) -> list[str]:
    # why: factory-features L10 and L3: steps owed after a merge, and what waits on the owner
    script = agent_script(project, OWED_SCRIPT)
    try:
        spec = importlib.util.spec_from_file_location("hart_owed", script)
        if spec is None or spec.loader is None or not script.is_file():
            return []
        owed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owed)
        return owed.bulletin_lines()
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
    script = agent_script(project, MIRROR_SCRIPT)
    try:
        spec = importlib.util.spec_from_file_location("hart_worktree_mirrors", script)
        if spec is None or spec.loader is None or not script.is_file():
            return []
        mirrors = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mirrors)
        return mirrors.link_for(cwd)
    except Exception as err:  # why: this hook never blocks; a failed link is one line and the next call retries
        return [f"Mirror links (media/) not made in {cwd}: {err}"]


def old_drivers_line(project: str) -> list[str]:
    """Remove the merge.<driver> sections of OLD_DRIVERS from the git config at `project` (a section not there, or a
    git that fails, is skipped). One line naming the sections removed, or none."""
    removed = []
    for name in OLD_DRIVERS:
        try:
            done = subprocess.run(
                ["git", "-C", project, "config", "--remove-section", f"merge.{name}"],
                capture_output=True,
                text=True,
                timeout=CONFIG_TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0:
            removed.append(f"merge.{name}")
    return [f"Removed the old merge driver settings from git config: {', '.join(removed)}"] if removed else []


def driver_line(project: str) -> list[str]:
    return [
        line for name, label, command, script in DRIVERS for line in set_driver(project, name, label, command, script)
    ]


def set_driver(project: str, driver: str, label: str, command: str, script: str) -> list[str]:
    want = {"name": label, "driver": command}
    changed = False
    for key, value in want.items():
        name = f"merge.{driver}.{key}"
        try:
            have = subprocess.run(
                ["git", "-C", project, "config", "--get", name], capture_output=True, text=True, timeout=CONFIG_TIMEOUT
            )
            if have.returncode not in (0, 1) or have.stdout.rstrip("\n") == value:
                continue
            done = subprocess.run(
                ["git", "-C", project, "config", name, value], capture_output=True, text=True, timeout=CONFIG_TIMEOUT
            )
        except (OSError, subprocess.SubprocessError):
            continue
        changed = changed or done.returncode == 0
    return [f"Set merge.{driver} in git config ({script})"] if changed else []


def session_line(project: str, data: dict) -> list[str]:
    # why: after a /clear the model knows its name only from this line (factory/agent/session_line.py)
    script = agent_script(project, SESSION_SCRIPT)
    if not script.exists():
        return []
    try:
        spec = importlib.util.spec_from_file_location("hart_session_line_for_sweep", script)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {script}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sid = str(data.get("session_id") or "")
        if hasattr(mod, "started"):  # why: resets the tab title and logs a /clear for the desk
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
        spec = importlib.util.spec_from_file_location(
            "hart_eta_nudge_for_sweep", Path(__file__).with_name("eta_nudge.py")
        )
        if spec is None or spec.loader is None:
            return []
        nudge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(nudge)
        return [nudge.clock_line()]
    except Exception:  # noqa: BLE001 - the session start never fails on this line
        return []


def main_checkout_line(cwd: str) -> list[str]:
    try:
        spec = importlib.util.spec_from_file_location(
            "hart_main_guard_for_sweep", Path(__file__).with_name("main_guard.py")
        )
        if spec is None or spec.loader is None:
            return []
        guard = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = guard  # why: its frozen dataclasses look up the module by name (PEP 563)
        spec.loader.exec_module(guard)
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
    return ["Who is working on what (make orient for PRs, deploys and the operating flag):", *out.splitlines()]


def start_inflight(project: str) -> list[str]:
    script = agent_script(project, INFLIGHT_SCRIPT)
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
    script = agent_script(project, script_path)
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
    # why: the backstop for a PR whose owner session went idle or exited without make land (pr_unlanded.py sweep)
    return start_lanes(project, UNLANDED_SCRIPT, ("sweep", "--gh-timeout", str(UNLANDED_GH_TIMEOUT)), "Unlanded PRs")


def unlanded_lines(proc: subprocess.Popen | str, started: float) -> list[str]:
    return lanes_lines(proc, started, UNLANDED_TIMEOUT, "Unlanded PRs")


def start_reconcile(project: str) -> tuple[subprocess.Popen | str, float] | None:
    script = agent_script(project, RECONCILE_SCRIPT)
    if not script.exists():
        return None
    try:
        proc = subprocess.Popen(
            [sys.executable, str(script), "--gh-timeout", str(RECONCILE_GH_TIMEOUT)],
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,  # why: a timeout kills the group, so the gh and lsof it started go too
        )
    except OSError as err:
        return f"Lane rows not reconciled ({err}); run make housekeeping", time.monotonic()
    return proc, time.monotonic()


def reconcile_lines(proc: subprocess.Popen | str, started: float) -> list[str]:
    if isinstance(proc, str):
        return [proc]
    try:
        out, err = proc.communicate(timeout=max(0.1, RECONCILE_TIMEOUT - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        proc.communicate()
        return [f"Reconcile took over {RECONCILE_TIMEOUT} s and was stopped; run make housekeeping"]
    if proc.returncode != 0:
        errors = [l.strip() for l in err.splitlines() if l.strip()]
        return [
            f"Lane rows not reconciled: {errors[-1] if errors else f'exit {proc.returncode}'}; run make housekeeping"
        ]
    lines = [l for l in out.splitlines() if l.startswith(RECONCILE_WORDS)]
    if not lines:
        return []
    closed = sum(l.startswith("closed ") for l in lines)
    cleared = sum(l.startswith("cleared ") for l in lines)
    project = [l for l in lines if l.startswith("unowned project ")]
    text = f"Reconcile: closed {closed} lane row(s) with no carrier, cleared {cleared} passed ETA(s)"
    return [text + (f"; {project[-1].split(':', 1)[0]}" if project else "")]


class Lines(NamedTuple):
    details: list[str]  # the script's own lines, for LOG and the summary
    problems: list[str]  # why it failed, did not run or was stopped: shown as they are


def sweep_lines(project: str, cwd: str) -> Lines:
    """Run the sweep, keeping `cwd` and `project`: its removed/kept/waiting/left lines, and one problem line when it
    failed or ran past TIMEOUT; nothing when the checkout predates it."""
    script = agent_script(project, WORKTREES_SCRIPT)
    if not script.exists():
        return Lines([], [])
    try:
        done = subprocess.run(
            [sys.executable, str(script), "sweep", "--keep", cwd, "--keep", project, "--budget", str(BUDGET)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return Lines([], [f"Worktree sweep took over {TIMEOUT} s and was stopped; run make housekeeping"])
    except (OSError, subprocess.SubprocessError) as err:
        return Lines([], [f"Worktree sweep did not run ({err}); run make housekeeping"])
    lines = [l for l in done.stdout.splitlines() if l.startswith(("removed", "kept", "waiting", "left"))]
    if done.returncode != 0:
        errors = [l.strip() for l in done.stderr.splitlines() if l.strip()]
        return Lines(
            lines,
            [f"Worktree sweep failed: {errors[-1] if errors else f'exit {done.returncode}'}; run make housekeeping"],
        )
    return Lines(lines, [])


def start_prune(project: str) -> tuple[subprocess.Popen | str, float] | None:
    """Start the progress prune, or the line saying why it could not start; None for a checkout from before it."""
    script = agent_script(project, PRUNE_SCRIPT)
    if not script.exists():
        return None
    try:
        proc = subprocess.Popen(
            [sys.executable, str(script)], cwd=project, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
    except OSError as err:
        return f"Progress files not pruned ({err}); run python3 {PRUNE_SCRIPT}", time.monotonic()
    return proc, time.monotonic()


def prune_lines(proc: subprocess.Popen | str, started: float) -> Lines:
    """The prune's archived/left lines, and one problem line when it failed or ran past PRUNE_TIMEOUT."""
    if isinstance(proc, str):
        return Lines([], [proc])
    try:
        out, err = proc.communicate(timeout=max(0.1, PRUNE_TIMEOUT - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return Lines([], [f"Progress prune took over {PRUNE_TIMEOUT} s and was stopped; run python3 {PRUNE_SCRIPT}"])
    lines = [l for l in out.splitlines() if l.startswith(("archived", "left"))]
    if proc.returncode != 0:
        errors = [l.strip() for l in err.splitlines() if l.strip()]
        return Lines(
            lines,
            [
                f"Progress files not pruned: {errors[-1] if errors else f'exit {proc.returncode}'}; "
                f"run python3 {PRUNE_SCRIPT}"
            ],
        )
    return Lines(lines, [])


def summary(swept: list[str], pruned: list[str]) -> str:
    """One line: how many worktrees were removed and kept, naming those kept for a look (not the ones a later sweep
    removes by itself), and how many progress files were archived."""

    def count(lines: list[str], word: str) -> int:
        return sum(1 for l in lines if l.startswith(word + " "))

    look = [os.path.basename(l.split(" ", 2)[1].rstrip(":")) for l in swept if l.startswith("kept ")]
    text = f"Worktree sweep: removed {count(swept, 'removed')}, kept {len(look) + count(swept, 'waiting')}"
    if look:
        text += f" ({len(look)} need a look: {', '.join(look)})"
    if count(swept, "left"):
        text += "; some left for the next sweep (make housekeeping)"
    if pruned:
        text += f"; progress files archived {count(pruned, 'archived')}"
        if count(pruned, "left"):
            text += f", {count(pruned, 'left')} left (could not move)"
    return text


def report(swept: Lines, pruned: Lines, log: Path) -> list[str]:
    """The summary line, naming `log` (which gets every line), then the problem lines; none when all is quiet."""
    details = swept.details + pruned.details
    if not details:
        return swept.problems + pruned.problems
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("".join(f"{l}\n" for l in [f"{datetime.now():%Y-%m-%d %H:%M:%S}", *details]), encoding="utf-8")
        saved = f"details: {log}"
    except OSError as err:
        saved = f"details not saved ({err})"
    return [f"{summary(swept.details, pruned.details)}; {saved}", *swept.problems, *pruned.problems]


MEMORY_CAP = 40  # memory files (MEMORY.md aside) before the warning asks for rulings to move out
MEMORY_ENV = "HART_MEMORY_DIR"  # a memory folder to check instead of the project's (the tests set it)
WIKI_LINK = re.compile(r"\[\[([^\]|#]+)")
INDEX_LINK = re.compile(r"\]\(([^)\s]+\.md)\)")
SHOWN = 3  # names per problem in the warning, then "and N more"


def memory_folder(project: str) -> Path:
    """The auto-memory folder of the project's main checkout: ~/.claude/projects/<slug>/memory/, where the slug is
    the checkout's absolute path with each character other than a letter or digit made "-" (/Users/x/hart is
    -Users-x-hart). MEMORY_ENV, when set, names the folder instead."""
    if os.environ.get(MEMORY_ENV):
        return Path(os.environ[MEMORY_ENV])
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
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(main)) / "memory"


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
