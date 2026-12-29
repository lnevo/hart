"""The fake bin, stage_env and package readers the deploy tests share, out of test_deploy_stage.py's imports."""

from __future__ import annotations

import atexit
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402
from small_tree import NOOP_PY  # noqa: E402

ROOT = root.REPO_ROOT
FAKE_BROKER = "192.0.2.10"


def python_stub(tmp: Path, digicon_dry: bool = False) -> None:
    """A python3 in the fake bin that stands in for the deploy's tables freshness check (build_tables.py --check,
    which regenerates the whole panel and is factory/check.sh's own job): it logs the call in tables_check.log and
    passes, or fails as a stale file does while `tmp`/tables_stale exists (as a missing plugin does, exit 3, while
    `tmp`/tables_no_plugin exists, and a source error, exit 2, while `tmp`/tables_source_error exists); the Digicon check fails while
    `tmp`/digicon_enabled exists. The gate's CI pass check (ci_pass.py) is logged in ci_pass.log and says CI covers
    the commit while `tmp`/ci_pass_skip exists. Both CI questions (G0c's is not logged) otherwise run for real against
    the gh stand-in (fake_bin), which fails, or get that same answer here while `tmp`/ci_quick exists. With `digicon_dry` (keep_repo_tables) a
    writing call of the Digicon SML script runs as a dry run and is logged in gates.log. A script that is only the small
    tree's NOOP_PY ends here with its exit 0, and every other python3 call goes to the real one unchanged."""
    real = shutil.which("python3")
    dry = (
        f"""  if [[ "$a" == */disable_digicon_sml_in_tables.py && " $* " != *" --dry-run "* && " $* " != *" --check "* ]]; then
    echo "python3 $*" >>"{tmp}/gates.log"
    exec "{real}" "$@" --dry-run
  fi
"""
        if digicon_dry
        else ""
    )
    tool = tmp / "bin/python3"
    tool.write_text(
        f"""#!/bin/bash
for a in "$@"; do
{dry}  if [[ "$a" == */disable_digicon_sml_in_tables.py && -f "{tmp}/digicon_enabled" ]]; then
    echo "ERROR: tables.xml has 1 Digicon SML destination(s) Enabled=yes" >&2
    exit 1
  fi
  if [[ "$a" == */tools/hosts/deploy/ci_pass.py && " $* " != *" --main-red "* ]]; then
    echo "python3 $*" >>"{tmp}/ci_pass.log"
    if [[ -f "{tmp}/ci_pass_skip" ]]; then
      echo "skipped G4: CI full pass for 0123456789ab (stand-in)"
      exit 0
    fi
  fi
  if [[ "$a" == */tools/hosts/deploy/ci_*.py && -f "{tmp}/ci_quick" ]]; then
    [[ "$a" == */ci_wait.py || " $* " == *" --main-red "* ]] || {{ echo "ran G4: no CI pass (stand-in)"; exit 1; }}
    echo "main red check: could not ask GitHub (stand-in); not blocking"
    exit 0
  fi
  if [[ "$a" == */jmri/build/schematic/build_tables.py ]]; then
    echo "python3 $*" >>"{tmp}/tables_check.log"
    if [[ -f "{tmp}/tables_stale" ]]; then
      echo "STALE: jmri/layouts/hart/output/tables.xml is not what jmri/build/schematic/build_tables.py writes" >&2
      exit 1
    fi
    if [[ -f "{tmp}/tables_no_plugin" ]]; then
      echo "build_tables.py: the schematic-maps plugin: not checked out" >&2
      exit 3
    fi
    if [[ -f "{tmp}/tables_source_error" ]]; then
      echo "build_tables.py: discovered_sml.xml names masts the tables do not hold" >&2
      exit 2
    fi
    exit 0
  fi
done
[[ ! -f "$1" || "$(<"$1")" != "{NOOP_PY.strip()}" ]] || exit 0
exec "{real}" "$@"
""",
        encoding="utf-8",
    )
    tool.chmod(0o755)


