#!/usr/bin/env hart-python
"""Fail if agent instructions point at a repo path that does not exist, a wiki table cell runs too long, a doc
repeats the `make land` steps, or the branch writes a skill or agent description over MAX_DESCRIPTION_WORDS words.

Covers the files agents load first, so a move or retirement cannot leave them
stale. Checks relative Markdown links and backticked paths under a known root.
A second rule keeps wiki/ and AGENTS.md tables readable: a table cell over MAX_CELL_WORDS words fails, naming file,
line and count (wiki/archive/ holds history and is exempt). Long detail goes in a section
below the table, linked from the cell.
A third rule keeps the `make land` steps in one place: LAND_HOME holds them. Any other agent doc or
wiki page may mention `make land` in one line with a link to LAND_HOME, and fails when it repeats the steps: a
fenced code block that runs `make land`, or LAND_WINDOW lines that name `make land` and two or more of the step
keywords (LAND_STEP_WORDS: land-wait, auto-merge, match-head-commit). The history pages the cell rule
exempts are exempt here too.
A fourth rule fails a skill or agent whose frontmatter description differs from the base (ratchet_base.resolve) and is
over MAX_DESCRIPTION_WORDS words; an unchanged description passes whatever its length.

`references()` is the one parser for what an agent doc points at; the pipeline
map (factory/repo/agent_docs_map.py) draws its "points to" links from it too.
"""

from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
from typing import NamedTuple
from pathlib import Path, PurePosixPath

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import GitError, tracked_files  # noqa: E402

hartlib.root.use("factory/audit", "factory/agent")
import git_cmd  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def skill_words(path: Path) -> int:
    # why: the same count as report_cards_v2_measures.words, without importing the agent tools; a test keeps them equal
    return len(path.read_text(encoding="utf-8", errors="replace").split()) if path.is_file() else 0


