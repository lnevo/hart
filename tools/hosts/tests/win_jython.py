"""The jython the Windows apply step installs (tools/hosts/windows/jython_list.ps1, Get-JythonSources), for tests.

With pwsh on PATH the reader itself runs, on a list and a package folder given here. Without it, windows_jython
takes the rows of jython_scripts.txt (read by jython_list.sh, as pi_drop does) whose role is in the reader's
$JythonWindowsRoles, so the Windows set still follows the one list and the roles the reader declares.
"""

from __future__ import annotations

import atexit
import functools
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from pi_drop import JYTHON_LIST, ROOT, jython_rows

READER = ROOT / "tools/hosts/windows/jython_list.ps1"
PWSH = shutil.which("pwsh") or shutil.which("powershell")
# Runs each line of stdin in its own scope and answers with one line of JSON: what it printed, or what it threw.
SERVE = (
    "$ErrorActionPreference = 'Stop'; while ($line = [Console]::In.ReadLine()) { $r = try { "
    '@{ out = @(& ([scriptblock]::Create($line)) 6>&1 | % { "$_" }) } } catch { @{ error = "$_" } }; ConvertTo-Json $r -Compress }'
)


class PwshError(Exception):
    """The command threw; the message is what it said."""


def declared_roles(name: str) -> tuple[str, ...]:
    """The roles the reader assigns to `name` (JythonRoles or JythonWindowsRoles): its one `$name = @('a', ...)`."""
    found = re.findall(rf"^\${name} = @\(([^)]*)\)$", READER.read_text(encoding="utf-8"), re.M)
    if len(found) != 1:
        raise AssertionError(f"{READER.name}: expected one ${name} = @(...) line, found {len(found)}")
    return tuple(re.findall(r"'([a-z]+)'", found[0]))


@functools.cache
def _shell() -> subprocess.Popen[str]:
    """The one pwsh of this test process; it ends when its stdin closes, at exit."""
    assert PWSH, "pwsh is not installed"
    args = [PWSH, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SERVE]
    shell = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    atexit.register(shell.communicate)
    return shell


def pwsh(command: str, *paths: Path) -> list[str]:
    """The lines `command` prints in the shared pwsh; each {} in it takes the next of `paths`, quoted."""
    shell = _shell()
    assert shell.stdin and shell.stdout
    print(command.format(*("'" + str(p).replace("'", "''") + "'" for p in paths)), file=shell.stdin, flush=True)
    timer = threading.Timer(120, shell.kill)
    timer.start()
    answer = shell.stdout.readline()
    timer.cancel()
    if not answer:
        shell.kill()
        _shell.cache_clear()
        raise AssertionError(f"pwsh ended or gave no answer in 120 s: {command}")
    result = json.loads(answer)
    if "error" in result:
        raise PwshError(result["error"])
    return result["out"]


def run_reader(listing: Path, package: Path) -> list[str]:
    """Get-JythonSources on `listing` and `package` in pwsh: each source path, relative to `package`, as posix."""
    lines = pwsh(". {}; (Get-JythonSources -List {} -Package {})", READER, listing, package)
    return [Path(line).relative_to(package).as_posix() for line in lines]


def windows_jython(listing: Path = JYTHON_LIST, package: Path = ROOT) -> list[str]:
    """The repo paths Windows installs from `listing`, in list order (`package`: where the reader looks for them)."""
    if PWSH is not None:
        return run_reader(listing, package)
    roles = declared_roles("JythonWindowsRoles")
    return [row.path for row in jython_rows(listing) if row.role in roles]
