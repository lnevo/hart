#!/usr/bin/env hart-python
"""After an edit to the tables or the signal files, run the quick checks from factory/check.sh.

PostToolUse hook for Edit, Write and MultiEdit. A failing check exits 2 with its output on
stderr, which Claude sees. The table checks are the steps marked after_edit in the step
manifest, factory/pipeline/checks.toml (ADR-037), read from the edited file's checkout without
git or the map check; a manifest that does not load stops the hook with exit 2 and the reason,
as it stops check.sh (a worktree from before the marks takes them from this hook's checkout). They take about a second together. The unit-jmri job
(about 14 s) runs after an edit to a data file (tables.xml, the signal CSVs). After an edit
to a script it is replaced by the test files that name that script (matching_tests), each
well under a second; for a script no test file names the hook says so and leaves unit-jmri to
check.sh. The checks share a 20 s budget: a check it leaves too little time for, or one that runs
past it (unit-jmri under load), is not a failure; the hook says "not run in the edit hook (over
the 20 s budget; check.sh runs it)" on a line of its own, on stderr and in Claude's context. The slow parts of check.sh (portal build, the other unit suites) stay in
./factory/check.sh and CI. Edits made by Bash scripts (sed, a table generator) do not pass
through this hook and are not caught.

Every edited .py file of the checkout also gets factory/audit/check_ruff.py, check.sh's ruff job: its lint findings
block like a failed check, and a CPython file is rewritten with ruff format (Claude is told to read it again); when
ruff cannot run (not installed, another version than requirements.txt pins) the
hook says so on one line and does not block."""

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

WATCHED = re.compile(
    r"(^|/)(jmri/layouts/hart/output/tables\.xml"
    r"|jmri/layouts/hart/data/schematic/(staging|main_upper)_masts\.csv"
    r"|jmri/layouts/hart/output/signal_head_plan\.csv"
    r"|jmri/scripts/(signal_coordinator|sml_[a-z_]+)\.py)$"  # the script and the sibling modules it loads
)
# why: W5 of ADR-044 moved both from tools/ to factory/; an edited checkout from before the move has the old place
MANIFEST_PYS = ("factory/pipeline/manifest.py", "tools/pipeline/manifest.py")
RUFF_CHECKS = ("factory/audit/check_ruff.py", "tools/audit/check_ruff.py")
HOME = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the checkout holding this hook
# A unit-test job of factory/check.sh, so not a manifest step (ADR-037 point 4); test_guards checks check.sh has it.
UNIT_JMRI = "unit-jmri"
UNIT_JMRI_ARGV = ["python3", "-m", "unittest", "discover", "-b", "-q", "-s", "jmri/layouts/hart/scripts/tests"]
SIBLING = re.compile(r"(?<=jmri/scripts/)sml_[a-z_]+\.py$")
# Folders whose test files are searched for the edited script's name; each is a unit job in factory/check.sh.
TEST_DIRS = ["jmri/layouts/hart/scripts/tests", "jmri/scripts/tests", "cats/scripts/tests"]
REMOTE = 'make remote CMD="./factory/check.sh"'
BUDGET = 20.0
MIN_LEFT = 5.0
# A check the budget leaves no time for, or one that runs past it, is not run here: never a failure, never silent
OVER_BUDGET = "check_after_edit: {name}: not run in the edit hook (over the {budget:.0f} s budget; check.sh runs it)"
NOTES: list[str] = []
Check = tuple[str, list[str]]


def in_checkout(root: str, places: tuple[str, ...]) -> str:
    return next((rel for rel in places if os.path.isfile(os.path.join(root, rel))), places[0])


class MatchError(Exception):
    """The test files could not be searched, so the hook cannot tell which ones match."""


class ManifestLoadError(Exception):
    """The step manifest could not be read, so the hook cannot tell which checks to run."""


class NotMarked(ManifestLoadError):
    """The checkout has no manifest.py, or marks no step after_edit: a branch from before the marks."""


