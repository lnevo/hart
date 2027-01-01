from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

REPO = root.REPO_ROOT
ORIGIN = "https://github.com/example/hart.git"  # why: ci_pass.py reads the repository name from origin
SPLIT_SHA = "a" * 64
OPERATIONS = (
    "Operations.xml",
    "OperationsCarRoster.xml",
    "OperationsEngineRoster.xml",
    "OperationsLocationRoster.xml",
    "OperationsRouteRoster.xml",
    "OperationsTrainRoster.xml",
)
NOOP_PY = "raise SystemExit(0)\n"
DEPLOY_ROW_PY = (  # why: the deploy's event as the script asked for it, one line a call
    "import os, sys\n"
    "with open(os.environ['HART_TEST_TMP'] + '/deploy_row.log', 'a') as out:\n"
    "    print(*sys.argv[1:], sep='|', file=out)\n"
)
PLACEHOLDER_PY = (
    "jmri/layouts/hart/scripts/audit_panel_contracts.py",
    "jmri/layouts/hart/scripts/disable_digicon_sml_in_tables.py",
    "jmri/build/schematic/build_tables.py",
    "jmri/build/schematic/check_approved.py",
    "external/model-railroad-skills/plugins/schematic-maps/schematic/slots.py",
    "tools/hosts/deploy/deploy_lock.py",
    "tools/hosts/live_paths.py",
)
STAGE_RECORDER = r"""#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
dir=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --pi) DO_PI=1 ;;
    --win) DO_WIN=1 ;;
    -*) echo "stage.sh: unknown option: $1" >&2; exit 1 ;;
    *) dir="$1" ;;
  esac
  shift
done
[[ -n "$dir" ]] || { echo "Usage: stage.sh [--pi] [--win] DIR" >&2; exit 1; }
[[ "$DO_PI" -eq 1 || "$DO_WIN" -eq 1 ]] || { DO_PI=1; DO_WIN=1; }
tmp="${HART_TEST_TMP:-$HOME}" # why: the redeploy runs this under env -i, which keeps HOME only
echo "stage pi=$DO_PI win=$DO_WIN" >>"$tmp/builds.log"
[[ ! -f "$tmp/fail_stage" ]] || { echo "stand-in: staging failed" >&2; exit 1; }
rm -rf "$dir"
[[ "$DO_PI" -eq 0 ]] || { mkdir -p "$dir/pi"; cp "$TABLES" "$dir/pi/tables.xml"; }
[[ "$DO_WIN" -eq 0 ]] || { mkdir -p "$dir/win"; cp "$TABLES" "$dir/win/tables.xml"; }
"""
SHIP_MAC_RECORDER = r"""#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
[[ $# -eq 0 ]] || { echo "Usage: ship_mac.sh" >&2; exit 1; }
refuse_before_changing
deploy_facts
tables_facts
check_mac_store || exit 1
echo "ship_mac" >>"$HART_TEST_TMP/ship_mac.log"
write_deploy_stamp "${HOME}/JMRI_UserFiles/cats/deploy_stamp.txt" mac
echo "deploy stamp -> ${HOME}/JMRI_UserFiles/cats/deploy_stamp.txt"
"""
ROSTER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<roster-config><roster>\n'
    '<locomotive id="a" fileName="a.xml" dccAddress="3"/>\n</roster></roster-config>\n'
)

# why: the deploy lock tests need the real lock; this stand-in runs this checkout's deploy_lock.py, which finds its imports
REAL_HOLDS_PY = (
    f"import runpy\nrunpy.run_path({str(REPO / 'tools/hosts/deploy/deploy_lock.py')!r}, run_name='__main__')\n"
)

