"""The UX slices' page names as site paths, for www/scripts/ux_measure.py: archive/history/wiki/projects/ux-eight.md (U-L0)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# why: "every page under /crew/": all sitemap paths below that folder
UNDER = re.compile(r"every page under (/[\w./-]*/)")
# why: "/behind/ (the hub, agents, ...)" or "the ten /ai/ pages (clinic, ...)": names inside are relative to the folder
GROUP = re.compile(r"(/[\w./-]*/)(?:\s+pages)?\s*\(([^()]*)\)")
TOKEN = re.compile(r"`?(/[\w./-]*|[A-Za-z0-9][\w./-]*)`?")
HUB = {"hub"}
# why: plain words of the slice prose; any other word that names no page is reported as unresolved
WORDS = frozenset(
    "the and its of a an pages page every under other same five four ten under it with also takes library cut "
    "sheets hub".split()
)


@dataclass
class Resolved:
    pages: dict[int, list[str]]
    unresolved: dict[int, list[str]] = field(default_factory=dict)
    ambiguous: dict[int, list[str]] = field(default_factory=dict)
    parked: dict[int, list[str]] = field(default_factory=dict)

    def all_pages(self) -> list[str]:
        return sorted({p for pages in self.pages.values() for p in pages})

    def live(self) -> dict[int, list[str]]:
        # why: a page taken off the site (parked) leaves the sitemap; a slice none of whose pages is left drops out (LE-12)
        if self.ambiguous:
            raise ValueError(f"slice names that match more than one sitemap page: {self.ambiguous}")
        # why: a name on no sitemap page that was never a www/ page either is a typo, not a parked page (LE-12b)
        if self.unresolved:
            raise ValueError(f"slice names on no sitemap page that were never a page in www/: {self.unresolved}")
        out = {n: pages for n, pages in self.pages.items() if pages}
        if not out:
            raise ValueError("no slice page is on the sitemap")
        return out


def sitemap_paths(xml: str, base: str) -> list[str]:
    root = base.rstrip("/")
    out = []
    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml):
        if loc.startswith(root + "/") or loc == root:
            out.append(loc[len(root) :] or "/")
    return sorted(set(out))


def site_path(file: str) -> str:
    # why: www/a/index.html is served as /a/, www/a/b.html as /a/b.html
    rel = file.removeprefix("www/")
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel.removesuffix("index.html")
    return "/" + rel


def site_history(repo: Path, commit: str) -> list[str]:
    # why: every www/ page any commit up to this one touched, deleted ones too: a slice name on none of them is a typo
    done = subprocess.run(
        ["git", "-C", str(repo), "log", "-z", "--no-renames", "--format=", "--name-only", commit, "--", "www/"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise ValueError(f"git log {commit} -- www/: {done.stderr.strip()}")
    files = {f.strip("\n") for f in done.stdout.split("\0")}
    return sorted({site_path(f) for f in files if f.startswith("www/") and f.endswith(".html")})


def _stem(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")


def resolve_name(token: str, context: str, paths: list[str]) -> list[str]:
    word = token.strip("`").rstrip(".,;")
    if word == "/":
        return ["/"] if "/" in paths else []
    if context and word in HUB:
        return [context] if context in paths else []
    if word.startswith("/") or context:
        base = word if word.startswith("/") else context + word.lstrip("/")
        base = "/" + base.strip("/")
        exact = [p for p in (base + "/", base + ".html") if p in paths]
        if exact:
            return exact
        return [p for p in paths if p.startswith(base + "/")] if "/" in word.strip("/") or word.endswith("/") else []
    if "/" in word.strip("/"):
        return resolve_name("/" + word, "", paths)
    return [p for p in paths if p != "/" and _stem(p) == word]


def resolve_text(
    text: str, paths: list[str], aliases: Mapping[str, list[str]], history: list[str] | None = None
) -> tuple[set[str], list[str], list[str], list[str]]:
    found: set[str] = set()
    unresolved: list[str] = []
    ambiguous: list[str] = []
    parked: list[str] = []
    for phrase, targets in aliases.items():
        if phrase in text:
            found.update(t for t in targets if t in paths)
            for t in targets:
                if t not in paths:
                    (parked if history is not None and t in history else unresolved).append(t)
            text = text.replace(phrase, " ")
    covered = UNDER.findall(text)
    for folder in covered:
        found.update(p for p in paths if p.startswith(folder))
    text = UNDER.sub(lambda m: m.group(1), text)

    def take(chunk: str, context: str) -> None:
        for m in TOKEN.finditer(chunk):
            word = m.group(1).rstrip(".,;")
            if word.lower() in WORDS and not (context and word in HUB):
                continue
            hits = resolve_name(word, context, paths)
            if len(hits) > 1 and not word.endswith("/") and "/" not in word.strip("/"):
                ambiguous.append(f"{context}{word}: {', '.join(hits)}")
            elif hits:
                found.update(hits)
            elif not any(context.startswith(c) for c in covered) or not context:
                was_page = history is not None and resolve_name(word, context, history)
                (parked if was_page else unresolved).append(context + word)

    for m in GROUP.finditer(text):
        found.update(resolve_name(m.group(1), "", paths))
        take(m.group(2), m.group(1))
    take(GROUP.sub(" ", text), "")
    return found, unresolved, ambiguous, parked


def resolve(
    slices: Iterable[Mapping[str, Any]],
    paths: list[str],
    aliases: Mapping[str, list[str]],
    history: list[str] | None = None,
) -> Resolved:
    # why: with no history every name off the sitemap is unresolved, and live() fails on it
    out = Resolved(pages={})
    for s in slices:
        text = "; ".join([s["pages"], *s.get("also", [])])
        found, unresolved, ambiguous, parked = resolve_text(text, paths, aliases, history)
        out.pages[s["n"]] = sorted(found)
        if unresolved:
            out.unresolved[s["n"]] = unresolved
        if ambiguous:
            out.ambiguous[s["n"]] = ambiguous
        if parked:
            out.parked[s["n"]] = parked
    return out