def manifest_checks(root: str, manifest_file: str | None = None) -> list[Check]:
    """(name, argv) of each step of root's checks.toml marked after_edit, in file order.

    Loads root's factory/pipeline/manifest.py by path (in sys.modules before it runs, for its dataclasses) and reads
    the file with its read(): TOML only, no git and no map, so the hook stays quick. The full check of every field
    is `manifest.py check`, which check.sh runs first. ManifestLoadError when it cannot load, a marked step has no
    usable name or command, or no step is marked: never a hook that quietly checks nothing.
    """
    rel = in_checkout(root, MANIFEST_PYS)
    script = os.path.join(root, rel)
    name = "hart_after_edit_manifest"
    if not os.path.isfile(script):
        raise NotMarked(f"{root} has no {' or '.join(MANIFEST_PYS)}")
    here = os.path.realpath(os.path.dirname(script))
    for part in [
        k
        for k, m in sys.modules.items()
        if k.startswith("manifest_")  # parts of another checkout's
        and os.path.dirname(os.path.realpath(getattr(m, "__file__", None) or here)) != here
    ]:
        del sys.modules[part]  # manifest.py imports its parts by name: a fallback load must not get the first's
    try:
        spec = importlib.util.spec_from_file_location(name, script)
        if spec is None or spec.loader is None:
            raise ImportError(f"no loader for {script}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        data, shown = module.read(module.MANIFEST if manifest_file is None else Path(manifest_file))
    except (Exception, SystemExit) as err:  # a broken manifest is a failure to see, not a reason to pass
        sys.modules.pop(name, None)
        raise ManifestLoadError(f"{rel} did not load the step manifest: {err}") from err
    steps = data.get("step")
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        raise ManifestLoadError(f"{shown}: no [[step]] tables")
    out = []
    for entry in steps:
        if entry.get("after_edit") is not True:
            continue
        step, cmd = entry.get("name"), entry.get("cmd")
        if not (
            isinstance(step, str)
            and step
            and isinstance(cmd, list)
            and cmd
            and all(isinstance(w, str) and w and w != "{python}" for w in cmd)
        ):
            raise ManifestLoadError(
                f"{shown}: step {step!r} is marked after_edit but its name or cmd will not run "
                f"here (manifest.py check names the problem)"
            )
        out.append((step, list(cmd)))
    if not out:
        raise NotMarked(f"{shown}: no step is marked after_edit")
    return out


def quick_checks(root: str) -> list[Check]:
    """The checks for an edit to a watched file: the manifest's after_edit steps, then the whole unit-jmri job.

    A worktree branched before the after_edit marks (NotMarked) takes them from the checkout that holds this hook,
    and says so; a manifest that is there but broken stops the hook."""
    try:
        checks = manifest_checks(root)
    except NotMarked as err:
        if os.path.realpath(HOME) == os.path.realpath(root):
            raise
        checks = manifest_checks(HOME)
        print(f"check_after_edit: {err}; ran the checks {HOME}'s manifest marks after_edit", file=sys.stderr)
    return checks + [(UNIT_JMRI, UNIT_JMRI_ARGV)]


def matching_tests(root: str, script: str) -> list[str]:
    """The test files under TEST_DIRS that name the script's module, as paths relative to root.

    A test file matches when its text holds the module name (the file name without .py) as a
    whole word: an import, a path it loads, or a list of scripts it checks. No table to keep.
    """
    stem = os.path.splitext(os.path.basename(script))[0]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", stem):
        raise MatchError(f"{os.path.basename(script)} is not a module name; cannot search the tests for it")
    word = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(stem) + r"(?![A-Za-z0-9_])")
    found, searched = [], 0
    for folder in TEST_DIRS:
        full = os.path.join(root, folder)
        if not os.path.isdir(full):
            continue
        for name in sorted(os.listdir(full)):
            if not (name.startswith("test") and name.endswith(".py")):
                continue
            searched += 1
            try:
                with open(os.path.join(full, name), encoding="utf-8") as handle:
                    text = handle.read()
            except (OSError, UnicodeDecodeError) as err:
                raise MatchError(f"cannot read {folder}/{name}: {err}") from err
            if word.search(text):
                found.append(f"{folder}/{name}")
    if not searched:
        raise MatchError(f"no test files under {', '.join(TEST_DIRS)} in {root}")
    return found


