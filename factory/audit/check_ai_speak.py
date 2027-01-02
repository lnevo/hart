#!/usr/bin/env hart-python
"""Fail if site prose uses AI-speak: filler and stock phrases that add tone but no facts.

Covers the article pages (``DEFAULT_GLOBS``): the AI topics, library, behind-the-scenes,
guides, Achievement Program pages and the C&E study deck. Their text should state facts in
plain words. Flagged kinds: claims about what readers get wrong ("People mix the two up;
the exam won't."), coaching asides ("Think of the motion"), tidy morals ("the log is
only as good as my notes"), stock phrases ("the key is") and invented colour.

Only HTML text is read: <style>, <script> and comments are skipped. Pages that load their
prose from another file at runtime (www/library/opspro-showcase-guide.md, copied from the
plugin's GUIDE.md) are not covered.

Each pattern names what is wrong with it. Rewrite the sentence (usually by deleting the
clause); there is no suppression marker. Pass paths to check other files.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402

ROOT = paths.REPO_ROOT
DEFAULT_GLOBS = (
    "www/library/*.html",
    "www/astro/src/pages/behind/*.astro",
    "www/astro/src/pages/library/*.astro",
    "www/ap/*.html",
    "www/exam/index.html",
    "www/exam/run.html",
    "www/astro/src/pages/ai/*.astro",
    "www/astro/src/pages/library/*.astro",
)

# (pattern, why it is flagged). Case-insensitive, matched on the text with tags removed,
# entities decoded, curly apostrophes made straight and line breaks joined.
PATTERNS: tuple[tuple[str, str], ...] = (
    (
        r"\b(people|students|crews|readers|many|most)\b[^.;]{0,20}\b(mix(es|ed)? (up|them|the)|confuse|muddle)",
        "claim about readers' mistakes",
    ),
    (r"\b(often|commonly|easily|frequently) (confused|mixed up|misread|forgotten)", "claim about readers' mistakes"),
    (
        r"\bthe (exam|quiz)\b[^.;]{0,25}\b(won't|will not|doesn't|does not|loves|likes|expects|wants)\b",
        "speaking for the exam",
    ),
    (r"\b(questions?|answers?) (often |usually |mostly )?turns? on\b", "speaking for the exam"),
    (r"\bthink of (it|the|this|them)\b", "coaching aside"),
    (r"(?<![\w-])picture (this|a|an|eastbound|westbound|northbound|southbound)\b", "coaching aside"),
    (r"\bso learn (these|this|them|which)\b", "coaching aside"),
    (r"\bthe (key|trick|catch|secret) (is|here)\b", "stock phrase"),
    (r"\bhere'?s (the|what|why|how)\b", "stock phrase"),
    (r"\bit'?s (not just|all about)\b", "stock phrase"),
    (r"\b(in short|simply put|put simply|at its core|bottom line|in a nutshell|long story short)\b", "stock phrase"),
    (r"\b(crucial(ly)?|essentially|delve|seamless(ly)?|robust|leverage|tapestry|nuanced?)\b", "stock word"),
    (r"\b(worth noting|it should be noted|keep in mind|remember that)\b", "stock phrase"),
    (r"\b(waiting|wait|run|going) forever\b", "invented colour"),
    (r"\bis only as good as\b", "tidy moral"),
    (r"\b(a )?(spare|free) (evening|weekend|afternoon|hour)\b", "speaking for the reader"),
    (r"\ba good place to start\b", "coaching aside"),
    (r"\bworks the other way\b|\bthe reverse (also )?holds\b", "stock phrase"),
    (r"\bexplains the ideas\b|\b(cards|tests) (and tests |and cards )?check (them|it)\b", "closing summary line"),
)
COMPILED = tuple((re.compile(p, re.I), why) for p, why in PATTERNS)
STYLE = re.compile(r"<style\b.*?</style>|<script\b.*?</script>|<!--.*?-->", re.I | re.S)
TAG = re.compile(r"<[^>]*>")
APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})


def plain(text: str) -> tuple[str, list[int]]:
    """Text to match (whitespace runs, including newlines, become one space) and the
    source line of each of its characters. CSS and tags are dropped; entities decoded."""
    text = STYLE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    text = TAG.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    out: list[str] = []
    lines: list[int] = []
    line = 1
    for chunk in re.split(r"(\s+)", text):
        if not chunk:
            continue
        if chunk.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                lines.append(line)
            line += chunk.count("\n")
            continue
        for ch in html.unescape(chunk).translate(APOSTROPHES):
            out.append(ch)
            lines.append(line)
    return "".join(out), lines


def find(text: str) -> list[tuple[int, str, str]]:
    """(line number, matched text, reason) for each hit, in source order."""
    flat, lines = plain(text)
    hits = []
    for rx, why in COMPILED:
        for m in rx.finditer(flat):
            hits.append((lines[m.start()], m.group(0).strip(" .>"), why))
    return sorted(hits)


class Block(NamedTuple):
    line: int
    kind: str
    text: str


class Shape(NamedTuple):
    line: int
    name: str
    text: str


BLOCK = re.compile(
    r"<(h2|h3|p|li|td)\b[^>]*>(.*?)(?=</\1>|<(?:ul|ol|p|table|div|h[1-6]|li)\b|</(?:ul|ol|body|table|tr)>|\Z)",
    re.I | re.S,
)
CODE = re.compile(r"<(code|kbd|pre|samp)\b.*?</\1>", re.I | re.S)
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')”]*\s+(?=[A-Z0-9\"'(“])")
ABBREVIATION = re.compile(r"(?:\b[A-Z]|\bNo|\bSt|\bMr|\bDr|\bCo|\bInc|\bU\.S)\.$")
WORD = re.compile(r"[\w'-]+")
HEADING_MAX_WORDS = 8
HEADING_NAME_WORDS = 4
VERBS = frozenset(
    "is are was were has have had does did can will must may could would should "
    "gets holds decides decide carries works makes goes keeps needs means says shows fails comes becomes "
    "become takes merges writes sends checks loads".split()
)
TIDY_END = re.compile(r"\b(never|always|only)\b(?:\W+[\w'-]+){0,2}\W*$", re.I)
TIDY_SHAPE = re.compile(r"^(but|so)\b|\bas good as\b|\bthat is why\b", re.I)
NOT_FINITE_AFTER = frozenset("that which who to you we i can will may must the a an this every each".split())
PARENS = re.compile(r"\([^)]*\)")
SUBLABEL = re.compile(r"<span\b.*?</span>", re.I | re.S)
LABEL_OPENERS = frozenset("how what why when where which who".split())
NUMBERING = re.compile(r"^\d+\.?\s+")
ABSOLUTES = re.compile(r"\b(every|only|never|nobody|nothing|always|all|no one)\b", re.I)
ABSOLUTES_MIN = 3
SHORT_CLAUSE = 8
CONTRAST_TAIL = re.compile(r",\s+not\s+(?:[\w'-]+\s+){0,3}[\w'-]+[.!?]?$", re.I)
STRUCTURE = {
    "claim heading": "a heading names the topic; this one makes a claim. Use a short label",
    "stacked absolutes": "three different words of every/only/never/always/all/nothing/nobody in one block read as a slogan",
    "contrast tail": "', not X' at the end of a sentence argues with a reader who never said X",
    "colon reveal": "a short clause after a colon reads as a punchline; say it as a plain sentence",
    "semicolon pair": "two short clauses joined by ';' read as a slogan; write one plain sentence",
    "tidy closing line": "a short closing line with never/always/only/but reads as a moral; end on the last fact",
}


def _clean(raw: str) -> str:
    text = TAG.sub(" ", CODE.sub(" CODE ", raw))
    text = re.sub(r"\s+", " ", html.unescape(text).translate(APOSTROPHES)).strip()
    return re.sub(r"\s+([.!?,;:])", r"\1", text)


def _sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in SENTENCE_END.finditer(text):
        if not ABBREVIATION.search(text[start : m.start()].rstrip("\"')”")):
            out.append(text[start : m.start()])
            start = m.end()
    return [s for s in (*out, text[start:]) if s]


def blocks(text: str, markdown: bool = False) -> list[Block]:
    text = STYLE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    if markdown:
        return _markdown_blocks(text)
    found = []
    for m in BLOCK.finditer(text):
        kind, raw = m.group(1).lower(), m.group(2)
        body = _clean(SUBLABEL.sub(" ", raw) if kind in ("h2", "h3") else raw)
        if body:
            found.append(Block(text.count("\n", 0, m.start(2)) + 1, kind, body))
    return found


def _markdown_blocks(text: str) -> list[Block]:
    out: list[Block] = []
    para: list[str] = []
    start = 0
    fenced = False

    def flush() -> None:
        if para:
            out.append(Block(start, "p", _clean(" ".join(para))))
            para.clear()

    for n, line in enumerate(text.splitlines(), 1):
        bare = line.strip()
        if bare.startswith("```"):
            flush()
            fenced = not fenced
            continue
        if fenced or not bare or bare.startswith("|"):
            flush()
            continue
        bare = re.sub(r"`[^`]*`", "CODE", bare)
        head = re.match(r"(#{2,3})\s+(.*)", bare)
        item = re.match(r"(?:[-*]|\d+\.)\s+(.*)", bare)
        if head:
            flush()
            out.append(Block(n, f"h{len(head.group(1))}", _clean(head.group(2))))
        elif item:
            flush()
            out.append(Block(n, "li", _clean(item.group(1))))
        else:
            start = start if para else n
            para.append(bare)
    flush()
    return out


def _has_verb(words: list[str], past: bool) -> bool:
    return any(
        w in VERBS or (past and len(w) > 4 and w.endswith("ed"))
        for prev, w in zip(words, words[1:])
        if w.islower() and prev.lower() not in NOT_FINITE_AFTER
    )


def _heading_claim(text: str) -> bool:
    words = WORD.findall(NUMBERING.sub("", PARENS.sub("", text)))
    if ";" in text:
        return True
    if not words or words[0].lower() in LABEL_OPENERS:
        return False
    named = ":" in text and len(WORD.findall(text.split(":", 1)[0])) <= HEADING_NAME_WORDS
    return (len(words) > HEADING_MAX_WORDS and not named) or _has_verb(words, past=False)


def _sentence_shape(sentence: str, kind: str) -> str | None:
    if CONTRAST_TAIL.search(sentence):
        return "contrast tail"
    if sentence.count(";") == 1 and sentence.endswith((".", "!", "?")) and not re.search(r"\d|CODE|:", sentence):
        left, right = (len(WORD.findall(part)) for part in sentence.split(";"))
        if 3 <= left <= SHORT_CLAUSE and 3 <= right <= SHORT_CLAUSE:
            return "semicolon pair"
    if kind != "td" and ": " in sentence:
        before, after = sentence.split(": ", 1)
        words = WORD.findall(after)
        if (
            len(WORD.findall(before)) >= 4
            and 3 <= len(words) <= SHORT_CLAUSE
            and words[0].lower() not in LABEL_OPENERS
            and not re.search(r"[,:;\"“]", after)
            and _has_verb(["", *words], past=True)
        ):
            return "colon reveal"
    return None


def structure(text: str, markdown: bool = False) -> list[Shape]:
    hits = []
    for block in blocks(text, markdown):
        if block.kind in ("h2", "h3"):
            if _heading_claim(block.text):
                hits.append(Shape(block.line, "claim heading", block.text))
            continue
        absolutes = sorted({w.lower() for w in ABSOLUTES.findall(block.text)})
        if len(absolutes) >= ABSOLUTES_MIN:
            hits.append(Shape(block.line, "stacked absolutes", ", ".join(absolutes)))
        sentences = _sentences(block.text)
        for sentence in sentences:
            shape = _sentence_shape(sentence, block.kind)
            if shape:
                hits.append(Shape(block.line, shape, sentence))
        last = sentences[-1] if sentences else ""
        if (
            block.kind != "td"
            and len(sentences) >= 2
            and len(WORD.findall(last)) <= SHORT_CLAUSE
            and (TIDY_END.search(last) or TIDY_SHAPE.search(last))
        ):
            hits.append(Shape(block.line, "tidy closing line", last))
    return sorted(hits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", help=f"files to check (default: {', '.join(DEFAULT_GLOBS)})")
    args = ap.parse_args(argv)
    if args.paths:
        paths = [Path(p) for p in args.paths]
    else:
        empty = [g for g in DEFAULT_GLOBS if not any(ROOT.glob(g))]
        if empty:
            print("default pattern matches no file: " + ", ".join(empty))
            return 2
        paths = sorted(p for g in DEFAULT_GLOBS for p in ROOT.glob(g))
    bad = 0
    missing = [p for p in paths if not p.is_file()]
    if missing:
        print("no such file: " + ", ".join(map(str, missing)))
        return 2
    warnings: list[str] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        rel = path.resolve().relative_to(ROOT) if path.resolve().is_relative_to(ROOT) else path
        for n, hit, why in find(text):
            print(f"{rel}:{n}: {why}: “{hit}”")
            bad += 1
        for shape in structure(text, markdown=path.suffix.lower() in (".md", ".markdown")):
            warnings.append(f"{rel}:{shape.line}: warning: {shape.name}: “{shape.text}” ({STRUCTURE[shape.name]})")
    if warnings:
        print("\n".join(warnings))
        print(f"{len(warnings)} structural warning(s); they do not fail the check. Rewrite the ones that read as AI.")
    if bad:
        print(f"{bad} AI-speak phrase(s). State the rule or fact plainly; drop the aside.")
        return 1
    print(f"ai-speak: {len(paths)} file(s) clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
