#!/usr/bin/env hart-python
"""The domain manifest and its check against git: wiki/decisions/ADR-044-platform-domains.md."""

from __future__ import annotations

import sys
import tomllib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/pipeline")
import manifest_base

ROOT = hartlib.root.REPO_ROOT
MANIFEST = ROOT / "factory" / "pipeline" / "map" / "domains.toml"
NO_DOMAIN = "no_domain"


class DomainsError(Exception):
    pass


@dataclass(frozen=True)
class Domain:
    id: str
    label: str
    paths: tuple[str, ...]
    publishes: tuple[str, ...]
    lane: bool = True
    free_reads: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()

    def owns(self, path: str) -> str | None:
        # why: an exclude glob takes a file of a shared folder out of this domain's paths
        if any(manifest_base.glob_regex(g).fullmatch(path) for g in self.exclude):
            return None
        return next((g for g in self.paths if manifest_base.glob_regex(g).fullmatch(path)), None)


@dataclass(frozen=True)
class Manifest:
    domains: tuple[Domain, ...]
    no_domain: tuple[str, ...]

    def owners(self, path: str) -> list[tuple[str, str]]:
        out = [(d.id, hit) for d in self.domains if (hit := d.owns(path)) is not None]
        hit = next((g for g in self.no_domain if manifest_base.glob_regex(g).fullmatch(path)), None)
        return [*out, (NO_DOMAIN, hit)] if hit is not None else out

    def owner(self, path: str) -> str | None:
        found = self.owners(path)
        return found[0][0] if len(found) == 1 else None

    def output_of(self, path: str) -> str | None:
        # why: an output is an untracked file or folder a domain's scripts make; the longest declared prefix wins
        hits = [(len(o), d.id) for d in self.domains for o in d.outputs if path == o or path.startswith(o + "/")]
        return max(hits)[1] if hits else None

    def lane_of(self, path: str, tracked: Iterable[str]) -> str | None:
        path = path.rstrip("/")
        if (out := self.output_of(path)) is not None:
            return out
        if (own := self.owner(path)) is not None:
            return own
        below = {self.owner(f) for f in tracked if f.startswith(path + "/")}
        if below:
            return below.pop() if len(below) == 1 else None
        parts = path.split("/")
        return next(
            (o for k in range(len(parts) - 1, 0, -1) if (o := self.owner("/".join(parts[:k]))) is not None), None
        )


def _strings(entry: dict, key: str, where: str) -> tuple[str, ...]:
    value = entry.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise DomainsError(f"{where}: {key} must be a list of paths or globs")
    return tuple(value)


def load(path: Path = MANIFEST) -> Manifest:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as err:
        raise DomainsError(f"cannot read {path}: {err.strerror}") from err
    return parse(text, path.name, path)


def parse(text: str, name: str, shown: Path | str = "") -> Manifest:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise DomainsError(f"{shown or name} is not valid TOML: {err}") from err
    items = data.get("domain", [])
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise DomainsError(f"{name}: domain must be a list of tables ([[domain]])")
    return Manifest(tuple(_domain(d, name) for d in items), _strings(data, NO_DOMAIN, name))


def _domain(d: dict, name: str) -> Domain:
    did = d.get("id")
    if not isinstance(did, str) or not did or not isinstance(d.get("label"), str):
        raise DomainsError(f"{name}: every [[domain]] needs an id and a label: {d}")
    where = f"{name}: domain {did!r}"
    lane = d.get("lane", True)
    if not isinstance(lane, bool):
        raise DomainsError(f"{where}: lane must be true or false")
    free = _strings(d, "free_reads", where) if "free_reads" in d else None
    exclude = _strings(d, "exclude", where) if "exclude" in d else ()
    outputs = _strings(d, "outputs", where) if "outputs" in d else ()
    paths, publishes = _strings(d, "paths", where), _strings(d, "publishes", where)
    return Domain(did, d["label"], paths, publishes, lane, free, exclude, outputs)


