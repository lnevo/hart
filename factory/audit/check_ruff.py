#!/usr/bin/env hart-python
"""Ruff over the repo's Python: the lint rules ruff.toml selects, and `ruff format --check` on the CPython files.

    python3 factory/audit/check_ruff.py               every .py file ruff.toml does not exclude, and lint_ratchet.py
    python3 factory/audit/check_ruff.py FILE...       those files (.claude/hooks/check_after_edit.py names the edited one)
    python3 factory/audit/check_ruff.py --fix FILE... ruff format, the safe fixes of FIX_RULES, ruff format, on them

ruff.toml holds the rules, excludes and Jython ignores; the format check and --fix cover python_scope.cpython_files.
Ruff is pinned in requirements.txt: the check runs that version from the main checkout's .venv, else from PATH (CI
installs the pin there), and fails when neither holds it, since another version may report other findings.

Exit 0 when clean, 1 with findings, 2 when ruff cannot run (missing, another version, no pin, a ruff error).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402

hartlib.root.use("factory/audit")
import noqa_hold  # noqa: E402
import lint_ratchet  # noqa: E402
import python_scope  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = paths.REPO_ROOT
CONFIG = "ruff.toml"
REQUIREMENTS = "requirements.txt"
PIN = re.compile(r"ruff==(\S+)")
VERSION = re.compile(r"ruff (\S+)")
TIMEOUT = 120  # a whole-repo run takes about a second
FIX_RULES = ("B", "SIM", "UP", "PERF", "RUF", "PLW", "C4", "RET", "PIE", "F401")
KEPT = ("B010", "SIM905")
# why: run() adds these families for these folders only; a per-file ignore in ruff.toml would turn them off for --fix
CLEARED = ("factory/ci", "factory/pipeline", "factory/status")
CLEARED_RULES = ("B", "SIM", "UP", "PERF", "RUF", "PLW", "C4")
UNFORMATTED = ": unformatted: File would be reformatted"


class RuffSetupError(Exception):
    """Ruff cannot run as pinned: no pin, not installed, another version, or it could not be started."""


class RuffError(Exception):
    """Ruff ran and stopped with an error of its own (exit 2: a bad config, an unreadable file)."""


def pinned_version(root: Path) -> str:
    """The ruff version root's requirements.txt pins (its one `ruff==X` line)."""
    req = root / REQUIREMENTS
    try:
        lines = req.read_text(encoding="utf-8").splitlines()
    except OSError as err:
        raise RuffSetupError(f"cannot read {req}: {err}") from err
    pins = [m.group(1) for line in lines if (m := PIN.fullmatch(line.split("#", 1)[0].strip()))]
    if len(pins) != 1:
        raise RuffSetupError(f"{req} pins ruff {len(pins)} times (ruff==X), not once")
    return pins[0]


def candidates(root: Path) -> list[Path]:
    """Where ruff is looked for, in order: the main checkout's .venv (a worktree has none of its own), the running
    python's folder, the repo venv make venv builds (HART_VENV, default ~/.cache/hart/venv-<.python-version>), then PATH."""
    found = [paths.main_checkout(root) / ".venv" / "bin" / "ruff", Path(sys.executable).parent / "ruff"]
    venv = hart_venv(root)
    if venv:
        found.append(venv / "bin" / "ruff")
    on_path = shutil.which("ruff")
    if on_path:
        found.append(Path(on_path))
    return found


def hart_venv(root: Path) -> Path | None:
    """The repo venv: HART_VENV, else ~/.cache/hart/venv-<root's .python-version> (the twin of tools/env/repo_python.sh)."""
    env = os.environ.get("HART_VENV")
    if env:
        return Path(env).expanduser()
    try:
        version = (root / ".python-version").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path.home() / ".cache" / "hart" / f"venv-{version}" if re.fullmatch(r"[0-9.]+", version) else None


