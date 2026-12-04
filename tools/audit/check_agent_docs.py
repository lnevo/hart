#!/usr/bin/env python3
"""Fail if agent instructions point at a repo path that does not exist, a wiki table cell runs too long, a skill file
is too long or grew, or a doc repeats the `make land` steps.

Covers the files agents load first, so a move or retirement cannot leave them
stale. Checks relative Markdown links and backticked paths under a known root.
A second rule keeps wiki/ and AGENTS.md tables readable: a table cell over MAX_CELL_WORDS words fails, naming file,
line and count (wiki/archive/ holds history and is exempt). Long detail goes in a section
below the table, linked from the cell.
A third rule caps the root AGENTS.md, which every session loads whole: over MAX_ROOT_LINES lines or MAX_ROOT_WORDS
words fails. Detail goes in a skill, /done, or the AGENTS.md of the folder it applies to.
A fourth rule caps every Markdown file under .claude/skills/ and .claude/agents/ (each SKILL.md, its reference files
and each agent definition) at MAX_SKILL_WORDS words, counted as the AGENTS.md cap counts them (whitespace-separated,
frontmatter included). Detail goes in a reference file beside the skill or under docs/, linked from the file.
Near the cap (an owner ruling on the RULINGS page): AGENTS.md's words or lines at NEAR_SHARE of the cap or more, and
not over it, print a WARN line that does not fail. Every run ends with a `headroom:` line (check_after_edit.py shows it after an edit).
The fifth and sixth rules are owner rulings, written with their date on the page RULINGS names.
A fifth rule is a growth ratchet on the same files: a file over SKILL_RATCHET_WORDS words at the
base may not grow; a file at or under it may grow up to MAX_SKILL_WORDS. The base is the merge base with origin/main,
or HEAD~ when there is none (GitHub's pull request checkout: HEAD is the merge commit, HEAD~ the base branch), and the
ratchet is skipped with a note when neither resolves. A file absent at the base meets the cap alone. The merge base
uses the local origin/main as last fetched: a stale one puts the base further back, so a file that grew on main since
counts as grown on the branch (`make ready` fetches first).
A sixth rule keeps the `make land` steps in one place: LAND_HOME holds them. Any other agent doc or
wiki page may mention `make land` in one line with a link to LAND_HOME, and fails when it repeats the steps: a
fenced code block that runs `make land`, or LAND_WINDOW lines that name `make land` and two or more of the step
keywords (LAND_STEP_WORDS: land-wait, land-status, the queue ticket, the queue lock). The history pages the cell rule
exempts are exempt here too.

`references()` is the one parser for what an agent doc points at; the pipeline
map (tools/ops/agent_docs_map.py) draws its "points to" links from it too.
"""
from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
from typing import NamedTuple
from pathlib import Path, PurePosixPath

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.files import GitError, tracked_files  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
# The tracked files it reads, as git globs (** crosses folders, * does not): the agent docs (PATTERNS, less EXCLUDED)
# and the Markdown files the cell rule covers (CELL_GLOBS, less the exempt history). The step's quiet_inputs in
# tools/pipeline/checks.toml are these (tools/audit/tests/test_manifest_scans.py).
PATTERNS = ("**/AGENTS.md", ".cursor/**", ".claude/**", "**/.claude/skills/**", "wiki/home.md", "wiki/AGENTS_GIT.md")
EXCLUDED = ("external/",)
ROOTS = ("jmri", "cats", "docs", "www", "ops", "tools", "wiki", "archive", ".cursor", ".claude")
# A Markdown link target: <in angle brackets> (may hold spaces) or a bare target up to a space, ")" or "#".
LINK = re.compile(r"\]\(\s*(?:<(?P<angled>[^>#]*)[^>]*>|(?P<bare>[^)#\s]+))")
CODE = re.compile(r"`([^`\s]+)`")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
MAX_CELL_WORDS = 80
ROOT_DOC = "AGENTS.md"
MAX_ROOT_LINES = 70
MAX_ROOT_WORDS = 1000
NEAR_SHARE = (19, 20)             # within 5% of a cap: total * 20 >= cap * 19
HEADROOM = "headroom: "
SKILL_GLOBS = ("**/.claude/skills/**/*.md", ".claude/agents/**/*.md")   # a folder's own skills too
MAX_SKILL_WORDS = 1500
SKILL_RATCHET_WORDS = 1300        # over this at the base, a skill or agent file may not grow
BASE_REFS = (("merge-base", "HEAD", "origin/main"), ("rev-parse", "--verify", "-q", "HEAD~"))
LAND_HOME = ".claude/skills/coordinate/merging.md"
RULINGS = "docs/pipeline-map/checks-and-remote.md"   # the two owner rulings, dated, under "check.sh"
LAND_DOC_SUFFIXES = (".md", ".mdc")
LAND_NAME = re.compile(r"make land(?![-\w])|\bland\.py\b")     # `make land`, not `make land-status`
# the step keywords, one named group each: land-wait, land-status, the queue ticket, the queue lock
# (a bare "ticket" is not one: only a queue ticket, "a ticket in the merge queue" or a numbered or land ticket)
LAND_STEP_WORDS = re.compile(r"(?P<land_wait>\bland-wait\b)|(?P<land_status>\bland-status\b)"
                             r"|(?P<ticket>\b(?:queue|land|numbered)\s+tickets?\b"
                             r"|\btickets?\s+(?:in|of|from)\s+the\s+(?:merge\s+|land\s+)?queue\b)"
                             r"|(?P<queue_lock>hart-land\.lock|hart-land-queue|\bland_queue\b)", re.I)
