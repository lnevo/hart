#!/usr/bin/env hart-python
"""make whois FILE=<path>, lane P-L26 of wiki/projects/process-reset.md; the map desc says what it prints."""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo", "factory/pipeline")
import agent_docs_map  # noqa: E402
import manifest  # noqa: E402
import orient  # noqa: E402
import orient_overlap  # noqa: E402
import pipeline_query  # noqa: E402

ROOT: Path = hartlib.root.REPO_ROOT
AGENTS_DIR = Path(".claude/agents")
GUARDS_SH = "factory/ci/guards.sh"
FOLDER_LIMIT = 12
FOLDER_WORD = re.compile(r"(?<![\w./-])((?:[\w.-]+/)+)(?![\w*-]|\.\w)")
FILE_WORD = re.compile(r"(?<![\w./*-])((?:[\w.-]+/)*[\w*-][\w.*-]*\.\w+|[A-Z][a-z]+file)(?![\w/*-])")
READ_ONLY = re.compile(r"^\s*Read-only\b")
FALLBACK = "no other named agent owns"
DESCRIPTION = (
    "Who works on a repo path (claims, worktrees, open PRs), what writes and reads it (the pipeline map), its "
    "AGENTS.md and owning agent, and the checks.toml steps that read it, so where a new check on it goes."
)


@dataclass(frozen=True)
class Agent:
    name: str
    description: str


@dataclass(frozen=True)
class CheckHit:
    job: str
    script: str
    how: str
    pattern: str
    guard: bool


def under(path: str, prefix: str) -> bool:
    return prefix == "." or path == prefix or path.startswith(prefix.rstrip("/") + "/")


def folders_above(path: str) -> list[str]:
    return [p.as_posix() for p in PurePosixPath(path).parents if p.as_posix() != "."]


def names_path(text: str, path: str) -> str | None:
    names = [path] + [f + "/" for f in folders_above(path)] + [f for f in folders_above(path) if "/" in f]
    for name in names:
        if re.search(rf"(?<![\w./-]){re.escape(name)}(?![\w-]|\.\w|/\w)", text):
            return name
    return None


def claim_lines(
    claims: Iterable[tuple[orient.Claim, str]], path: str, read_page: Callable[[orient.Claim], str]
) -> list[str]:
    out = []
    for c, state in claims:
        page = (orient.PROJECTS / c.page).as_posix()
        if page == path:
            why = "on this page"
        else:
            hit = names_path(read_page(c), path)
            if hit is None:
                continue
            why = f"{page} names {hit}"
        out.append(f"  {c.branch}, since {c.since} ({why}; {state})")
    return out


def page_text(c: orient.Claim) -> str:
    for base in (Path(c.path), ROOT):
        try:
            text: str = (base / orient.PROJECTS / c.page).read_text(encoding="utf-8")
            return text
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def work_lines(places: dict[str, list[str]], path: str) -> list[str]:
    by_place: dict[str, list[str]] = {}
    for changed, labels in places.items():
        if under(changed, path):
            for label in labels:
                by_place.setdefault(label, []).append(changed)
    out = []
    for label in sorted(by_place):
        files = sorted(by_place[label])
        shown = (
            ""
            if files == [path]
            else f": {', '.join(files[:3])}" + (f" and {len(files) - 3} more" if len(files) > 3 else "")
        )
        out.append(f"  {label}{shown}")
    return out


def claims_part(path: str) -> list[str]:
    try:
        wt = orient.load_worktrees_module()
        trees = orient.read_trees(wt)
        claims, _problems = orient.read_claims(trees, wt)
    except orient.OrientError as err:
        return [f"Claims and work: not read ({err})"]
    out = ["Claims (a wiki/projects page that names it):"]
    out += claim_lines(claims, path, page_text) or ["  none"]
    places, notes = orient_overlap.collect(trees[0].path, trees)
    out.append("Worktrees changing it (commits since origin/main and uncommitted files):")
    out += work_lines(places, path) or ["  none"]
    out += [f"  note: {n}" for n in notes]
    return out


def pr_lines(prs: list[dict], path: str) -> list[str]:
    out = []
    for p in sorted(prs, key=lambda p: p["number"]):
        files = [f["path"] for f in p.get("files") or [] if isinstance(f, dict) and isinstance(f.get("path"), str)]
        hits = [f for f in files if under(f, path)]
        if hits:
            more = "" if hits == [path] else f" ({len(hits)} file{'s' if len(hits) > 1 else ''})"
            out.append(f"  #{p['number']} {p.get('title', '')} [{p.get('headRefName', '')}]{more}")
    return out