def version_of(binary: Path) -> str:
    """`ruff --version`'s version of binary."""
    try:
        done = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as err:
        raise RuffSetupError(f"{binary} --version could not run: {err}") from err
    m = VERSION.match(done.stdout.strip())
    if done.returncode != 0 or not m:
        raise RuffSetupError(f"{binary} --version answered {done.returncode}: {(done.stdout + done.stderr).strip()!r}")
    return m.group(1)


def find_ruff(pin: str, places: list[Path]) -> Path:
    """The first of places that exists and is ruff `pin`; RuffSetupError naming what was found otherwise."""
    seen = []
    for binary in places:
        if not binary.is_file():
            continue
        try:
            got = version_of(binary)
        except RuffSetupError as err:
            seen.append(str(err))
            continue
        if got == pin:
            return binary
        seen.append(f"{binary} is {got}")
    where = "; ".join(seen) if seen else "not installed at " + " or ".join(str(p) for p in places) + " or on PATH"
    raise RuffSetupError(
        f"ruff {pin} (requirements.txt) not found: {where}. "
        f"Install it with: {places[0].parent / 'pip'} install ruff=={pin}"
    )


def git_ignored(root: Path, files: list[str]) -> set[str]:
    """The files (absolute, resolved) inside root that git ignores there: ruff's whole-repo run skips them, so a file
    named alone is skipped too. None when root is not a git checkout (no .git)."""
    inside = [f for f in files if os.path.commonpath([str(root), f]) == str(root)]
    if not inside or not (root / ".git").exists():
        return set()
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
            input="\0".join(inside),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise RuffSetupError(f"git check-ignore could not run in {root}: {err}") from err
    if done.returncode not in (0, 1):
        raise RuffSetupError(f"git check-ignore in {root} answered {done.returncode}: {done.stderr.strip()}")
    return {p if os.path.isabs(p) else os.path.join(str(root), p) for p in done.stdout.split("\0") if p}


def run(root: Path, files: list[str] | None = None) -> tuple[int, str]:
    """(finding count, ruff's output) for files, or the whole of root when files is None. Each file must exist.
    Paths are resolved first (a symlinked or ../ path is the file it names), and files git ignores are not checked."""
    root = Path(os.path.realpath(root))
    config = root / CONFIG
    if not config.is_file():
        raise RuffSetupError(f"no {CONFIG} in {root}")
    targets = [str(root)] if files is None else [os.path.realpath(f) for f in files]
    if not targets:
        raise ValueError("run() was given an empty file list: pass None for the whole repo")
    missing = [t for t in targets if not os.path.isfile(t) and not os.path.isdir(t)]
    if missing:
        raise RuffSetupError("no such file: " + ", ".join(missing))
    if files is not None:
        ignored = git_ignored(root, targets)
        targets = [t for t in targets if t not in ignored]
        if not targets:
            return 0, "every file named is ignored by git"
    ruff = find_ruff(pinned_version(root), candidates(root))
    argv = [str(ruff), "check", "--config", str(config), "--no-cache", "--output-format", "concise"]
    count, out, found = check_once(ruff, root, [*argv, *targets])
    cleared = cleared_targets(root, None if files is None else targets)
    if not cleared:
        return count, out
    more, more_out, more_found = check_once(ruff, root, [*argv, "--extend-select", ",".join(CLEARED_RULES), *cleared])
    if not more:
        return count, out
    merged = list(dict.fromkeys(found + more_found))  # why: both runs report the F findings in CLEARED
    return len(merged), "\n".join(merged)


def cleared_targets(root: Path, targets: list[str] | None) -> list[str]:
    folders = [str(root / d) for d in CLEARED if (root / d).is_dir()]
    if targets is None:
        return folders
    inside = [t for t in targets if any(os.path.commonpath([d, t]) == d for d in folders)]
    # why: a target that holds a cleared folder (tools, the repo root) is checked through that folder
    below = [d for d in folders if any(os.path.commonpath([d, t]) == t for t in targets)]
    return list(dict.fromkeys(inside + below))


