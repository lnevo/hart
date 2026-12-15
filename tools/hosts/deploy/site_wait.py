"""When a website deploy waits for main's push run: owner decision D1214-1fbf (docs/hosts/DEPLOY.md, G0c)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

GATE = "the deploy script or its gate"
GATE_PATHS = (
    "www/scripts/deploy_hartrailroad.sh",
    "www/scripts/check_portal_build.py",
    "tools/hosts/deploy/ci_pass.py",
    "tools/hosts/deploy/ci_wait.py",
    "tools/hosts/deploy/site_wait.py",
    "factory/agent/holds.py",
    ".github/workflows/check.yml",
)
BUILDER = "code that builds pages or data"
# why: test_site_wait holds these to the pipeline map's generators that write www/data/
BUILDER_PATHS = (
    "www/scripts/*.py",
    "www/scripts/*.js",
    "www/scripts/*.sh",
    "docs/wiring/scripts/lcos_head_rules.py",
    "jmri/layouts/hart/scripts/speedmatch/dashboard/export_site_runs.py",
    "ops/hart-ops/card_pipeline/site_gallery.py",
    "ops/hart-ops/publications/build_crew_json.py",
    "ops/hart-ops/publications/crew_master.py",
)
SERVER = "server config"
SERVER_NAMES = (".htaccess", "_headers", "_redirects", "robots.txt", "sitemap.xml", "llms.txt", ".user.ini")
SERVER_PATHS = ("www/*.php", "www/*nginx*.conf")
FEED = "a new data feed"
FEED_SUFFIXES = (".json", ".xml", ".csv", ".rss", ".atom", ".geojson", ".ics", ".jsonl")
# why: tests of the builders ship nothing to the site
NEVER_PATHS = ("*/tests/*",)


@dataclass(frozen=True)
class Change:
    path: str
    added: bool = False


def _any(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(path, p) for p in patterns)


def kind(change: Change, old_dirs: frozenset[str]) -> str | None:
    path = change.path
    if _any(path, NEVER_PATHS):
        return None
    if _any(path, GATE_PATHS):
        return GATE
    if _any(path, BUILDER_PATHS):
        return BUILDER
    p = PurePosixPath(path)
    if path.startswith("www/") and (p.name in SERVER_NAMES or _any(path, SERVER_PATHS)):
        return SERVER
    # why: a file added to an existing feed's folder (a new speed-match run) is not a new feed; www/data/'s top is
    if change.added and path.startswith("www/") and not path.startswith("www/scripts/") and p.suffix in FEED_SUFFIXES:
        folder = str(p.parent)
        if folder == "www/data" or folder not in old_dirs:
            return FEED
    return None


def reasons(changes: Iterable[Change], old_dirs: frozenset[str]) -> list[tuple[str, str]]:
    return [(c.path, k) for c in changes if (k := kind(c, old_dirs)) is not None]