def fake_bin(tmp: Path) -> Path:
    """ssh and scp that record any call and fail, so a stage that reached for the network fails; a gh that logs to
    gh.log and fails, so the gate's CI pass check (tools/hosts/deploy/ci_pass.py) never reaches GitHub and G4 runs;
    and the python3 stand-in for the tables freshness check (python_stub)."""
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    for name in ("ssh", "scp"):
        tool = bin_dir / name
        tool.write_text(f'#!/bin/sh\necho "{name} $*" >>"{tmp}/network.log"\nexit 99\n', encoding="utf-8")
        tool.chmod(0o755)
    if shutil.which("sha256sum"):  # why: shasum is a Perl script, 25 ms a start for the same digest
        (bin_dir / "shasum").write_text('#!/bin/sh\n[ "$1 $2" = "-a 256" ] && shift 2 && exec sha256sum "$@"\nexit 2\n')
        (bin_dir / "shasum").chmod(0o755)
    gh = bin_dir / "gh"
    gh.write_text(
        f'#!/bin/sh\necho "gh $*" >>"{tmp}/gh.log"\necho "stand-in: no GitHub in the tests" >&2\nexit 4\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    python_stub(tmp)
    return bin_dir


def keep_repo_tables(tmp: Path) -> None:
    """For tests that run the deploy for real (no --dry-run): a guard that the deploy never rewrites the repo's
    tables.xml. The deploy only checks Digicon (--check, R9c: the generator applies the rule); should a step call the
    script to write again, it runs as a dry run and is logged in gates.log, which the tests require to stay absent.
    Call after stage_env: it replaces the fake bin's python3 (python_stub)."""
    python_stub(tmp, digicon_dry=True)


def stage_env(tmp: Path) -> dict[str, str]:
    """The environment of a test deploy: hosts that cannot resolve (fake_bin), and HOME and JMRI_HOME in `tmp`, so the
    Mac's own JMRI profile and JMRI_UserFiles are `tmp`/home's (empty until a test fills them), never the real ones."""
    env = dict(os.environ)
    for name in list(env):
        if name.startswith(("HART_", "_hart")) or name in ("MQTT_HOST", "JMRI_JSON", "PI_HOST"):
            del env[name]
    env.update(
        PATH=f"{fake_bin(tmp)}{os.pathsep}{env.get('PATH', '')}",
        HART_ENV_FILE=str(tmp / "no-hart.env"),
        HOME=str(tmp / "home"),
        HART_HOLDS_DIR=str(tmp / "holds"),  # why: the deploy lock is not a Mac install; keep it out of HOME
        HART_EVENTS_DIR="off",
        JMRI_HOME=str(tmp / "jmri"),
        HART_PI_SSH="pi.example.invalid",
        HART_WIN_SSH="nobody@win.example.invalid",
        HART_WIN_SSH_PORT="1",
        HART_PI_USERFILES="/srv/fake-pi/JMRI_UserFiles",
        HART_WIN_USERFILES="X:/fake-win/JMRI_UserFiles",
        HART_MQTT_BROKER=FAKE_BROKER,
        # the gate's own pull of a changed Pi (autopull_pi_changes) runs only in the tests that stub it
        HART_NO_AUTOPULL="1",
        # the owner's own operating flag must not stop a test deploy
        HART_OPERATING_FLAG=str(tmp / "no-operating-flag"),
        # the gate's origin/main check (check_on_main) against HEAD itself: passes on any branch, and no fetch
        HART_MAIN_REF="HEAD",
        PY="python3",  # why: the deploy steps run $PY; python3 is the fake bin's stand-in (python_stub)
        # why: no bytecode in the live checkout; a cache prefix of its own made each python3 compile the stdlib again
        PYTHONDONTWRITEBYTECODE="1",
    )
    # why: the steps start dirname 30 times a run; this exported bash function answers for a plain path
    env["BASH_FUNC_dirname%%"] = '() { [[ $# = 1 && $1 == /*/*[!/] ]] && echo "${1%/*}" || command dirname "$@"; }'
    return env


_REUSE_ROOT: Path | None = None


def stage_reuse_dir(env: dict[str, str]) -> str:
    # why: one folder per process and per copied-in settings; tests whose build must run drop HART_STAGE_REUSE
    global _REUSE_ROOT
    if _REUSE_ROOT is None:
        _REUSE_ROOT = Path(tempfile.mkdtemp(prefix="hart-stage-reuse-"))
        atexit.register(shutil.rmtree, _REUSE_ROOT, True)
    key = "\0".join(env.get(n, "") for n in ("HART_MQTT_BROKER", "HART_PI_USERFILES", "HART_WIN_USERFILES"))
    return str(_REUSE_ROOT / hashlib.sha256(key.encode()).hexdigest()[:16])


def read_stamp(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def git(*args: str, repo: Path = ROOT, raw: bool = False):
    """git's output in `repo`, stripped text, or the bytes as they are with `raw`."""
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout
    return out if raw else out.decode().strip()