LAND_WINDOW = 3                   # consecutive prose lines read together for the step keywords; a fence breaks them
# `make land` run in a code block: at the line's start, after a shell separator or after whitespace
LAND_FENCE_LINE = re.compile(r"(?:^|[\s;&|])make land(?![-\w])")
CELL_GLOBS = ("wiki/**/*.md", "AGENTS.md")
SCAN_GLOBS = (*PATTERNS, CELL_GLOBS[0])         # CELL_GLOBS' AGENTS.md is one of PATTERNS' **/AGENTS.md
CELL_EXEMPT_DIRS = ("wiki/archive/",)
FENCE = re.compile(r"^\s*(?P<run>`{3,}(?=[^`]*$)|~{3,})(?P<info>.*)$")   # a backtick fence has no backtick after it
BR = re.compile(r"<br\s*/?>", re.I)
DELIMITER_ROW = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


class AgentDocsError(Exception):
    pass


class Ref(NamedTuple):
    """One thing a doc points at. `target` is the repo-relative path it names, `..` and `./` resolved but symlinks
    not followed (a mirror stays under its own name); None for a link that leaves the repo."""
    kind: str      # "link" (a Markdown link, read from the linking file's folder) or "code" (a backticked token)
    raw: str
    target: str | None


def _git(*args: str) -> list[str]:
    """A NUL-separated git listing (ls-files --others, which tracked_files does not cover); AgentDocsError on failure."""
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as err:
        detail = getattr(err, "stderr", "") or str(err)
        raise AgentDocsError(f"git {' '.join(args)} failed in {ROOT}: {detail.strip()}") from err
    return [p for p in out.split("\0") if p]


