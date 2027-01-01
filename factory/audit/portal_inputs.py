#!/usr/bin/env hart-python
"""Exit 0 when this checkout changes something the public site build reads, 3 when it does not.

    python3 factory/audit/portal_inputs.py            # compares with origin/main
    python3 factory/audit/portal_inputs.py --list     # also prints the changed site inputs

factory/check.sh skips the portal build check (www/scripts/check_portal_build.py) only when this
exits 3; any other exit (a crash included) runs it. A tables-only or CATS-only change then does not
rebuild the whole site. The deploy (www/scripts/deploy_hartrailroad.sh) always runs the portal
check, with its count comparison.

Changed means: committed since the merge base with origin/main, staged, unstaged or untracked,
with renames listed under both paths. A submodule checked out at another commit than the one
recorded is not a change; a commit or a staged change that moves a submodule is.
The site inputs are SITE_PREFIXES (www/, the folders prepare_site.py copies from through
MIRROR_PREFIXES, the site package builders (jmri/build/site) and the folders the www/scripts modules import from: ops/hart-ops/card_pipeline,
tools/hartlib/src), the tools outside them it loads to write a page (SITE_TOOLS: the
layout renderer the layout index loads, ADR-036; the wiring model's scripts are under docs/) plus every source
named in jmri/build/site/published-files.json. The tables page and the built JSON read tables.xml, the device master,
stations.csv, the CATS desk and the wiring model, which check.sh checks on its own (tables-browser, layout-index,
layout-index-cats, wiring-json build the same files in memory), so a data-only change does not rebuild the site.

When no merge base can be found (no origin/main, a shallow clone), or git fails, this says why and exits 0:
run the check. factory/ci/changed_kind.py --git reads the changed paths the same way (check.sh's docs-only path).
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import git_cmd  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
MANIFEST = Path("jmri/build/site/published-files.json")
SITE_PREFIXES = ("www/", "ops/", "docs/", "external/", "media/", "tools/hartlib/src/", "jmri/build/site/")
# Tools outside SITE_PREFIXES that the build loads to write a page it publishes (prepare_site.BUILT_PAGES)
SITE_TOOLS = (
    # why: www/scripts/ux_measure.py imports them, and the unit-portal tests run it
    "factory/agent/ux_facts.py",
    # why: www/scripts/site_timing.py writes the site check's per-part timing rows through it
    "factory/pipeline/timing_rows.py",
    # why: site_views.py and jmri/build/site/agents_facts.py read the rulings files through it (the rule page's data, the page counts)
    "factory/audit/check_rulings.py",
)
# The schematic PNG's renderer: render_le_layout.py and the parts it imports from beside it (render_le_layout.SOURCES)
RENDERER = "jmri/layouts/hart/scripts/render_le_"
DEPLOY_READS = (
    "www/",
    "jmri/layouts/hart/data/",
    "jmri/layouts/hart/output/",
    "jmri/layouts/hart/parked/",
    "jmri/layouts/hart/scripts/hide_",
    "jmri/layouts/hart/scripts/panel_status",
    "jmri/layouts/hart/scripts/speedmatch/dashboard/static/",
    "jmri/resources/",
    "jmri/scripts/",
    # why: the track plan page is built from these
    "jmri/build/anyrail/",
    "jmri/layouts/hart/scripts/speedmatch/routes.json",
    "jmri/build/site/",
    "ops/hart-ops/publications/build_industries_json.py",
    "ops/hart-ops/publications/industries_text.json",
    "cats/panels/",
    "cats/scripts/render_cats_panel.py",
    "ops/crew-call/",
    "external/crew-call",
    "ops/hart-ops/operator_logos/",
    "ops/hart-ops/data/industries.csv",
    "ops/hart-ops/data/HART_Spot_Waybills.csv",
    # why: the site's crew.json and the shelf's revisions are built from these
    "ops/hart-ops/data/crew.json",
    "ops/hart-ops/data/industry_history.csv",
    "ops/hart-ops/data/customers.csv",
    "ops/hart-ops/data/sts_locations.csv",
    "ops/hart-ops/data/sts_shipments.csv",
    "ops/hart-ops/data/spot_assignments.csv",
    "ops/hart-ops/data/spot_usages.csv",
    "ops/hart-ops/data/sts_snapshot/",
    "ops/hart-ops/publications/build_crew_json.py",
    "ops/hart-ops/publications/crew_",
    "ops/hart-ops/publications/industry_facts.py",
    "ops/lib/hartops/",
    "ops/hart-ops/card_pipeline/private_name.py",
    "docs/wiring/scripts/",
    "docs/wiring/node_grid.csv",
    "docs/wiring/lcos-lower-plan.json",
    "docs/wiring/README.md",
    "tools/hartlib/src/hartlib/layout/",
    "tools/hosts/remote/",
    "tools/hosts/pi/jython_scripts.txt",
    "wiki/rulings.toml",
    "archive/rulings-withdrawn.toml",
    ".claude/agents/",
    RENDERER,
)
SKILL_FILES = ".claude/skills/*/SKILL.md"
NO_CHANGE = 3


class ChangedFilesError(Exception):
    """git could not say what this checkout changes; the message says why."""


class GitCouldNotRun(ChangedFilesError):
    """git did not run or did not finish (missing, timed out): not an answer about the branch."""


def _said(f: git_cmd.GitFailure) -> ChangedFilesError:
    if f.cause is not None:
        return GitCouldNotRun(f"git {f.args[0]} could not run: {f.cause}")
    detail = f.stderr.strip().splitlines()[-1] if f.stderr.strip() else f"exit {f.code}"
    return ChangedFilesError(f"git {' '.join(f.args)} failed: {detail}")


_git = functools.partial(git_cmd.git, error=ChangedFilesError, say=_said, strip=False, timeout=60)


def git_lines(root: Path, *args: str) -> list[str]:
    """`git -C root ARGS`'s non-empty output lines; GitCouldNotRun when git does not run, ChangedFilesError when it
    exits non-zero (the message names the command and git's last error line)."""
    return [line for line in _git(*args, cwd=root).splitlines() if line]


def git_paths(root: Path, command: str, *args: str) -> list[str]:
    """The paths a listing command (diff --name-only, ls-files) prints, read NUL-separated (`-z`): without it git
    quotes a path with a byte outside printable ASCII (core.quotePath), a U+202F in a file name for one, and the
    name read back is not the file's. Errors as git_lines."""
    return [p for p in _git(command, "-z", *args, cwd=root).split("\0") if p]


def changed_files(root: Path, base: str = "origin/main") -> list[str]:
    """Paths changed against the merge base with `base`, including uncommitted and untracked.

    Raises ChangedFilesError when git cannot say (no merge base with `base`: a shallow clone, no such branch)."""
    try:
        merge_base = git_lines(root, "merge-base", base, "HEAD")
    except GitCouldNotRun:
        raise
    except ChangedFilesError as e:
        raise ChangedFilesError(f"no merge base with {base} (a shallow clone, or no {base}): {e}") from e
    if len(merge_base) != 1:
        raise ChangedFilesError(f"no merge base with {base}: git merge-base printed {merge_base!r}")
    committed = git_paths(root, "diff", "--name-only", "--no-renames", merge_base[0], "HEAD")
    working = git_paths(root, "diff", "--name-only", "--no-renames", "--ignore-submodules=all", "HEAD")
    # a staged submodule move is a change of the branch (the working diff above leaves every submodule out)
    staged = git_paths(root, "diff", "--cached", "--name-only", "--no-renames", "--ignore-submodules=dirty", "HEAD")
    untracked = git_paths(root, "ls-files", "--others", "--exclude-standard")
    return sorted(set(committed) | set(working) | set(staged) | set(untracked))


def manifest_sources(root: Path) -> set[str]:
    path = root / MANIFEST
    if not path.is_file():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8")).values())


def site_inputs(paths: list[str], sources: set[str]) -> list[str]:
    return [
        p
        for p in paths
        if p.startswith(SITE_PREFIXES)
        or p in SITE_TOOLS
        or p in sources
        or (p.startswith(RENDERER) and p.endswith(".py"))
    ]


def deploy_inputs(root: Path, paths: list[str]) -> list[str]:
    try:
        sources = manifest_sources(root)
    except (OSError, ValueError, AttributeError, TypeError):
        return paths
    return [
        p
        for p in paths
        if "/tests/" not in p and (p.startswith(DEPLOY_READS) or Path(p).match(SKILL_FILES) or p in sources)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    try:
        paths = changed_files(ROOT, args.base)
    except ChangedFilesError as e:
        print(f"{e}; treating the site as changed")
        return 0
    hits = site_inputs(paths, manifest_sources(ROOT))
    if args.list:
        print("\n".join(hits))
    if not hits:
        print(f"{len(paths)} changed files against {args.base}, none a site input")
    return 0 if hits else NO_CHANGE


if __name__ == "__main__":
    sys.exit(main())