def check_once(ruff: Path, root: Path, argv: list[str]) -> tuple[int, str, list[str]]:
    try:
        done = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as err:
        raise RuffSetupError(f"{ruff} could not run: {err}") from err
    out = (done.stdout + done.stderr).strip()
    if done.returncode == 0:
        return 0, out, []
    if done.returncode != 1:
        raise RuffError(f"ruff stopped with exit {done.returncode}:\n{out}")
    found = [line for line in done.stdout.splitlines() if re.match(r".+:\d+:\d+: ", line)]
    if not found:  # exit 1 says it found something: output we cannot read is not a pass
        raise RuffError(f"ruff exited 1 but printed no finding this check can read:\n{out}")
    return len(found), out, found


def ruff_argv(root: Path, *args: str, config: Path | None = None) -> tuple[Path, list[str]]:
    root = Path(os.path.realpath(root))
    config = config or root / CONFIG
    if not config.is_file():
        raise RuffSetupError(f"no {config.name} in {config.parent}")
    ruff = find_ruff(pinned_version(root), candidates(root))
    return root, [str(ruff), *args[:1], "--config", str(config), "--no-cache", *args[1:]]


def call(root: Path, argv: list[str], text: str | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(argv, cwd=root, input=text, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as err:
        raise RuffSetupError(f"{argv[0]} could not run: {err}") from err


def format_scope(root: Path, files: list[str] | None = None) -> list[str]:
    root = Path(os.path.realpath(root))
    names = None
    if files is not None:
        names = [os.path.relpath(os.path.realpath(f), root) for f in files]
        names = [n for n in names if not n.startswith("..") and (root / n).is_file()]
        ignored = git_ignored(root, [str(root / n) for n in names])
        names = [n for n in names if str(root / n) not in ignored]
    try:
        found: list[str] = python_scope.cpython_files(root, names)
    except python_scope.ScopeError as err:
        raise RuffSetupError(str(err)) from err
    return found


def format_check(root: Path, files: list[str] | None = None) -> tuple[int, str]:
    names = format_scope(root, files)
    if not names:
        return 0, ""
    root, argv = ruff_argv(root, "format", "--check", "--output-format", "concise", *names)
    done = call(root, argv)
    out = (done.stdout + done.stderr).strip()
    if done.returncode == 0:
        return 0, out
    listed = [line.split(":", 1)[0] for line in done.stdout.splitlines() if line.endswith(UNFORMATTED)]
    if done.returncode != 1 or not listed:
        raise RuffError(f"ruff format --check stopped with exit {done.returncode}:\n{out}")
    return len(listed), "\n".join(listed)


def format_files(root: Path, files: list[str]) -> list[str]:
    count, listed = format_check(root, files)
    if count:
        root, argv = ruff_argv(root, "format", "-q", *listed.splitlines())
        done = call(root, argv)
        if done.returncode != 0:
            raise RuffError(f"ruff format stopped with exit {done.returncode}:\n{(done.stdout + done.stderr).strip()}")
    return listed.splitlines() if count else []


def line_length(config: Path) -> int:
    try:
        return int(python_scope.load_toml(config).get("line-length", 88))
    except (python_scope.ScopeError, ValueError) as err:
        raise RuffSetupError(f"cannot read the line-length of {config}: {err}") from err


def hold_noqa(root: Path, names: list[str], config: Path | None = None) -> None:
    width = line_length(config or Path(os.path.realpath(root)) / CONFIG)
    for name in names:
        path = Path(os.path.realpath(root)) / name
        text = path.read_text(encoding="utf-8")
        held = noqa_hold.hold(text, width)
        if held != text:
            path.write_text(held, encoding="utf-8")


def fix_passes() -> tuple[tuple[str, ...], ...]:
    rules = ",".join(FIX_RULES)
    fixes = ("--extend-select", rules, "--ignore", "RUF100", "--fixable", rules, "--unfixable", ",".join(KEPT))
    return (
        ("format", "-q"),
        ("check", "--select", "ALL", "--fixable", "RUF100", "--fix", "--exit-zero", "-q"),
        ("check", *fixes, "--fix", "--exit-zero", "-q"),
        ("format", "-q"),
    )


def format_passes() -> tuple[tuple[str, ...], ...]:
    return (("format", "-q"),)


def fixed_text(
    root: Path, rel: str, text: str, config: Path | None = None, passes: tuple[tuple[str, ...], ...] | None = None
) -> str:
    out: str = noqa_hold.hold(text, line_length(config or Path(os.path.realpath(root)) / CONFIG))
    for args in passes or fix_passes():
        root, argv = ruff_argv(root, *args, "--stdin-filename", rel, "-", config=config)
        done = call(root, argv, out)
        if done.returncode != 0:
            return text
        out = done.stdout
    return out


def fix(
    root: Path, files: list[str], config: Path | None = None, passes: tuple[tuple[str, ...], ...] | None = None
) -> list[str]:
    names = format_scope(root, files)
    if not names:
        return []
    hold_noqa(root, names, config)
    for args in passes or fix_passes():
        root, argv = ruff_argv(root, *args, config=config)
        done = call(root, [*argv, *names])
        if done.returncode != 0:
            raise RuffError(
                f"ruff {args[0]} stopped with exit {done.returncode}:\n{(done.stdout + done.stderr).strip()}"
            )
    return names


def held_to_head(root: Path, path: str) -> list[str]:
    root = Path(os.path.realpath(root))
    rel = os.path.relpath(os.path.realpath(path), root)
    if rel.startswith("..") or not (root / ".git").exists() or str(root / rel) in git_ignored(root, [str(root / rel)]):
        return []
    try:
        risen = lint_ratchet.held(root, find_ruff(pinned_version(root), candidates(root)), "HEAD", [rel])
    except (lint_ratchet.LintError, ratchet_base.BaseError) as err:
        raise RuffSetupError(f"lint ratchet: {err}") from err
    return [r.message() for r in risen]


def held_to_base(root: Path) -> list[lint_ratchet.Rise]:
    found: list[lint_ratchet.Rise] = lint_ratchet.check(root, find_ruff(pinned_version(root), candidates(root)))
    return found


def say_risen(risen: list[lint_ratchet.Rise]) -> None:
    if risen:
        print("\n".join(r.message() for r in risen))
        print(
            f"check_ruff: {len(risen)} lint count(s) rose against the base (the code card's complex, args, swallowed)"
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="*", help="files to check (default: the whole repo)")
    ap.add_argument("--fix", action="store_true", help="apply the safe fixes and ruff format to FILE... and stop")
    ap.add_argument(
        "--pin",
        action="store_true",
        help="print requirements.txt's pin as ruff==X and stop (CI and win_run.sh install it)",
    )
    args = ap.parse_args(argv)
    if args.pin:
        if args.files:
            ap.error("--pin takes no files")
        try:
            print(f"ruff=={pinned_version(ROOT)}")
        except RuffSetupError as err:
            print(f"check_ruff: {err}", file=sys.stderr)
            return 2
        return 0
    if args.fix and not args.files:
        ap.error("--fix needs the files to fix")
    try:
        if args.fix:
            print(f"check_ruff: fixed and formatted {len(fix(ROOT, args.files))} CPython file(s)")
            return 0
        count, out = run(ROOT, args.files or None)
        unformatted, listed = format_check(ROOT, args.files or None)
        risen = [] if args.files or not (ROOT / ".git").exists() else held_to_base(ROOT)
    except (RuffSetupError, RuffError, lint_ratchet.LintError, ratchet_base.BaseError) as err:
        print(f"check_ruff: {err}", file=sys.stderr)
        return 2
    say_risen(risen)
    if count:
        print(out)
        print(f"check_ruff: {count} finding(s). Fix them; ruff.toml says what is ignored and why.")
    if unformatted:
        print(listed)
        print(
            f"check_ruff: {unformatted} file(s) not as ruff format writes them. "
            "Run: python3 factory/audit/check_ruff.py --fix FILE..."
        )
    if count or unformatted or risen:
        return 1
    print("check_ruff: no findings, and every CPython file is formatted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
