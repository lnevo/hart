#!/usr/bin/env hart-python
"""Lane RP-L1 of archive/history/wiki/projects/repo-python.md: make venv and the repo-Python check (make ready, land, check)."""

from __future__ import annotations

import argparse
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
VERSION_FILE = ".python-version"
REQUIREMENTS = "requirements.txt"
PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)")
FIX = "run make venv"
# why: PyMuPDF depends on onnxruntime, which has no wheel for 3.15; PyMuPDF itself runs without it (lane RP-L2)
NO_DEPS = frozenset({"PyMuPDF"})
LAUNCHER = "factory/bin/hart-python"
LINK_DIR = Path("~/.local/bin").expanduser()
LAUNCHER_NOTE = (
    "note: hart-python is not on PATH, so a script run by its #!/usr/bin/env hart-python line fails: "
    "run make venv, and add the folder it names to PATH"
)


def wanted_version(root: Path) -> str:
    try:
        text = (root / VERSION_FILE).read_text(encoding="utf-8").strip()
    except OSError as err:
        raise ValueError(f"cannot read {root / VERSION_FILE}: {err.strerror}") from err
    if not re.fullmatch(r"3\.\d+", text):
        raise ValueError(f"{root / VERSION_FILE} holds {text!r}, not a version such as 3.13")
    return text


def pins(root: Path) -> list[tuple[str, str]]:
    out = []
    for line in (root / REQUIREMENTS).read_text(encoding="utf-8").splitlines():
        if not (text := line.split("#", 1)[0].strip()):
            continue
        if not (m := PIN.fullmatch(text)):
            raise ValueError(f"{REQUIREMENTS} line {text!r} is not name==version, which the check reads")
        out.append((m.group(1), m.group(2)))
    return out


