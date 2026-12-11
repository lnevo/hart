#!/usr/bin/env hart-python
"""build_docs_index.py

Write docs/INDEX.md: every document under docs/ grouped by folder, each Markdown file with a one-line summary.
docs/INDEX.md is not committed (.gitignore); `make docs-index` writes it.

    python3 factory/repo/build_docs_index.py            write it
    python3 factory/repo/build_docs_index.py --check    build it in memory, write nothing; no summary is a warning
    python3 factory/repo/build_docs_index.py --check --strict    the missing summaries fail too

Summary of a Markdown file: a `summary: ...` line in its first 10 lines, else the first plain prose line after the
first `# ` heading (a paragraph of plain prose: the lines up to the next blank line, joined). A block starting with
| ` < # ![ or a list, quote or numbered marker and a space is skipped to its next blank line, as are code fences and
HTML comments. Links keep only their text. The summary is cut at the first sentence end (. ? ! and a capital).
Images, css, js and fonts are counted per folder, not listed. No dates: a shallow clone (CI) has no history.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
TOOLING = (".py", ".sh", ".scad", ".stl", ".3mf", ".gitignore")
ASSETS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".ico", ".css", ".js", ".woff", ".woff2", ".ttf", ".otf")
DOCS_DIR = "docs"  # the folder it lists and reads: the docs-index step's input in factory/pipeline/checks.toml
SKIP = ("docs/INDEX.md",)
MAX_SUMMARY = 160
SKIP_PREFIXES = ("|", "`", "<", "#", "![")
OVERRIDE_LINES = 10
USAGE = "build_docs_index.py [--check [--strict]]"


def doc_files() -> list[str]:
    """Files under docs/ that are documents or assets (not tooling, not the index itself).

    Tracked files plus new ones git does not ignore, less tracked files already deleted, so the index
    built before a commit matches the one CI builds after it, a new doc not yet staged included.
    """
    out = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", DOCS_DIR], cwd=ROOT, text=True
    )
    paths = sorted({p for p in out.split("\0") if p and (ROOT / p).is_file()})
    return [p for p in paths if not p.startswith(SKIP) and not p.endswith(TOOLING)]


def is_asset(path: str) -> bool:
    return path.lower().endswith(ASSETS)


def doc_link(path: str) -> str:
    """Link from docs/INDEX.md to a docs/ file, with every space and non-ASCII character encoded."""
    return quote(path.removeprefix("docs/"))


def area_of(path: str) -> str:
    """The folder a document is grouped under: its first folder below docs/, or 'general' for a file in docs/."""
    return path.split("/")[1] if path.count("/") > 1 else "general"


def _rel(path: str, area: str) -> str:
    """The path shown for a document: below its area folder, or the file name in 'general'."""
    return path.removeprefix(f"docs/{area}/") if area != "general" else Path(path).name


def _cap(text: str) -> str:
    text = text.strip()
    if len(text) <= MAX_SUMMARY:
        return text
    return text[: MAX_SUMMARY - 3].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def _skipped(line: str) -> bool:
    """A line that starts a block that is not prose: table, list, quote, code, HTML, heading, image, rule, numbered."""
    return (
        line.startswith(SKIP_PREFIXES)
        or line in ("-", "*", ">")
        or line.startswith(("- ", "* ", "> "))
        or bool(re.match(r"\d+\.(\s|$)", line))
        or bool(re.match(r"([-*_])\1{2,}$", line))
    )


def _first_sentence(paragraph: str) -> str:
    """The paragraph up to its first sentence end: . ? or ! then a space and a capital, not after e.g. i.e. vs."""
    for m in re.finditer(r"([.?!])\s+(?=[A-Z])", paragraph):
        if not re.search(r"\b(e\.g|i\.e|vs|etc)\.$", paragraph[: m.end(1)]):
            return paragraph[: m.end(1)].removesuffix(".")
    return paragraph.removesuffix(".")


def _plain_text(text: str) -> str:
    """Markdown links reduced to their text: a link written for its own folder would be dead in docs/INDEX.md."""
    return re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)


class _Skips:
    def __init__(self) -> None:
        self.fence = self.comment = False

    def inside(self, line: str) -> bool:
        if self.fence:
            self.fence = not line.startswith("```")
            return True
        if self.comment:
            self.comment = "-->" not in line
            return True
        return False

    def opens(self, line: str) -> bool:
        if line.startswith("```"):
            self.fence = True
            return True
        if line.startswith("<!--"):
            self.comment = "-->" not in line
            return True
        return False


def _first_paragraph(lines: list[str]) -> list[str]:
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("# ")), len(lines))
    skips = _Skips()
    in_block = False
    paragraph: list[str] = []
    for line in lines[start:]:
        if skips.inside(line):
            continue
        if not line:
            if paragraph:
                break
            in_block = False
        elif in_block or skips.opens(line):
            continue
        elif _skipped(line):
            if paragraph:
                break
            in_block = True
        else:
            paragraph.append(line)
    return paragraph


def summarize(text: str) -> str:
    """One-line summary of a Markdown text, or '' when it has none (see the module docstring for the rule)."""
    lines = [ln.strip() for ln in text.splitlines()]
    for line in lines[:OVERRIDE_LINES]:
        if line.startswith("summary:"):
            return _cap(_plain_text(line[len("summary:") :]))
    paragraph = _first_paragraph(lines)
    return _cap(_first_sentence(_plain_text(" ".join(paragraph)))) if paragraph else ""


def read_summary(path: str) -> str:
    return summarize((ROOT / path).read_text(encoding="utf-8"))


def missing_summaries(paths: list[str]) -> list[str]:
    return [p for p in paths if p.endswith(".md") and not read_summary(p)]


def render(paths: list[str]) -> str:
    """The text of docs/INDEX.md for these tracked files (read from ROOT for their summaries)."""
    groups: dict[str, list[str]] = defaultdict(list)
    for path in sorted(paths):
        groups[area_of(path)].append(path)
    lines = [
        "# Document index",
        "",
        "Generated by `factory/repo/build_docs_index.py`. One row per Markdown document with its summary; "
        "other documents are listed at the end of each folder; images, css and scripts are only counted.",
        "",
    ]
    for area in sorted(groups):
        members = groups[area]
        readme = f"docs/{area}/README.md"
        lines += [f"## {area}", ""]
        if readme in members and (intro := read_summary(readme)):
            lines += [intro, ""]
        for path in (p for p in members if p.endswith(".md")):
            rel = _rel(path, area)
            summary = read_summary(path)
            lines.append(f"- [{rel}]({doc_link(path)})" + (f": {summary}" if summary else ""))
        others = [p for p in members if not p.endswith(".md") and not is_asset(p)]
        if others:
            links = ", ".join(f"[{_rel(p, area)}]({doc_link(p)})" for p in others)
            lines.append(f"- Other files: {links}")
        if assets := sum(is_asset(p) for p in members):
            lines.append(f"- Plus {assets} image, css or script files")
        lines.append("")
    return "\n".join(lines)


def check(strict: bool = False) -> int:
    """0 when the index builds from the documents in docs/, tracked or new. Missing summaries are a warning, or a
    failure with strict."""
    paths = doc_files()
    render(paths)
    status = 0
    missing = missing_summaries(paths)
    if missing:
        word = "ERROR" if strict else "WARNING"
        print(
            f"build_docs_index.py: {word}: {len(missing)} Markdown documents have no summary "
            "(a plain prose line after the # heading, or a 'summary: ...' line in the first 10 lines):",
            file=sys.stderr,
        )
        for path in missing:
            print(f"  {path}", file=sys.stderr)
        if strict:
            status = 1
    if status == 0:
        print(f"docs/INDEX.md builds: {len(paths)} files ({len(missing)} Markdown documents without a summary)")
    return status


def main(argv: list[str]) -> int:
    if {"-h", "--help"} & set(argv):  # help wins over any other argument: it only prints
        print(__doc__ or USAGE)  # python -OO strips the docstring
        return 0
    if argv in (["--check"], ["--check", "--strict"]):
        return check(strict="--strict" in argv)
    if argv:  # a typo must not fall through to a rewrite
        bad = next((a for a in argv if a not in ("--check", "--strict")), None)
        if bad is None:
            print(
                f"build_docs_index.py: {' '.join(argv)!r} is not a valid combination; use --check, or --check --strict ({USAGE})",
                file=sys.stderr,
            )
        else:
            print(
                f"build_docs_index.py: unknown argument {bad!r}; options are --check and --check --strict (--help for more)",
                file=sys.stderr,
            )
        return 2
    paths = doc_files()
    (ROOT / "docs/INDEX.md").write_text(render(paths), encoding="utf-8")
    print(f"wrote docs/INDEX.md: {len(paths)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