# The tracked files it reads, as git globs (** crosses folders, * does not): the agent docs (PATTERNS, less EXCLUDED)
# and the Markdown files the cell rule covers (CELL_GLOBS, less the exempt history). The step's quiet_inputs in
# factory/pipeline/checks.toml are these (factory/audit/tests/test_manifest_scans.py).
PATTERNS = ("**/AGENTS.md", ".cursor/**", ".claude/**", "**/.claude/skills/**", "wiki/home.md", "wiki/AGENTS_GIT.md")
EXCLUDED = ("external/",)
ROOTS = ("jmri", "cats", "docs", "www", "ops", "tools", "factory", "wiki", "archive", ".cursor", ".claude")
# A Markdown link target: <in angle brackets> (may hold spaces) or a bare target up to a space, ")" or "#".
LINK = re.compile(r"\]\(\s*(?:<(?P<angled>[^>#]*)[^>]*>|(?P<bare>[^)#\s]+))")
CODE = re.compile(r"`([^`\s]+)`")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
MAX_CELL_WORDS = 80
DESCRIBED = ("**/.claude/skills/*/SKILL.md", ".claude/agents/*.md")
# why: a skill in a folder's own .claude/skills/ is offered only after that folder is touched (checks-and-remote.md)
ROOT_SKILLS = ".claude/skills/"
ROOT_SKILL = re.compile(r"\.claude/skills/[^/]+/SKILL\.md")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---", re.S)
DESCRIPTION = re.compile(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", re.M)
MAX_DESCRIPTION_WORDS = 60
MAX_SKILL_WORDS = 1000  # why: the ax card's skills_over_1000_words, counted with its words(); no PR-body way out
ROOT_AGENTS = "AGENTS.md"
BODY_ENV = "HART_PR_BODY"
GROWS = re.compile(r"^[ \t]*AGENTS\.md grows:[ \t]*\S", re.M)
ROSTER = "wiki/AGENTS_GIT.md"
ROSTER_HEADING = "## Claude subagents"
ROSTER_ROW = re.compile(r"^\|\s*`([\w-]+)`\s*\|", re.M)
LAND_HOME = ".claude/skills/coordinate/merging.md"
RULINGS = "R28 in wiki/rulings.toml"
LAND_DOC_SUFFIXES = (".md", ".mdc")
LAND_NAME = re.compile(r"make land(?![-\w])|\bland\.py\b")  # `make land`, not `make land-wait`
# the step keywords, one named group each: land-wait, auto-merge (or --auto), match-head-commit
LAND_STEP_WORDS = re.compile(
    r"(?P<land_wait>\bland-wait\b)|(?P<auto_merge>\bauto-merge\b|--auto\b)"
    r"|(?P<match_head>\bmatch-head-commit\b)",
    re.I,
)
LAND_WINDOW = 3  # consecutive prose lines read together for the step keywords; a fence breaks them
# `make land` run in a code block: at the line's start, after a shell separator or after whitespace
LAND_FENCE_LINE = re.compile(r"(?:^|[\s;&|])make land(?![-\w])")
CELL_GLOBS = ("wiki/**/*.md", "AGENTS.md")
SCAN_GLOBS = (*PATTERNS, CELL_GLOBS[0])  # CELL_GLOBS' AGENTS.md is one of PATTERNS' **/AGENTS.md
CELL_EXEMPT_DIRS = ("wiki/archive/",)
FENCE = re.compile(r"^\s*(?P<run>`{3,}(?=[^`]*$)|~{3,})(?P<info>.*)$")  # a backtick fence has no backtick after it
BR = re.compile(r"<br\s*/?>", re.I)
DELIMITER_ROW = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


class AgentDocsError(Exception):
    pass


class Ref(NamedTuple):
    """One thing a doc points at. `target` is the repo-relative path it names, `..` and `./` resolved but symlinks
    not followed (a mirror stays under its own name); None for a link that leaves the repo."""

    kind: str  # "link" (a Markdown link, read from the linking file's folder) or "code" (a backticked token)
    raw: str
    target: str | None


def untracked(*pathspecs: str) -> list[str]:
    # why: tracked_files lists no new file; these are the ones git does not ignore
    args = ("ls-files", "-z", "--others", "--exclude-standard", "--", *pathspecs)
    out = git_cmd.git(*args, cwd=ROOT, error=AgentDocsError, strip=False, timeout=None)
    return [p for p in out.split("\0") if p]


def _tracked(*pathspecs: str) -> list[str]:
    """The tracked files matching `pathspecs` (hartlib.core.files.tracked_files); AgentDocsError when git fails."""
    try:
        return tracked_files(ROOT, *pathspecs)
    except GitError as err:
        raise AgentDocsError(str(err)) from err


def agent_files() -> list[str]:
    return [p for p in _tracked(*globs(PATTERNS)) if not p.startswith(EXCLUDED)]


def globs(patterns: tuple[str, ...]) -> list[str]:
    """Repo globs as git pathspecs with the glob magic, so * stays inside one folder as in the step manifest."""
    return [f":(glob){g}" for g in patterns]


def is_ignored(token: str) -> bool:
    """Gitignored data is absent from a clean clone, so a missing path is fine."""
    return subprocess.run(["git", "check-ignore", "-q", token], cwd=ROOT).returncode == 0


def is_repo_path(token: str) -> bool:
    return "/" in token and token.split("/")[0] in ROOTS and not re.search(r"[<>*{}$|]", token)


def _normal(path: str) -> str | None:
    """The repo-relative form of a path written from the repo root ("." for the root itself), or None when it climbs
    out: an absolute path or one that starts with ".."."""
    norm = os.path.normpath(path)
    if PurePosixPath(norm).is_absolute() or norm.split("/")[0] == "..":
        return None
    return norm


def references(rel: str, text: str) -> list[Ref]:
    """What the doc at repo path `rel` (whose content is `text`) points at, in reading order. HTML comments are not
    read. Links to a web address, mailto: or an anchor in the same page are left out."""
    text = HTML_COMMENT.sub("", text)
    here = PurePosixPath(rel).parent
    found = []
    for m in LINK.finditer(text):
        target = (m["angled"] if m["angled"] is not None else m["bare"]).strip()
        if not target or "://" in target or target.startswith("mailto:"):
            continue
        found.append(Ref("link", target, None if target.startswith("/") else _normal(str(here / target))))
    for token in CODE.findall(text):
        token = token.rstrip("/")
        found.append(Ref("code", token, _normal(token.removeprefix("./")) if token.removeprefix("./") else None))
    return found


def problems_in(rel: str, text: str | None = None) -> list[str]:
    """What is wrong with the paths the doc at repo path `rel` names; `text` stands in for its content in tests."""
    text = (ROOT / rel).read_text(encoding="utf-8") if text is None else text
    found = []
    for ref in references(rel, text):
        if ref.kind == "link":
            if ref.target is None:
                found.append(f"{rel}: link {ref.raw} leaves the repo")
            elif not (ROOT / ref.target).exists():
                found.append(f"{rel}: broken link {ref.raw}")
        elif ref.target is None and is_repo_path(ref.raw.removeprefix("./")):
            found.append(f"{rel}: path {ref.raw} leaves the repo")
        elif (
            ref.target and is_repo_path(ref.target) and not (ROOT / ref.target).exists() and not is_ignored(ref.target)
        ):
            found.append(f"{rel}: missing path {ref.target}")
    return found


def _code_span_end(line: str, i: int) -> int:
    """Where the backtick run at line[i] ends as code: just past the closing run of the same length, or past the
    opening run alone when nothing closes it (then the backticks are plain text)."""
    n = 1
    while i + n < len(line) and line[i + n] == "`":
        n += 1
    j = i + n
    while j < len(line):
        if line[j] != "`":
            j += 1
            continue
        m = 1
        while j + m < len(line) and line[j + m] == "`":
            m += 1
        if m == n:
            return j + m
        j += m
    return i + n


def _without_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    """`line` with HTML comments cut out (code spans are not read for them), and whether one is still open."""
    out: list[str] = []
    i = 0
    while i < len(line):
        if in_comment:
            end = line.find("-->", i)
            if end < 0:
                return "".join(out), True
            i, in_comment = end + 3, False
        elif line[i] == "`":
            end = _code_span_end(line, i)
            out.append(line[i:end])
            i = end
        elif line.startswith("<!--", i):
            in_comment = True
            i += 4
        else:
            out.append(line[i])
            i += 1
    return "".join(out), in_comment


def split_cells(row: str) -> list[str]:
    """The cells of one table row. A `|` splits unless written `\\|` or inside an inline code span; the row's
    outer pipes make no empty cells."""
    cells, cur, i = [], [], 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and row[i + 1 : i + 2] == "|":
            cur.append("\\|")
            i += 2
        elif ch == "`":
            end = _code_span_end(row, i)
            cur.append(row[i:end])
            i = end
        elif ch == "|":
            cells.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(ch)
            i += 1
    cells.append("".join(cur))
    body = row.strip()
    if body.startswith("|") and cells:
        cells = cells[1:]
    if body.endswith("|") and not body.endswith("\\|") and cells:
        cells = cells[:-1]
    return cells


def _clean_lines(rel: str, text: str) -> list[str]:
    lines = text.split("\n")
    clean: list[str] = []
    fence: tuple[str, int, int] | None = None  # (character, length, line it opened on)
    comment_from = 0  # line a still-open comment began on, 0 when none
    for no, raw in enumerate(lines, 1):
        if fence:
            m = FENCE.match(raw)
            if m and m["run"][0] == fence[0] and len(m["run"]) >= fence[1] and not m["info"].strip():
                fence = None
            clean.append("")
            continue
        was_open = bool(comment_from)
        line, open_now = _without_comments(raw, bool(comment_from))
        comment_from = (comment_from or no) if open_now else 0
        m = None if was_open else FENCE.match(line)
        if m:
            fence = (m["run"][0], len(m["run"]), no)
            line = ""
        clean.append(line)
    if fence:
        raise AgentDocsError(f"{rel}:{fence[2]}: code fence never closed")
    if comment_from:
        raise AgentDocsError(f"{rel}:{comment_from}: HTML comment never closed")
    return clean


def cell_word_counts(rel: str, text: str) -> list[tuple[int, int, int]]:
    """(line, column, words) for every table cell in the Markdown `text` of `rel`, 1-based. Code fences and HTML
    comments are not read. A table is a header row, a delimiter row (`|---|---|`) and the rows after it up to a
    line with no pipe. An unclosed code fence or comment is an error, not a silent skip of the rest of the file."""
    clean = _clean_lines(rel, text)
    found = []
    no = 0
    while no < len(clean) - 1:
        head, delim = clean[no], clean[no + 1]
        if (
            "|" in head
            and "|" in delim
            and DELIMITER_ROW.match(delim)
            and len(split_cells(head)) == len(split_cells(delim))
        ):
            row = no
            while row < len(clean) and clean[row].strip() and "|" in clean[row]:
                if row != no + 1:
                    for col, cell in enumerate(split_cells(clean[row]), 1):
                        found.append((row + 1, col, len(BR.sub(" ", cell).split())))
                row += 1
            no = row
        else:
            no += 1
    return found


def cell_files() -> list[str]:
    """The tracked Markdown files the cell-length rule covers: all of wiki/ and AGENTS.md, minus the history."""
    # a file git still lists but the working tree no longer has (deleted, not yet staged) has nothing to read
    return [p for p in _tracked(*globs(CELL_GLOBS)) if not is_cell_exempt(p) and (ROOT / p).exists()]


def is_cell_exempt(rel: str) -> bool:
    norm = posixpath.normpath(rel)  # repo paths use /; os.path would turn them into \ on Windows
    return norm.startswith(CELL_EXEMPT_DIRS)


def long_cells(rel: str, text: str | None = None) -> list[str]:
    """One message per table cell of `rel` over MAX_CELL_WORDS words; `text` stands in for its content in tests.
    A file under an exempt path has none."""
    if is_cell_exempt(rel):
        return []
    if text is None:
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise AgentDocsError(f"{rel}: cannot read: {err}") from err
    try:
        counted = cell_word_counts(rel, text)
    except AgentDocsError as err:  # one malformed page is a problem to list, the other files are still read
        return [str(err)]
    return [
        f"{rel}:{line}: table cell {col} has {words} words (limit {MAX_CELL_WORDS}); move the detail to a "
        f"section below the table and link it"
        for line, col, words in counted
        if words > MAX_CELL_WORDS
    ]


def description(text: str | None) -> str | None:
    front = FRONTMATTER.match(text or "")
    found = DESCRIPTION.search(front.group(1)) if front else None
    return " ".join(found.group(1).split()) if found else None


def described_files() -> list[str]:
    return [p for p in _tracked(*globs(DESCRIBED)) if (ROOT / p).exists() and not p.startswith(EXCLUDED)]


def long_description(rel: str, now: str | None, before: str | None) -> list[str]:
    words = len((now or "").split())
    if now is None or now == before or words <= MAX_DESCRIPTION_WORDS:
        return []
    return [
        f"{rel}: description has {words} words, over {MAX_DESCRIPTION_WORDS} (R41 in wiki/rulings.toml); say "
        f"when to use it and move the rest into the body"
    ]


def long_descriptions(rels: list[str]) -> list[str]:
    try:
        base = ratchet_base.resolve(ROOT)
        out = []
        for rel in rels:
            now = description((ROOT / rel).read_text(encoding="utf-8"))
            out += long_description(rel, now, description(ratchet_base.texts(ROOT, base, [rel])[rel]))
    except ratchet_base.BaseError as err:
        raise AgentDocsError(f"descriptions not compared: {err}") from err
    except (OSError, UnicodeDecodeError) as err:
        raise AgentDocsError(f"cannot read a description: {err}") from err
    return out


def agents_grown(before: str | None, now: str | None, reasons: str) -> list[str]:
    was, words = len((before or "").split()), len((now or "").split())
    if words <= was or GROWS.search(reasons):
        return []
    return [
        f"{ROOT_AGENTS}: {was} words at the base, {words} now (the ax card's root_agents_words); move the new text "
        f"to the folder AGENTS.md, skill or check that holds it, or give the reason on a line starting "
        f"`AGENTS.md grows:` in the PR body (make ready's BODY_FILE)"
    ]


def agents_growth() -> list[str]:
    if os.environ.get("GITHUB_EVENT_NAME", "pull_request") != "pull_request":
        return []
    try:
        base = ratchet_base.resolve(ROOT)
        before = ratchet_base.texts(ROOT, base, [ROOT_AGENTS])[ROOT_AGENTS]
        path = ROOT / ROOT_AGENTS
        now = path.read_text(encoding="utf-8") if path.is_file() else None
    except ratchet_base.BaseError as err:
        raise AgentDocsError(f"{ROOT_AGENTS} not compared: {err}") from err
    except (OSError, UnicodeDecodeError) as err:
        raise AgentDocsError(f"cannot read {ROOT_AGENTS}: {err}") from err
    if len((now or "").split()) <= len((before or "").split()):
        return []
    if BODY_ENV not in os.environ and "GITHUB_ACTIONS" not in os.environ:
        print(f"{ROOT_AGENTS} grew; growth not checked here: no PR body ({BODY_ENV} unset; make ready and CI set it)")
        return []
    # why: the PR body only; CI's depth-2 checkout holds no PR commit but the tip, so a commit message is not read
    return agents_grown(before, now, os.environ.get(BODY_ENV, ""))


def nested_skills(rels: list[str]) -> list[str]:
    return [
        f"{rel}: a skill in a folder's own .claude/skills/ is offered only after the session reads or edits a file in "
        f"that folder, so work that starts elsewhere never sees it; move it to {ROOT_SKILLS}<name>/SKILL.md"
        for rel in rels
        if rel.endswith("/SKILL.md") and not ROOT_SKILL.fullmatch(rel)
    ]


def long_skills(rels: list[str], root: Path = ROOT) -> list[str]:
    out = []
    for rel in rels:
        if not ROOT_SKILL.fullmatch(rel):
            continue  # why: nested_skills fails a skill outside .claude/skills/
        if not (root / rel).is_file():
            raise AgentDocsError(f"cannot read {rel}: no such file")
        try:
            words = skill_words(root / rel)
        except OSError as err:
            raise AgentDocsError(f"cannot read {rel}: {err}") from err
        if words > MAX_SKILL_WORDS:
            out.append(
                f"{rel}: {words} words, over {MAX_SKILL_WORDS} (the ax card's skills_over_1000_words); move "
                f"detail into a reference file beside it and link it, as coordinate/one-off.md and "
                f"dashboard/portal.md do"
            )
    return out


def roster_gaps(agents: list[str], text: str | None = None) -> list[str]:
    if text is None:
        try:
            text = (ROOT / ROSTER).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise AgentDocsError(f"{ROSTER}: cannot read: {err}") from err
    section = text.split(ROSTER_HEADING, 1)[1].split("\n## ", 1)[0] if ROSTER_HEADING in text else ""
    rows = {m.group(1) for m in ROSTER_ROW.finditer(section)}
    out = [f"{ROSTER}: no row for agent {a} in the {ROSTER_HEADING[3:]} table" for a in sorted(set(agents) - rows)]
    out += [
        f"{ROSTER}: the {ROSTER_HEADING[3:]} table names {r}, which has no .claude/agents/{r}.md"
        for r in sorted(rows - set(agents))
    ]
    return out


def roster_agents() -> list[str]:
    return [PurePosixPath(p).stem for p in _tracked(".claude/agents/*.md") if (ROOT / p).exists()]


def land_doc_files() -> list[str]:
    """The files the single-copy rule reads: the Markdown agent docs and the wiki pages the cell rule covers, less
    LAND_HOME and the exempt history, those still in the working tree."""
    docs = {p for p in agent_files() if p.endswith(LAND_DOC_SUFFIXES)} | set(cell_files())
    return sorted(p for p in docs if p != LAND_HOME and not is_cell_exempt(p) and (ROOT / p).exists())


def _step_label(m: re.Match[str]) -> str:
    """The step keyword a LAND_STEP_WORDS match found, as the FAIL line names it ("land-wait", "match head")."""
    group = m.lastgroup or ""
    return group.replace("land_", "land-").replace("_", " ")


def land_copies(rel: str, text: str | None = None) -> list[str]:
    """One FAIL line for each place in `rel` that repeats the `make land` steps LAND_HOME holds; `text` stands in
    for its content in tests."""
    if text is None:
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise AgentDocsError(f"{rel}: cannot read: {err}") from err
    fix = f"the make land steps live only in {LAND_HOME} ({RULINGS}): mention it in one line and link there"
    found = []
    fence: tuple[str, int] | None = None
    prose: list[tuple[int, int, str]] = []  # (line, prose run it belongs to, text); a fence ends a run
    run = 0
    for no, line in enumerate(text.split("\n"), 1):
        m = FENCE.match(line)
        if fence:
            if m and m["run"][0] == fence[0] and len(m["run"]) >= fence[1] and not m["info"].strip():
                fence = None
            elif LAND_FENCE_LINE.search(line):
                found.append(f"{rel}:{no}: a code block runs make land; {fix}")
            continue
        if m:
            fence = (m["run"][0], len(m["run"]))
            run += 1
            continue
        prose.append((no, run, line))
    i = 0
    while i < len(prose):
        window = [(no, line) for no, r, line in prose[i : i + LAND_WINDOW] if r == prose[i][1]]
        joined = "\n".join(line for _, line in window)
        named = sorted({_step_label(m) for m in LAND_STEP_WORDS.finditer(joined)})
        if LAND_NAME.search(joined) and len(named) >= 2:
            at = next(no for no, line in window if LAND_NAME.search(line) or LAND_STEP_WORDS.search(line))
            found.append(f"{rel}:{at}: describes the make land steps ({', '.join(named)}); {fix}")
            i += LAND_WINDOW
        else:
            i += 1
    return found


def main() -> int:
    try:
        problems = [p for rel in agent_files() for p in problems_in(rel)]
        # why: owner Q5 and lead 12-21; the growth parts (cell length, AGENTS.md grows) are notices, the rest fails
        grown = [p for rel in cell_files() for p in long_cells(rel)]
        problems += [p for rel in land_doc_files() for p in land_copies(rel)]
        described = described_files()
        problems += nested_skills(described)
        problems += long_descriptions(described)
        problems += long_skills(described)
        problems += roster_gaps(roster_agents())
        grown += agents_growth()
    except AgentDocsError as err:
        print(f"FAIL {err}")
        return 2  # why: an error, kept apart from exit 1, a finding
    for line in grown:
        print(f"NOTICE: agent-docs: {line}")
    for line in problems:
        print(f"FAIL {line}")
    if not problems and not grown:
        print(
            "OK: agent instructions point at real paths; no wiki table cell over "
            f"{MAX_CELL_WORDS} words; the make land steps only in {LAND_HOME}; no changed skill or agent "
            f"description over {MAX_DESCRIPTION_WORDS} words; no skill over {MAX_SKILL_WORDS} words; every agent "
            f"has a row in {ROSTER}"
        )
    return 1 if problems else 0


def run_step() -> int:
    import check_skill_triggers  # why: it imports this module, so it loads only once this one runs

    return int(max(main(), check_skill_triggers.main([])))


if __name__ == "__main__":
    sys.exit(run_step())