def prs_part(path: str, prs: list[dict] | str | None) -> list[str]:
    if prs is None:
        return ["Open PRs: not checked (--offline)"]
    if isinstance(prs, str):
        return [f"Open PRs: not checked ({prs})"]
    return ["Open PRs touching it:", *(pr_lines(prs, path) or ["  none"])]


def box_lines(g: pipeline_query.Graph, nid: str, heading: str) -> list[str]:
    text, _ = pipeline_query.cmd_node(g, argparse.Namespace(name=nid))
    return [heading, *(f"  {line}" for line in text.splitlines())]


def pipeline_part(g: pipeline_query.Graph, path: str) -> tuple[list[str], str]:
    try:
        nid = g.resolve(path)
    except pipeline_query.QueryError:
        nid = ""
    if nid:
        return box_lines(g, nid, "Pipeline (its map box):"), str(g.nodes[nid].get("domain", ""))
    inside = sorted(i for p, i in g.by_path.items() if under(p, path) and p != path)
    if inside:
        out = [f"Pipeline: no box for {path}; {len(inside)} box(es) inside it:"]
        out += [f"  {pipeline_query.line(g.nodes[i])}" for i in inside[:FOLDER_LIMIT]]
        if len(inside) > FOLDER_LIMIT:
            out.append(f"  and {len(inside) - FOLDER_LIMIT} more: python3 factory/repo/pipeline_query.py find {path}")
        domains = {str(g.nodes[i].get("domain", "")) for i in inside}
        return out, domains.pop() if len(domains) == 1 else ""
    above = next((g.by_path[f] for f in folders_above(path) if f in g.by_path), "")
    if above:
        heading = f"Pipeline: no box for {path}; the box of the folder above it stands for it:"
        return box_lines(g, above, heading), str(g.nodes[above].get("domain", ""))
    return [f"Pipeline: no map box for {path}, in it or above it (factory/pipeline/map/ declares none)"], ""


def agents_docs(path: str, root: Path = ROOT) -> list[str]:
    start = [path] if (root / path).is_dir() else []
    out = []
    for folder in [*start, *folders_above(path), "."]:
        doc = PurePosixPath(folder) / "AGENTS.md" if folder != "." else PurePosixPath("AGENTS.md")
        if (root / doc).is_file():
            out.append(doc.as_posix())
    return out


def read_agents(root: Path = ROOT) -> list[Agent]:
    out = []
    for f in sorted((root / AGENTS_DIR).glob("*.md")):
        rel = f.relative_to(root).as_posix()
        try:
            out.append(Agent(f.stem, agent_docs_map.front_description(rel, f.read_text(encoding="utf-8"))))
        except (OSError, UnicodeDecodeError, agent_docs_map.AgentDocsMapError):
            continue
    return out


def named(description: str, path: str) -> list[tuple[int, str]]:
    hits = [(len(f), f) for f in (w.rstrip("/") for w in FOLDER_WORD.findall(description)) if under(path, f)]
    hits += [(len(path) + 1, f) for f in FILE_WORD.findall(description) if fnmatch.fnmatchcase(path, f)]
    return hits


def owners(agents: list[Agent], path: str) -> tuple[list[str], str]:
    best: set[str] = set()
    rank, label = 0, ""
    for a in agents:
        if READ_ONLY.match(a.description):
            continue
        for r, name in named(a.description, path):
            if r > rank:
                best, rank, label = set(), r, name if r > len(path) else name + "/"
            if r == rank:
                best.add(a.name)
    if best:
        return sorted(best), label
    return sorted(a.name for a in agents if FALLBACK in a.description), ""


def rules_part(path: str, root: Path = ROOT) -> list[str]:
    docs = agents_docs(path, root)
    out = [
        f"Rules: {docs[0]}" + (f" (then {', '.join(docs[1:])})" if docs[1:] else "") if docs else "Rules: no AGENTS.md"
    ]
    names, folder = owners(read_agents(root), path)
    if folder:
        out.append(f"Owner: {', '.join(names)} (its description names {folder})")
    elif names:
        out.append(f"Owner: {', '.join(names)} (no agent names a folder above it; this one takes such paths)")
    else:
        out.append("Owner: no named agent")
    return out