def installed(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def problem(
    root: Path,
    executable: str,
    version: Sequence[int],
    have: Callable[[str], str | None] = installed,
) -> str:
    running = ".".join(str(n) for n in version[:3])
    try:
        want = wanted_version(root)
        wanted = pins(root)
    except (OSError, ValueError) as err:
        return f"repo python is {executable} {running}, but {err}"
    parts = [int(n) for n in want.split(".")]
    if list(version[: len(parts)]) != parts:
        return f"repo python is {executable} {running}, want {want}: {FIX}"
    missing = [f"{name}=={pin}" for name, pin in wanted if have(name) is None]
    if not missing:
        return ""
    more = f" and {len(missing) - 1} more" if len(missing) > 1 else ""
    return f"repo python is {executable} {running}, missing {missing[0]}{more}: {FIX}"


def drift(root: Path, have: Callable[[str], str | None] = installed) -> str:
    # why: the venv is shared by every worktree, so a pin one branch bumps must not stop the others (review of #2204)
    try:
        wanted = pins(root)
    except (OSError, ValueError):
        return ""
    off = [f"{name} {got} (pin {pin})" for name, pin in wanted if (got := have(name)) not in (None, pin)]
    if not off:
        return ""
    return f"note: the venv has {', '.join(off)}; make venv brings it to this checkout's pins"


def tool_pins(root: Path) -> list[str]:
    hartlib.root.use("factory/audit", root=root)
    import check_mypy
    import check_ruff

    return [f"ruff=={check_ruff.pinned_version(root)}", f"mypy=={check_mypy.pinned_version(root)}"]


def venv_python(venv: Path) -> Path:
    return venv / "bin" / "python"


def venv_steps(root: Path, venv: Path, python: str, venv_version: str | None) -> list[list[str]]:
    steps = []
    here = f"{sys.version_info[0]}.{sys.version_info[1]}"
    if venv_version != here:
        # why: a venv of another version (or one that no longer runs) is rebuilt, not upgraded in place
        steps.append([python, "-m", "venv", *(["--clear"] if venv_version else []), str(venv)])
    pip = [str(venv_python(venv)), "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
    wanted = [(name, pin) for name, pin in pins(root) if name not in NO_DEPS]
    steps.append([*pip, *dict.fromkeys([*(f"{name}=={pin}" for name, pin in wanted), *tool_pins(root)])])
    if rest := [f"{name}=={pin}" for name, pin in pins(root) if name in NO_DEPS]:
        steps.append([*pip, "--no-deps", *rest])
    steps.append([str(venv_python(venv)), str(Path(__file__).resolve()), "check", "--root", str(root)])
    return steps


def existing_version(venv: Path) -> str | None:
    if not venv_python(venv).exists():
        return None
    code = "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
    try:
        done = subprocess.run([str(venv_python(venv)), "-c", code], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "broken"
    return done.stdout.strip() if done.returncode == 0 else "broken"


def link_launcher(root: Path, link_dir: Path, path_env: str, dry_run: bool = False) -> str:
    # why: the link names the main checkout's launcher, so it outlives the worktree make venv ran in
    target = main_checkout(root) / LAUNCHER
    on_path = {os.path.normpath(os.path.expanduser(p)) for p in path_env.split(os.pathsep) if p}
    if os.path.normpath(link_dir) not in on_path:
        return (
            f"make venv: {link_dir} is not on PATH; add {target.parent} to PATH for hart-python (the shebangs' Python)"
        )
    if not target.is_file():
        return f"make venv: {target} is not there yet (the main checkout is behind); run make venv again once it has it"
    link = link_dir / "hart-python"
    if link.is_symlink() and os.readlink(link) == str(target):
        return f"make venv: {link} -> {target}"
    if link.exists() and not link.is_symlink():
        return f"make venv: {link} is a file, not a link, and is left as is; hart-python is {target}"
    if dry_run:
        return f"+ ln -sf {target} {link}"
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    return f"make venv: linked {link} -> {target}"


def launcher_note(which: Callable[[str], str | None] = shutil.which) -> str:
    return "" if which("hart-python") else LAUNCHER_NOTE


def build(root: Path, venv: Path, dry_run: bool, link_dir: Path = LINK_DIR) -> int:
    try:
        want = wanted_version(root)
    except ValueError as err:
        print(f"make venv: {err}", file=sys.stderr)
        return 2
    here = f"{sys.version_info[0]}.{sys.version_info[1]}"
    if here != want:
        print(f"make venv: run under python{want}, not {sys.executable} {here}", file=sys.stderr)
        return 2
    for step in venv_steps(root, venv, sys.executable, existing_version(venv)):
        print("+ " + " ".join(step), flush=True)
        if dry_run:
            continue
        if subprocess.run(step).returncode != 0:
            print(f"make venv: {step[1]} {step[2]} failed (above); {venv} is not ready", file=sys.stderr)
            return 1
    if not dry_run:
        print(f"make venv: {venv_python(venv)} is ready")
    try:
        print(link_launcher(root, link_dir, os.environ.get("PATH", ""), dry_run))
    except OSError as err:
        # why: the venv is built and usable; only the shebangs' launcher link is missing
        print(f"make venv: warning: cannot link hart-python into {link_dir}: {err}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The repo's Python: make venv builds it, check guards make ready.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check", help="this Python against .python-version and requirements.txt's pins")
    check.add_argument("--root", type=Path, default=ROOT, help="the checkout to read (tests)")
    venv = sub.add_parser("venv", help="build or update the venv")
    venv.add_argument("--venv", type=Path, required=True)
    venv.add_argument("--root", type=Path, default=ROOT, help="the checkout to read (tests)")
    venv.add_argument("--dry-run", action="store_true", help="print the commands only")
    venv.add_argument("--link-dir", type=Path, default=LINK_DIR, help="where hart-python is linked (tests)")
    args = ap.parse_args(argv)
    if args.cmd == "venv":
        return build(args.root, args.venv, args.dry_run, args.link_dir)
    line = problem(args.root, sys.executable, sys.version_info[:3])
    if line:
        print(line, file=sys.stderr)
        return 1
    for note in (drift(args.root), launcher_note()):
        if note:
            print(note, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
