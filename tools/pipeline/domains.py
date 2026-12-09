#!/usr/bin/env python3
"""domains.py

The platform's domain manifest (ADR-044): tools/pipeline/map/domains.toml names the seven domains, the tracked paths
each owns (`paths`, globs) and the files each publishes for other domains to read (`publishes`). The same file lists
the pipeline map's lanes, which tools/pipeline/map_sources.py reads; a domain with `lane = false` (Core) is no lane,
and a lane with `paths = []` (extras) owns no path. Tracked paths in no domain are listed in the top-level
`no_domain`.

problems() is what tools/audit/tests/test_domains.py holds the repo to: every tracked path matches exactly one
domain's paths or no_domain, every published entry is a tracked file or folder its own domain owns, every glob
matches a tracked path, and the ids are unique.

    python3 tools/pipeline/domains.py      the tracked paths per domain, then every problem (exit 1 on a problem)
"""

from __future__ import annotations

import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("tools/pipeline")
import manifest_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
MANIFEST = ROOT / "tools" / "pipeline" / "map" / "domains.toml"
NO_DOMAIN = "no_domain"


class DomainsError(Exception):
    """The manifest cannot be read or has the wrong shape; the message names the file and the entry."""


@dataclass(frozen=True)
class Domain:
    id: str
    label: str
    paths: tuple[str, ...]
    publishes: tuple[str, ...]
    lane: bool = True


@dataclass(frozen=True)
class Manifest:
    domains: tuple[Domain, ...]
    no_domain: tuple[str, ...]

    def owners(self, path: str) -> list[tuple[str, str]]:
        """(domain id, the first of its globs that matches) for each domain whose paths match `path`, and
        (NO_DOMAIN, glob) when no_domain does, in the manifest's order."""
        out = []
        for owner, globs in [(d.id, d.paths) for d in self.domains] + [(NO_DOMAIN, self.no_domain)]:
            hit = next((g for g in globs if manifest_base.glob_regex(g).fullmatch(path)), None)
            if hit is not None:
                out.append((owner, hit))
        return out

    def owner(self, path: str) -> str | None:
        """The one domain id (or NO_DOMAIN) that owns `path`, or None when none or several do."""
        found = self.owners(path)
        return found[0][0] if len(found) == 1 else None


def _strings(entry: dict, key: str, where: str) -> tuple[str, ...]:
    value = entry.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise DomainsError(f"{where}: {key} must be a list of paths or globs")
    return tuple(value)


def load(path: Path = MANIFEST) -> Manifest:
    """The manifest in `path`; DomainsError when it cannot be read or a [[domain]] lacks id, label, paths or
    publishes."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise DomainsError(f"cannot read {path}: {err.strerror}") from err
    except tomllib.TOMLDecodeError as err:
        raise DomainsError(f"{path} is not valid TOML: {err}") from err
    items = data.get("domain", [])
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise DomainsError(f"{path.name}: domain must be a list of tables ([[domain]])")
    domains = []
    for d in items:
        did = d.get("id")
        if not isinstance(did, str) or not did or not isinstance(d.get("label"), str):
            raise DomainsError(f"{path.name}: every [[domain]] needs an id and a label: {d}")
        where = f"{path.name}: domain {did!r}"
        lane = d.get("lane", True)
        if not isinstance(lane, bool):
            raise DomainsError(f"{where}: lane must be true or false")
        domains.append(Domain(did, d["label"], _strings(d, "paths", where), _strings(d, "publishes", where), lane))
    return Manifest(tuple(domains), _strings(data, NO_DOMAIN, path.name))


def problems(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    """One line per problem of `manifest` against the tracked file paths; empty when it holds."""
    out = [f"domain id {i!r} is repeated" for i, n in Counter(d.id for d in manifest.domains).items() if n > 1]
    for path in sorted(tracked):
        found = manifest.owners(path)
        if not found:
            out.append(f"{path}: in no domain; add it to one domain's paths (or {NO_DOMAIN}) in domains.toml")
        elif len(found) > 1:
            both = " and ".join(f"{owner} ({glob})" for owner, glob in found)
            out.append(f"{path}: in more than one domain: {both}; keep it in one")
    folders = {p.rsplit("/", k)[0] for p in tracked for k in range(1, p.count("/") + 1)}
    for d in manifest.domains:
        for entry in d.publishes:
            if entry not in tracked and entry not in folders:
                out.append(f"domain {d.id!r} publishes {entry}, which git does not track")
                continue
            # a folder is owned by the domain that owns its files
            inside = [entry] if entry in tracked else [p for p in tracked if p.startswith(entry + "/")]
            # why: a file in no domain or in two is reported above; naming it here again would print "?"
            others = sorted({o for p in inside if (o := manifest.owner(p)) is not None} - {d.id})
            if others:
                out.append(f"domain {d.id!r} publishes {entry}, which domain {', '.join(others)} owns")
    for owner, globs in [(d.id, d.paths) for d in manifest.domains] + [(NO_DOMAIN, manifest.no_domain)]:
        for glob in globs:
            rx = manifest_base.glob_regex(glob)
            if not any(rx.fullmatch(p) for p in tracked):
                out.append(f"{owner}: {glob} matches no tracked path; drop it")
    return out


def main() -> int:
    try:
        manifest = load()
        tracked = manifest_base.tracked_files()
    except (DomainsError, manifest_base.ManifestError) as err:
        print(f"domains: {err}", file=sys.stderr)
        return 1
    counts = Counter(manifest.owner(p) for p in tracked)
    for d in manifest.domains:
        print(f"{d.id:8} {counts[d.id]:5} paths, {len(d.publishes):3} published  {d.label}")
    print(f"{NO_DOMAIN:8} {counts[NO_DOMAIN]:5} paths")
    found = problems(tracked, manifest)
    for line in found:
        print(f"domains: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