def _tracked(*pathspecs: str) -> list[str]:
    """The tracked files matching `pathspecs` (hartlib.files.tracked_files); AgentDocsError when git cannot list them."""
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
    out: an absolute path or one that starts with "..". """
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
        elif ref.target and is_repo_path(ref.target) and not (ROOT / ref.target).exists() \
                and not is_ignored(ref.target):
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
        if ch == "\\" and row[i + 1:i + 2] == "|":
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


def cell_word_counts(rel: str, text: str) -> list[tuple[int, int, int]]:
    """(line, column, words) for every table cell in the Markdown `text` of `rel`, 1-based. Code fences and HTML
    comments are not read. A table is a header row, a delimiter row (`|---|---|`) and the rows after it up to a
    line with no pipe. An unclosed code fence or comment is an error, not a silent skip of the rest of the file."""
    lines = text.split("\n")
    clean: list[str] = []
    fence: tuple[str, int, int] | None = None   # (character, length, line it opened on)
    comment_from = 0                            # line a still-open comment began on, 0 when none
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
    found = []
    no = 0
    while no < len(clean) - 1:
        head, delim = clean[no], clean[no + 1]
        if "|" in head and "|" in delim and DELIMITER_ROW.match(delim) and len(split_cells(head)) == len(split_cells(delim)):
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
    return [p for p in _tracked(*globs(CELL_GLOBS))
            if not is_cell_exempt(p) and (ROOT / p).exists()]


def is_cell_exempt(rel: str) -> bool:
    norm = posixpath.normpath(rel)      # repo paths use /; os.path would turn them into \ on Windows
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
    except AgentDocsError as err:     # one malformed page is a problem to list, the other files are still read
        return [str(err)]
    return [f"{rel}:{line}: table cell {col} has {words} words (limit {MAX_CELL_WORDS}); move the detail to a "
            f"section below the table and link it" for line, col, words in counted if words > MAX_CELL_WORDS]


def root_size(text: str | None = None) -> list[str]:
    """The root AGENTS.md over its line or word cap, as FAIL lines; [] when it fits."""
    if text is None:
        text = (ROOT / ROOT_DOC).read_text(encoding="utf-8")
    lines, words = len(text.splitlines()), len(text.split())
    out = []
    if lines > MAX_ROOT_LINES:
        out.append(f"{ROOT_DOC}: {lines} lines, over {MAX_ROOT_LINES}; move detail to a skill, /done or a folder AGENTS.md")
    if words > MAX_ROOT_WORDS:
        out.append(f"{ROOT_DOC}: {words} words, over {MAX_ROOT_WORDS}; move detail to a skill, /done or a folder AGENTS.md")
    return out


def root_caps(text: str | None = None) -> list[tuple[str, int, int]]:
    """(name, total, cap) for the root AGENTS.md's words and lines."""
    text = (ROOT / ROOT_DOC).read_text(encoding="utf-8") if text is None else text
    return [(f"{ROOT_DOC} words", len(text.split()), MAX_ROOT_WORDS),
            (f"{ROOT_DOC} lines", len(text.splitlines()), MAX_ROOT_LINES)]


def near(total: int, cap: int) -> bool:
    """True when `total` is within 5% of `cap` and not over it."""
    return total * NEAR_SHARE[1] >= cap * NEAR_SHARE[0] and total <= cap


def near_caps(text: str | None = None) -> list[str]:
    """The root caps within 5%, each as "AGENTS.md words 994/1000" (make orient's caps line)."""
    return [f"{name} {total}/{cap}" for name, total, cap in root_caps(text) if near(total, cap)]


def skill_files() -> list[str]:
    """The tracked Markdown files the skill word cap covers (skills with their reference files, agent definitions),
    those still in the working tree."""
    return [p for p in _tracked(*globs(SKILL_GLOBS)) if (ROOT / p).exists()]


def skill_size(rel: str, text: str | None = None) -> list[str]:
    """The skill or agent file at repo path `rel` over MAX_SKILL_WORDS words, as one FAIL line; [] when it fits. Words are counted
    as root_size counts them, frontmatter included. `text` stands in for its content in tests."""
    if text is None:
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise AgentDocsError(f"{rel}: cannot read: {err}") from err
    words = len(text.split())
    if words <= MAX_SKILL_WORDS:
        return []
    return [f"{rel}: {words} words, over {MAX_SKILL_WORDS}; move detail into a reference file beside the skill "
            f"or under docs/ and link it"]


def _git_out(*args: str) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    except OSError as err:
        raise AgentDocsError(f"git {' '.join(args)} failed in {ROOT}: {err}") from err


def ratchet_base() -> str | None:
    """The commit the growth ratchet compares with: the merge base with origin/main, else HEAD~; None when neither
    resolves (no origin/main and a single commit, or a shallow clone)."""
    for args in BASE_REFS:
        done = _git_out(*args)
        out = done.stdout.decode("utf-8", "replace").split()
        if done.returncode == 0 and out:
            return out[0]
    return None