def checks_for(root: str, path: str) -> tuple[list[Check], str]:
    """(checks, note) for an edit to path: quick_checks, with unit-jmri narrowed when path is a script."""
    checks = quick_checks(root)
    if not path.endswith(".py"):
        return checks, ""
    # A module signal_coordinator.py loads is tested through the script: its tests name the script.
    tests = matching_tests(root, SIBLING.sub("signal_coordinator.py", path))
    name = os.path.basename(path)
    if not tests:
        return (
            [check for check in checks if check[0] != UNIT_JMRI],
            f"no test file names {name}; the whole {UNIT_JMRI} job is left to check.sh ({REMOTE})",
        )
    # The edited script's own tests go first so the time budget never skips them.
    narrowed = []
    for test in tests:
        folder, file = os.path.split(test)
        narrowed.append(
            (f"unit {test}", ["python3", "-m", "unittest", "discover", "-b", "-q", "-s", folder, "-p", file])
        )
    narrowed += [check for check in checks if check[0] != UNIT_JMRI]
    return narrowed, f"ran the {len(tests)} test file(s) that name {name}, not the whole {UNIT_JMRI} job: " + ", ".join(
        tests
    )


def comment_problem(root: str, path: str) -> str:
    full = os.path.realpath(path)
    rel = os.path.relpath(full, os.path.realpath(root))
    hartlib.root.use("factory/audit")
    import check_habits

    if rel.startswith("..") or not check_habits.in_scope(rel.replace(os.sep, "/")) or not os.path.isfile(full):
        return ""
    with open(full, encoding="utf-8", errors="replace") as handle:
        grown = check_habits.comment_growth(check_habits.committed(root, "HEAD", rel), handle.read(), root)
    return f"--- comments FAILED ({check_habits.WHY})\n" + "\n".join(grown) if grown else ""


def ruff_format(ruff: ModuleType, root: str, full: str, name: str) -> tuple[str, str]:
    try:
        if hasattr(ruff, "format_files") and ruff.format_files(root, [full]):
            NOTES.append(f"check_after_edit: ruff format rewrote {name}; read it again before the next edit")
    except ruff.RuffSetupError as err:
        return "", f"check_after_edit: ruff format not run on {name}: {err}"
    except ruff.RuffError as err:
        return f"--- ruff format FAILED\n{err}", ""
    return "", ""


def ruff_problem(root: str, path: str) -> str:
    """pyflakes on the edited .py file: its findings as a failure text, or "" (clean, excluded by ruff.toml or ignored
    by git, as check.sh's whole-repo run leaves them, or a file outside root, which is not this checkout's). Paths are
    compared resolved, as git gives root: a file reached through a symlink (/tmp on macOS) is still the checkout's.
    When ruff cannot run, says why on stderr in one line and gives ""."""
    root, full = os.path.realpath(root), os.path.realpath(path)
    if os.path.commonpath([root, full]) != root:
        return ""
    rel = in_checkout(root, RUFF_CHECKS)
    script = os.path.join(root, rel)
    if not os.path.isfile(script):
        missing = " or ".join(RUFF_CHECKS)
        print(f"check_after_edit: ruff not run on {os.path.basename(path)}: {root} has no {missing}", file=sys.stderr)
        return ""
    try:
        spec = importlib.util.spec_from_file_location("hart_check_ruff", script)
        if spec is None or spec.loader is None:
            raise ImportError(f"no loader for {script}")
        ruff = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ruff)
    except (Exception, SystemExit) as err:  # a broken check script is a failure to see, not a reason to pass
        return f"--- ruff FAILED\n{rel} did not load: {err!r}"
    format_failed, format_skipped = ruff_format(ruff, root, full, os.path.basename(path))
    try:
        count, out = ruff.run(root, [full])
        risen = [] if count else ruff.held_to_head(root, full)
    except ruff.RuffSetupError as err:
        print(f"check_after_edit: ruff not run on {os.path.basename(path)}: {err}", file=sys.stderr)
        return format_failed
    except ruff.RuffError as err:
        return f"--- ruff FAILED\n{err}"
    if format_skipped:
        print(format_skipped, file=sys.stderr)
    if count:
        return f"--- ruff FAILED ({count} pyflakes finding(s); ruff.toml says what is ignored)\n{out}"
    if risen:
        return "--- lint ratchet FAILED (against HEAD; check_ruff.py holds it to the base)\n" + "\n".join(risen)
    return format_failed


