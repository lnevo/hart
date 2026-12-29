"""The Pi's apply step (tools/hosts/pi/apply_hart_package_local.sh) run on this machine against a made-up deploy drop.

The drop holds the files the apply step needs to finish plus the ones a test names; the Pi's JMRI_UserFiles, home
and JMRI profile are folders in a temporary directory. ssh, scp, sudo, systemctl and loginctl on PATH log their call
and fail, so nothing reaches a host. pgrep on PATH matches its pattern (grep -E) against the process command lines a
test gives, and ps lists them with made-up pids; with none, nothing runs.
install_ops_files.sh and install_roster.sh in the drop only log their call: their own tests cover them.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
APPLY = ROOT / "tools/hosts/pi/apply_hart_package_local.sh"
PATCH = ROOT / "cats/scripts/patch_jmri_startup.py"
WINDOW_SIZES = ROOT / "tools/hosts/panel_window_sizes.py"
COMMON_SH = ROOT / "tools/hosts/deploy/common.sh"


def common_sh_array(name: str) -> tuple[str, ...]:
    """The words of the one-line bash array `name=(...)` in tools/hosts/deploy/common.sh, the list stage.sh ships."""
    found = re.findall(rf"^{re.escape(name)}=\(([^)]*)\)$", COMMON_SH.read_text(encoding="utf-8"), re.MULTILINE)
    if len(found) != 1:
        raise ValueError(f"{COMMON_SH}: expected one line {name}=(...), found {len(found)}")
    return tuple(shlex.split(found[0]))


# The hartlib modules the package carries for the two profile scripts.
HARTLIB_HOST_MODULES = common_sh_array("HARTLIB_HOST_MODULES")
# The Pi's JMRI profile, as the apply step names it under $HOME.
PROFILE = Path(".jmri/TCS_MQTT.jmri/profile/profile.xml")
NETWORK = ("ssh", "scp", "sudo", "systemctl", "loginctl")
LOGGER = '#!/bin/bash\necho "$(basename "$0") $*" >>"$PI_DROP_LOG"\n'
# pgrep [options] PATTERN: exit 0 when a line of the process list matches PATTERN, 1 when none does.
PGREP = LOGGER + 'grep -Eq -- "${@: -1}" "$PI_DROP_PROCESSES"\n'
# ps (any options): the process list as "<pid> <command line>", pids from 1001; PI_DROP_PS_FAILS=1 makes it fail.
PS = LOGGER + (
    '[ "${PI_DROP_PS_FAILS:-0}" = 1 ] && exit 1\n'
    'n=1000; while IFS= read -r line; do n=$((n + 1)); echo "$n $line"; done <"$PI_DROP_PROCESSES"\n'
)
# The helper the apply step sources from the drop, as the deploy stages it (tools/hosts/pi -> cats/scripts/pi).
PROFILE_MATCH = ROOT / "tools/hosts/pi/jmri_profile_match.sh"
# The apply step's own step for the saved panel window sizes, which it runs from the drop.
WINDOW_STEP = ROOT / "tools/hosts/pi/panel_window_sizes.sh"
# The list of the jython the hosts install and its reader, which the apply step sources from the drop.
JYTHON_LIST = ROOT / "tools/hosts/pi/jython_scripts.txt"
JYTHON_READER = ROOT / "tools/hosts/pi/jython_list.sh"


class JythonRow(NamedTuple):
    """One row of jython_scripts.txt: its role (startup, macpi, pi, sibling, part) and its path in the repo and package."""

    role: str
    path: str


def jython_rows(listing: Path = JYTHON_LIST) -> tuple[JythonRow, ...]:
    """The rows of `listing` as jython_list.sh reads them (the reader runs in bash); ValueError with its message
    when it refuses the file."""
    done = subprocess.run(
        ["bash", "-c", 'source "$1" && jython_list "$2"', "jython_list", str(JYTHON_READER), str(listing)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if done.returncode != 0:
        raise ValueError(f"jython_list.sh refused {listing}: {done.stderr.strip()}")
    return tuple(JythonRow(*line.split(" ", 1)) for line in done.stdout.splitlines())


JYTHON = jython_rows()
# The drop's files the apply step reads on every run, whatever a test adds.
REQUIRED: dict[str, str] = {
    "cats/scripts/pi/jmri_profile_match.sh": PROFILE_MATCH.read_text(encoding="utf-8"),
    "cats/scripts/pi/panel_window_sizes.sh": WINDOW_STEP.read_text(encoding="utf-8"),
    "cats/scripts/pi/jython_scripts.txt": JYTHON_LIST.read_text(encoding="utf-8"),
    "cats/scripts/pi/jython_list.sh": JYTHON_READER.read_text(encoding="utf-8"),
    # each script the list names, as a one-line stand-in: the apply step stops on a package without one
    **{row.path: f"# {row.role}\n" for row in JYTHON},
    "cats/scripts/install_ops_files.sh": LOGGER,
    "cats/scripts/pi/install_roster.sh": LOGGER,
    "cats/scripts/pi/launch_cats.sh": "#!/bin/bash\n",
    "cats/scripts/pi/JMRI_CATS": "#!/bin/bash\n",
    "cats/scripts/pi/README_CATS.txt": "CATS\n",
    "cats/panels/HART_CTC.xml": "<panel/>\n",
    "cats/panels/HART_ABS.xml": "<panel/>\n",
}
START_UP = """<?xml version="1.0" encoding="UTF-8"?>
<auxiliary-configuration>
  <startup>
{entries}
  </startup>