def guard_names(root: Path = ROOT) -> set[str] | str:
    env = {k: v for k, v in os.environ.items() if k != "CHECK_ONLY"}
    try:
        done = subprocess.run(
            ["bash", str(root / GUARDS_SH), "--names"], capture_output=True, text=True, env=env, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired) as err:
        return str(err)
    if done.returncode != 0:
        return str(orient.first_line(done.stderr or done.stdout))
    return set(done.stdout.split())


HOW_ORDER = ("runs it", "names it", "names a folder above it", "names a path inside it", "a glob covers it")
SPECIFIC = HOW_ORDER[1:4]


def match_how(pattern: str, path: str) -> str | None:
    if manifest.is_glob(pattern):
        return "a glob covers it" if manifest.covers(pattern, path) else None
    if pattern == path:
        return "names it"
    if under(path, pattern):
        return "names a folder above it"
    if under(pattern, path):
        return "names a path inside it"
    return None


def check_hits(decls: dict[str, tuple[manifest.Declared, ...]], path: str, guards: set[str]) -> list[CheckHit]:
    out = []
    for job, declared in decls.items():
        for d in declared:
            if under(d.script, path):
                out.append(CheckHit(job, d.script, "runs it", d.script, job in guards))
                continue
            found = [(HOW_ORDER.index(h), -len(p), h, p) for p in d.patterns if (h := match_how(p, path))]
            if found:
                _, _, how, pattern = min(found)
                out.append(CheckHit(job, d.script, how, pattern, job in guards))
    return sorted(out, key=lambda h: (HOW_ORDER.index(h.how), -len(h.pattern), h.job))


def checks_part(path: str, domain: str, root: Path = ROOT) -> list[str]:
    try:
        decls = manifest.declarations()
    except manifest.ManifestError as err:
        return [f"Checks: factory/pipeline/checks.toml not read ({err})"]
    guards = guard_names(root)
    hits = check_hits(decls, path, guards if isinstance(guards, set) else set())
    out = ["Checks (factory/pipeline/checks.toml steps that run or read it):"]
    for h in hits:
        where = "" if h.how in ("runs it", "names it") else f" ({h.pattern})"
        out.append(f"  {h.job}: {h.script} {h.how}{where}" + (", a guard (factory/ci/guards.sh)" if h.guard else ""))
    if not hits:
        out.append("  none")
    if isinstance(guards, str):
        out.append(f"  note: guards not read ({guards})")
    specific = [h for h in hits if h.how in SPECIFIC]
    globs = [h for h in hits if h.how == "a glob covers it"]
    lane = f" in lane {domain!r}" if domain else ""
    if specific:
        named = ", ".join(h.job + (" (a guard)" if h.guard else "") for h in specific[:3])
        out.append(f"A new check on it: beside {named}, the steps that name it or its folder")
    elif globs:
        out.append(
            f"A new check on it: only scanners read it ({', '.join(h.job for h in globs[:3])}); a rule of one of "
            f"theirs goes in it, any other in a new [[step]] of factory/pipeline/checks.toml{lane}"
        )
    else:
        out.append(
            f"A new check on it: a new [[step]] in factory/pipeline/checks.toml{lane} (its header lists the fields)"
        )
    out.append("  checks.toml and guards.sh are files other sessions own: the coordinate skill says how to change them")
    return out


def report(path: str, offline: bool, graph: pipeline_query.Graph) -> list[str]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        prs = None if offline else pool.submit(orient.open_prs)
        claims = claims_part(path)
        pr_result = None if prs is None else prs.result()
    pipe, domain = pipeline_part(graph, path)
    here = "" if (ROOT / path).exists() else " (not in this checkout)"
    return [
        f"whois {path}{here}",
        *claims,
        *prs_part(path, pr_result),
        *pipe,
        *rules_part(path),
        *checks_part(path, domain),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("path", help="a repo file or folder")
    ap.add_argument("--offline", action="store_true", help="skip gh (open PRs)")
    args = ap.parse_args(argv)
    try:
        graph = pipeline_query.Graph(pipeline_query.load_graph(pipeline_query.BUILD.GRAPH))
        path = graph.normalise(args.path)
    except pipeline_query.QueryError as err:
        print(f"whois: {err}", file=sys.stderr)
        return 2
    print("\n".join(report(path, args.offline, graph)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