# why: load_env.sh starts 18 subshells to pick nine settings, and each deploy step sources it; the same picks, in one shell
PICK_AT = "_hart_export HART_MQTT_BROKER MQTT_HOST HART_MQTT_HOST\n"
PICK = r"""_hart_export() {
  local name="$1" n v="" d
  for n in "$@"; do eval "v=\"\${v:-\${_hart_env_${n}:-}}\""; done
  for n in "$@"; do eval "v=\"\${v:-\${${n}:-}}\""; done
  eval "d=\"\${_hart_def_${name}:-}\""
  [[ -n "$v" ]] || v="$d"
  [[ -z "$d" || "$v" != "$d" ]] || HART_DEFAULTED="$HART_DEFAULTED $name"
  export "$name=$v"
}
"""

_TREES: dict[bool, Path] = {}


def git(tree: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-C", str(tree), *args],
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tree),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def write(tree: Path, rel: str, text: str, mode: int | None = None) -> None:
    path = tree / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)


def copy_env(tree: Path) -> None:
    """tools/env of a test's own tree: this checkout's files, load_env.sh with PICK (test_load_env.py tests the real one)."""
    (tree / "tools/env").mkdir(parents=True, exist_ok=True)
    for name in ("load_env.sh", "defaults.env", "repo_python.sh"):
        shutil.copy2(REPO / "tools/env" / name, tree / "tools/env" / name)
    text = (REPO / "tools/env/load_env.sh").read_text(encoding="utf-8")
    if text.count(PICK_AT) != 1:
        raise RuntimeError("tools/env/load_env.sh changed: update PICK_AT and PICK in small_tree.py")
    (tree / "tools/env/load_env.sh").write_text(text.replace(PICK_AT, PICK + PICK_AT), encoding="utf-8")


def build(tree: Path, holds: bool = False) -> Path:
    tree.mkdir(parents=True)
    shutil.copytree(
        REPO / "tools/hosts",
        tree / "tools/hosts",
        ignore=shutil.ignore_patterns("tests", "__pycache__", "web", "sandbox", "remote"),
    )
    copy_env(tree)
    # why: the deploy's phase rows (tools/hosts/deploy/timing.sh) are written by this file's step_timing
    write(tree, "factory/pipeline/step_timings.sh", (REPO / "factory/pipeline/step_timings.sh").read_text("utf-8"))
    write(tree, "tools/hosts/deploy/deploy_row.py", DEPLOY_ROW_PY)
    for rel in PLACEHOLDER_PY:
        write(tree, rel, REAL_HOLDS_PY if holds and rel == "tools/hosts/deploy/deploy_lock.py" else NOOP_PY)
    write(tree, "tools/hosts/pi/jython_scripts.txt", "startup a.py\n")  # why: read six times a run, installed never
    write(tree, "tools/hosts/deploy/stage.sh", STAGE_RECORDER, 0o755)
    write(tree, "tools/hosts/deploy/ship_mac.sh", SHIP_MAC_RECORDER, 0o755)
    write(tree, "jmri/layouts/hart/output/tables.xml", "<x/>\n")
    for name in OPERATIONS:
        write(tree, f"jmri/layouts/hart/operations/{name}", f"<{name[:-4]}/>\n")
    write(tree, "jmri/layouts/hart/roster/roster.xml", ROSTER)
    write(tree, "jmri/layouts/hart/roster/roster/a.xml", "<locomotive-config/>\n")
    write(tree, "jmri/layouts/hart/data/store_splits.csv", f"sha256,note\n{SPLIT_SHA},a merged Store\n")
    git(tree, "init", "-q", "-b", "main")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "small tree")
    git(tree, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tree, "remote", "add", "origin", ORIGIN)
    return tree


def get(holds: bool = False) -> Path:
    if holds not in _TREES:
        base = Path(tempfile.mkdtemp(prefix="hart-small-tree-"))
        atexit.register(shutil.rmtree, base, True)
        _TREES[holds] = build(base / "hart", holds)
    return _TREES[holds]


def status(tree: Path) -> str:
    return git(tree, "status", "--porcelain", "-uall")


def check_unchanged(case: unittest.TestCase, tree: Path) -> None:
    before = status(tree)
    case.assertEqual("", before, "the small tree was not clean before the test")
    case.addCleanup(lambda: case.assertEqual(before, status(tree), "the deploy changed the small tree"))