def toplevel(directory: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", directory, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def main() -> int:
    NOTES.clear()
    data = json.load(sys.stdin)
    path = data.get("tool_input", {}).get("file_path", "")
    watched = WATCHED.search(path.replace(os.sep, "/"))
    if not (watched or path.endswith(".py")):
        return 0
    # Check the checkout that holds the edited file: agents often edit in a worktree,
    # and CLAUDE_PROJECT_DIR would test the main checkout instead.
    root = toplevel(os.path.dirname(os.path.abspath(path))) or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    failed: list[str] = []
    if path.endswith(".py"):
        failed += [p for p in (ruff_problem(root, path), comment_problem(root, path)) if p]
    if not watched:
        return finish(path, failed, NOTES)
    try:
        checks, note = checks_for(root, path)
    except (MatchError, ManifestLoadError) as err:
        print(
            f"Quick checks not run after editing {os.path.basename(path)}: {err}. Run ./factory/check.sh.",
            file=sys.stderr,
        )
        if failed:
            print("\n".join(failed), file=sys.stderr)
        return 2
    if note:
        print(f"check_after_edit: {note}.", file=sys.stderr)
    ran_failed, not_run = run_checks(checks, root)
    over = [OVER_BUDGET.format(name=name, budget=BUDGET) for name in not_run] + NOTES
    return finish(path, failed + ran_failed, over)


def repo_python(argv: list[str]) -> list[str]:
    # why: python3 on PATH can be macOS's 3.9; run_hook.sh starts this hook on the repo's Python, as check.sh uses $PY
    at = 0
    if argv[:1] == ["env"]:
        at = 1
        while at < len(argv) and "=" in argv[at]:
            at += 1
    if argv[at : at + 1] != ["python3"]:
        return argv
    return [*argv[:at], sys.executable, *argv[at + 1 :]]


def run_checks(checks: list[Check], root: str) -> tuple[list[str], list[str]]:
    env = dict(os.environ, JMRI_LAYOUT="hart")
    failed: list[str] = []
    started = time.monotonic()
    not_run = []  # over the budget: neither a pass nor a failure, and said so on a line of its own
    for name, argv in checks:
        left = BUDGET - (time.monotonic() - started)
        if left < MIN_LEFT:  # too little time to finish
            not_run.append(name)
            continue
        t0 = time.monotonic()
        try:
            done = subprocess.run(repo_python(argv), cwd=root, env=env, capture_output=True, text=True, timeout=left)
            ok, out = done.returncode == 0, done.stdout + done.stderr
        except subprocess.TimeoutExpired:  # a slow run under load, not a failing check
            not_run.append(name)
            continue
        except OSError as err:
            ok, out = False, str(err)
        if not ok:
            failed.append(f"--- {name} FAILED ({time.monotonic() - t0:.1f}s)\n{out.strip()[-2000:]}")
    return failed, not_run


def finish(path: str, failed: list[str], notes: list[str]) -> int:
    if failed:
        print(
            f"Quick checks failed after editing {os.path.basename(path)}:\n" + "\n".join(failed + notes),
            file=sys.stderr,
        )
        return 2
    return tell(notes)


def tell(lines: list[str]) -> int:
    if lines:
        print("\n".join(lines), file=sys.stderr)
        # exit 0 shows Claude no stderr: the lines go to its context as well, so the pass is never silent
        print(
            json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n".join(lines)}})
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
