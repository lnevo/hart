from __future__ import annotations

import ast
import io
import re
import tokenize

NOQA = re.compile(r"#\s*noqa:\s*([A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)(\s.*)?$")


def comments(lines: list[str]) -> list[str] | None:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO("".join(lines)).readline))
    except (tokenize.TokenError, SyntaxError):
        return None
    return [t.string for t in tokens if t.type == tokenize.COMMENT]


def statement(node: ast.Import | ast.ImportFrom, indent: str, codes: list[str], rest: str) -> str:
    names = [f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names]
    head = f"from {'.' * node.level}{node.module or ''} import" if isinstance(node, ast.ImportFrom) else "import"
    if isinstance(node, ast.Import):
        return f"{indent}import {', '.join(names)}  # noqa: {','.join(codes)}{rest}\n"
    body = "".join(f"{indent}    {n},\n" for n in names)
    return f"{indent}{head} (  # noqa: {','.join(codes)}{rest}\n{body}{indent})\n"


def hold(text: str, line_length: int) -> str:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    lines = text.splitlines(keepends=True)
    edits = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)) or node.end_lineno is None:
            continue
        if any(alias.name == "*" for alias in node.names):
            continue
        first, last = node.lineno - 1, node.end_lineno - 1
        seg = lines[first : last + 1]
        if first == last and len(seg[0].rstrip("\r\n")) <= line_length:
            continue
        indent = seg[0][: node.col_offset]
        if indent.strip() or not seg[-1].endswith("\n"):
            continue
        found = comments(seg)
        if not found or not all(NOQA.match(c) for c in found):
            continue
        tail = seg[-1][(node.end_col_offset or 0) :].strip()
        if tail and not NOQA.match(tail):
            continue
        codes: list[str] = []
        rests = []
        for comment in found:
            match = NOQA.match(comment)
            assert match is not None
            codes += [c.strip().upper() for c in match.group(1).split(",")]
            rests += [match.group(2).rstrip()] if (match.group(2) or "").strip() else []
        if len(set(rests)) > 1:
            continue
        edits.append((first, last, statement(node, indent, list(dict.fromkeys(codes)), rests[0] if rests else "")))
    for first, last, new in sorted(edits, reverse=True):
        lines[first : last + 1] = [new]
    out = "".join(lines)
    try:
        same = ast.dump(ast.parse(out)) == ast.dump(tree)
    except SyntaxError:
        same = False
    return out if same else text