def base_skill_words(base: str, rels: list[str]) -> dict[str, int]:
    """The word count of each of `rels` at commit `base`, counted as skill_size counts; a file absent there is left
    out. AgentDocsError when git cannot list or read the base."""
    if not rels:
        return {}
    listed = _git_out("ls-tree", "-r", "-z", "--name-only", base, "--", *rels)
    if listed.returncode != 0:
        raise AgentDocsError(f"git ls-tree {base} failed in {ROOT}: {listed.stderr.decode('utf-8', 'replace').strip()}")
    present = set(listed.stdout.decode("utf-8").split("\0"))
    counts = {}
    for rel in rels:
        if rel not in present:
            continue
        shown = _git_out("show", f"{base}:{rel}")
        if shown.returncode != 0:
            raise AgentDocsError(f"git show {base}:{rel} failed: {shown.stderr.decode('utf-8', 'replace').strip()}")
        counts[rel] = len(shown.stdout.decode("utf-8", "replace").split())
    return counts


def skill_growth(rel: str, now: int, before: int | None, base: str = "the base") -> list[str]:
    """`rel` as one FAIL line when it was over SKILL_RATCHET_WORDS words at the base (`before`) and has more now;
    [] otherwise, and for a file absent at the base (`before` None), which meets MAX_SKILL_WORDS alone."""
    if before is None or before <= SKILL_RATCHET_WORDS or now <= before:
        return []
    return [f"{rel}: {now} words, up from {before} at {base[:12]}; a skill or agent file over {SKILL_RATCHET_WORDS} "
            f"words may not grow (owner ruling, {RULINGS}): move detail into a reference file beside the skill, "
            f"or trim it"]


def skill_ratchet(rels: list[str]) -> tuple[list[str], str | None]:
    """(FAIL lines, note) for the growth ratchet over `rels`; the note says why it was skipped, else None."""
    base = ratchet_base()
    if base is None:
        return [], "growth ratchet skipped: no merge base with origin/main and no HEAD~"
    before = base_skill_words(base, rels)
    out = []
    for rel in rels:
        try:
            now = len((ROOT / rel).read_text(encoding="utf-8").split())
        except (OSError, UnicodeDecodeError) as err:
            raise AgentDocsError(f"{rel}: cannot read: {err}") from err
        out += skill_growth(rel, now, before.get(rel), base)
    return out, None


def land_doc_files() -> list[str]:
    """The files the single-copy rule reads: the Markdown agent docs and the wiki pages the cell rule covers, less
    LAND_HOME and the exempt history, those still in the working tree."""
    docs = {p for p in agent_files() if p.endswith(LAND_DOC_SUFFIXES)} | set(cell_files())
    return sorted(p for p in docs if p != LAND_HOME and not is_cell_exempt(p) and (ROOT / p).exists())


def _step_label(m: re.Match[str]) -> str:
    """The step keyword a LAND_STEP_WORDS match found, as the FAIL line names it ("land-wait", "queue lock")."""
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
    fix = (f"the make land steps live only in {LAND_HOME} (owner ruling, {RULINGS}): mention it in one line and "
           f"link there")
    found = []
    fence: tuple[str, int] | None = None
    prose: list[tuple[int, int, str]] = []          # (line, prose run it belongs to, text); a fence ends a run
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
        window = [(no, line) for no, r, line in prose[i:i + LAND_WINDOW] if r == prose[i][1]]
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
        problems += [p for rel in cell_files() for p in long_cells(rel)]
        problems += root_size()
        skills = skill_files()
        problems += [p for rel in skills for p in skill_size(rel)]
        grown, note = skill_ratchet(skills)
        problems += grown
        problems += [p for rel in land_doc_files() for p in land_copies(rel)]
    except AgentDocsError as err:
        print(f"FAIL {err}")
        return 1
    if note:
        print(f"note: {note}")
    for item in near_caps():
        print(f"WARN {item}: within 5% of its cap; trim before adding")
    for line in problems:
        print(f"FAIL {line}")
    if not problems:
        print("OK: agent instructions point at real paths; no wiki table cell over "
              f"{MAX_CELL_WORDS} words; {ROOT_DOC} within {MAX_ROOT_LINES} lines and {MAX_ROOT_WORDS} words; "
              f"each skill and agent file within {MAX_SKILL_WORDS} words, none over {SKILL_RATCHET_WORDS} grew; "
              f"the make land steps only in {LAND_HOME}")
    (_, words, max_words), (_, lines, max_lines) = root_caps()
    print(f"{HEADROOM}{ROOT_DOC} {words}/{max_words} words, {lines}/{max_lines} lines")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