def problems(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    out = [f"domain id {i!r} is repeated" for i, n in Counter(d.id for d in manifest.domains).items() if n > 1]
    out += _ownership(tracked, manifest) + _published(tracked, manifest) + _unmatched(tracked, manifest)
    return out + _free_unmatched(tracked, manifest) + _outputs(tracked, manifest)


def _ownership(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    out = []
    for path in sorted(tracked):
        found = manifest.owners(path)
        if not found:
            out.append(f"{path}: in no domain; add it to one domain's paths (or {NO_DOMAIN}) in domains.toml")
        elif len(found) > 1:
            both = " and ".join(f"{owner} ({glob})" for owner, glob in found)
            out.append(f"{path}: in more than one domain: {both}; keep it in one")
    return out


def _own_publish(manifest: Manifest, owner: str, path: str) -> bool:
    pubs = next((d.publishes for d in manifest.domains if d.id == owner), ())
    return any(path == e or path.startswith(e + "/") for e in pubs)


def _published(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    out = []
    folders = {p.rsplit("/", k)[0] for p in tracked for k in range(1, p.count("/") + 1)}
    for d in manifest.domains:
        for entry in d.publishes:
            if entry not in tracked and entry not in folders:
                out.append(f"domain {d.id!r} publishes {entry}, which git does not track")
                continue
            inside = [entry] if entry in tracked else [p for p in tracked if p.startswith(entry + "/")]
            # why: a file in no domain or in two is reported by _ownership; naming it here again would print "?"
            # why: a folder may hold files another domain owns and publishes itself (hartlib.ops in hartlib)
            owners = {o for p in inside if (o := manifest.owner(p)) is not None and not _own_publish(manifest, o, p)}
            others = sorted(owners - {d.id})
            if others:
                out.append(f"domain {d.id!r} publishes {entry}, which domain {', '.join(others)} owns")
    return out


def _unmatched(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    out = []
    for owner, globs in [(d.id, d.paths) for d in manifest.domains] + [(NO_DOMAIN, manifest.no_domain)]:
        for glob in globs:
            rx = manifest_base.glob_regex(glob)
            if not any(rx.fullmatch(p) for p in tracked):
                out.append(f"{owner}: {glob} matches no tracked path; drop it")
    for d in manifest.domains:
        for glob in d.exclude:
            rx = manifest_base.glob_regex(glob)
            inside = [
                rx.fullmatch(p) and any(manifest_base.glob_regex(g).fullmatch(p) for g in d.paths) for p in tracked
            ]
            if not any(inside):
                out.append(f"{d.id}: exclude {glob} takes out no path of {d.id}'s paths; drop it")
    return out


def lane_problems(nodes: Iterable[dict], tracked: Iterable[str], manifest: Manifest) -> list[str]:
    files = tuple(tracked)
    out = []
    for n in nodes:
        owner = manifest.lane_of(n["path"], files) if n.get("path") else None
        if owner == NO_DOMAIN:
            out.append(
                f"node {n['id']!r}: path {n['path']} is in {NO_DOMAIN}, which the map draws no box for; drop the box"
            )
        elif owner is not None and owner != n.get("domain"):
            out.append(
                f"node {n['id']!r}: path {n['path']} is owned by {owner}, not {n.get('domain')}; move the box to {owner}.toml"
            )
    return out


def free_readers(tracked: Iterable[str], manifest: Manifest) -> frozenset[str]:
    return frozenset(p for d in manifest.domains for p in _owned_matches(tracked, manifest, d, d.free_reads or ()))


def _owned_matches(tracked: Iterable[str], manifest: Manifest, d: Domain, globs: Iterable[str]) -> list[str]:
    rxs = [manifest_base.glob_regex(g) for g in globs]
    return [p for p in tracked if any(rx.fullmatch(p) for rx in rxs) and manifest.owner(p) == d.id] if rxs else []


def _outputs(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    out = []
    listed = Counter(o for d in manifest.domains for o in d.outputs)
    for d in manifest.domains:
        for entry in d.outputs:
            if entry.endswith("/") or entry.startswith("./") or any(c in entry for c in "*?["):
                out.append(
                    f"domain {d.id!r} lists output {entry}; write a plain path with no trailing /, leading ./ or glob"
                )
            elif listed[entry] > 1:
                out.append(f"output {entry} is listed by more than one domain; keep it in one")
            elif entry in tracked or any(p.startswith(entry + "/") for p in tracked):
                out.append(f"domain {d.id!r} lists output {entry}, which git tracks; own tracked paths through paths")
    return sorted(set(out))


def _free_unmatched(tracked: frozenset[str], manifest: Manifest) -> list[str]:
    return [
        f"{d.id}: free_reads {glob} matches no tracked path {d.id} owns; drop it"
        for d in manifest.domains
        for glob in d.free_reads or ()
        if not _owned_matches(tracked, manifest, d, [glob])
    ]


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