</auxiliary-configuration>
"""
PERFORM = (
    '    <perform name="{name}" type="ScriptFile" enabled="yes" '
    'class="jmri.util.startup.configurexml.PerformScriptModelXml"/>'
)


def profile_scripts() -> dict[str, str]:
    """The package's two JMRI profile scripts and the part of hartlib they import, at their paths in the package."""
    hartlib = ROOT / "tools/hartlib/src/hartlib"
    return {
        "cats/scripts/patch_jmri_startup.py": PATCH.read_text(encoding="utf-8"),
        "cats/scripts/panel_window_sizes.py": WINDOW_SIZES.read_text(encoding="utf-8"),
        **{
            f"tools/hartlib/src/hartlib/{name}": (hartlib / name).read_text(encoding="utf-8")
            for name in HARTLIB_HOST_MODULES
        },
    }


def window_size_scripts() -> dict[str, str]:
    # why: without the Start Up patch and with one jython script listed, an apply starts Python once and few processes
    scripts = profile_scripts()
    del scripts["cats/scripts/patch_jmri_startup.py"]
    return {**scripts, "cats/scripts/pi/jython_scripts.txt": f"{JYTHON[0].role} {JYTHON[0].path}\n"}


def start_up(*names: str) -> str:
    """A profile.xml whose Start Up list runs the scripts `names`, in order."""
    return START_UP.format(entries="\n".join(PERFORM.format(name=n) for n in names))


@dataclass(frozen=True)
class PiHost:
    """The made-up Pi after one apply: where it installed, what it printed, and the calls it logged."""

    drop: Path
    home: Path
    user_files: Path
    code: int
    out: str
    calls: list[str]

    @property
    def profile(self) -> Path:
        return self.home / PROFILE


def _write(root: Path, files: Mapping[str, str | bytes]) -> None:
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(body, encoding="utf-8")
        if rel.endswith(".sh"):
            path.chmod(0o755)


def _env(drop: Path, home: Path, user_files: Path, bin_dir: Path, log: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HART", "JMRI_", "XDG_", "DBUS_"))}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        HART=str(drop),
        HOME=str(home),
        HART_EVENTS_DIR="off",
        JMRI_USERFILES=str(user_files),
        JMRI_HOME=str(home / "JMRI"),
        PI_DROP_LOG=str(log),
        PI_DROP_PROCESSES=str(log.parent / "processes.txt"),
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


@contextmanager
def applied(
    package: Mapping[str, str | bytes],
    installed: Mapping[str, str | bytes] | None = None,
    profile: str | None = None,
    processes: Sequence[str] = (),
    env: Mapping[str, str] | None = None,
    omit: Collection[str] = (),
    mtime: int | None = None,
    script: Path = APPLY,
) -> Iterator[PiHost]:
    """Run the apply step on a drop holding REQUIRED and `package` (paths inside the package). `installed` is what
    the Pi holds before, by path under its home; `profile`, when given, is its JMRI profile.xml. `processes`: the command
    lines of the processes running, which pgrep searches. `env`: more variables for the apply step (as ship_pi.sh passes HART_PI_PROFILE).
    `omit`: paths of REQUIRED the drop leaves out (KeyError for a path REQUIRED does not hold). `script`: what runs
    on the drop, the whole apply step or one step of it (WINDOW_STEP)."""
    unknown = sorted(set(omit) - set(REQUIRED))
    if unknown:
        raise KeyError(f"not in REQUIRED, nothing to omit: {unknown}")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        # the apply step refuses a drop outside /tmp/hart-deploy.*, and removes the drop when it ends
        drop = Path(tempfile.mkdtemp(prefix="hart-deploy.", dir="/tmp"))
        try:
            home, bin_dir, log = tmp / "home", tmp / "bin", tmp / "calls.log"
            user_files = home / "JMRI_UserFiles"
            _write(drop, {**{k: v for k, v in REQUIRED.items() if k not in omit}, **package})
            _write(home, dict(installed or {}))
            if mtime is not None:
                for base, names in ((drop, package), (home, installed or {})):
                    for rel in names:
                        os.utime(base / rel, (mtime, mtime))
            if profile is not None:
                _write(home, {str(PROFILE): profile})
            bin_dir.mkdir()
            for tool in NETWORK:
                (bin_dir / tool).write_text(LOGGER + "exit 99\n", encoding="utf-8")
                (bin_dir / tool).chmod(0o755)
            for tool, body in (("pgrep", PGREP), ("ps", PS)):
                (bin_dir / tool).write_text(body, encoding="utf-8")
                (bin_dir / tool).chmod(0o755)
            log.touch()
            procs = tmp / "processes.txt"
            procs.write_text("".join(f"{line}\n" for line in processes), encoding="utf-8")
            done = subprocess.run(
                ["bash", str(script)],
                env={**_env(drop, home, user_files, bin_dir, log), **dict(env or {})},
                capture_output=True,
                text=True,
                timeout=120,
            )
            yield PiHost(
                drop,
                home,
                user_files,
                done.returncode,
                done.stdout + done.stderr,
                log.read_text(encoding="utf-8").splitlines(),
            )
        finally:
            shutil.rmtree(drop, ignore_errors=True)


def files_under(root: Path) -> list[str]:
    """Every file under `root`, by path relative to it, sorted."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
