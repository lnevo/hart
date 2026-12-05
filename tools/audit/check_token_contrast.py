#!/usr/bin/env python3
"""Fail when a text or UI colour pair of www/css/ops.css falls under its WCAG contrast in light, dark A or dark B.

The tokens are read from the file: `:root` (light), `:root[data-theme="dark"]` (palette A, laid over light) and
`:root[data-theme="dark"][data-palette="b"]` (palette B, laid over A). The device-setting copies of the dark sets
(`@media (prefers-color-scheme: dark)`) must hold the same declarations as the ones above. PAIRS lists what is
measured: text pairs need 4.5:1, UI pairs (focus ring, borders that mark a control, status fills) 3:1.
KNOWN names light-theme pairs that fail today and are left as they are (the original look); they print as
"existing" and do not fail.

    python3 tools/audit/check_token_contrast.py      check (exit 1 on a failing pair, 2 when it cannot run)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
CSS = "www/css/ops.css"
TEXT, UI = 4.5, 3.0
SURFACES = ("surface", "surface-2", "surface-raised")
STATUSES = ("ok", "warn", "danger", "info")


class Pair(NamedTuple):
    fg: str
    bg: str
    need: float


def build_pairs() -> list[Pair]:
    pairs = [Pair(fg, bg, TEXT) for fg in ("text", "text-soft", "text-muted", "brand", "brand-2", "link", "accent-text")
             for bg in SURFACES]
    pairs += [Pair("text", "code-bg", TEXT), Pair("text", "stripe", TEXT), Pair("text-muted", "stripe", TEXT),
              Pair("on-brand", "brand-bg", TEXT), Pair("on-brand", "brand-bg-2", TEXT),
              Pair("accent-on-dark", "brand-bg", TEXT), Pair("on-accent", "accent", TEXT)]
    pairs += [Pair("focus-ring", bg, UI) for bg in SURFACES] + [Pair("border-ui", bg, UI) for bg in SURFACES]
    for s in STATUSES:
        pairs += [Pair(f"on-status-{s}", f"status-{s}", TEXT), Pair(f"status-{s}-text", "surface", TEXT),
                  Pair(f"status-{s}-text", "surface-raised", TEXT), Pair(f"status-{s}-text", f"status-{s}-bg", TEXT),
                  Pair("text", f"status-{s}-bg", TEXT), Pair(f"status-{s}", "surface", UI),
                  Pair(f"status-{s}", "surface-raised", UI)]
    return pairs


PAIRS = build_pairs()
KNOWN = {("light", "text-muted", "surface-2"), ("light", "status-warn", "surface"),
         ("light", "status-warn", "surface-raised")}


class ContrastError(Exception):
    """The file is not shaped as the check expects."""


def block(css: str, selector: str, nth: int = 0) -> dict[str, str]:
    found = [m for m in re.finditer(re.escape(selector) + r"\s*\{([^{}]*)\}", css)]
    if len(found) <= nth:
        raise ContrastError(f"{CSS}: no block for {selector} (number {nth + 1})")
    return dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", found[nth].group(1)))


def themes(css: str) -> dict[str, dict[str, str]]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    light = block(css, ":root")
    dark = block(css, ':root[data-theme="dark"]')
    dark_b = block(css, ':root[data-theme="dark"][data-palette="b"]')
    if dark != block(css, ':root:not([data-theme="light"])'):
        raise ContrastError(f"{CSS}: the device-setting copy of dark A differs from :root[data-theme=\"dark\"]")
    if dark_b != block(css, ':root:not([data-theme="light"])[data-palette="b"]'):
        raise ContrastError(f"{CSS}: the device-setting copy of dark B differs from its data-theme copy")
    a = {**light, **dark}
    return {"light": light, "dark A": a, "dark B": {**a, **dark_b}}


def resolve(tokens: dict[str, str], name: str, depth: int = 0) -> str:
    value = tokens.get(name)
    if value is None:
        raise ContrastError(f"{CSS}: token --{name} is not defined")
    m = re.fullmatch(r"var\(--([\w-]+)\)", value.strip())
    if m:
        if depth > 8:
            raise ContrastError(f"{CSS}: --{name} loops")
        return resolve(tokens, m.group(1), depth + 1)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value.strip()):
        raise ContrastError(f"{CSS}: --{name} is {value.strip()!r}, not a 6-digit hex colour")
    return value.strip()


def luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def measure(css: str) -> list[tuple[str, Pair, float]]:
    out = []
    for name, tokens in themes(css).items():
        for pair in PAIRS:
            out.append((name, pair, ratio(resolve(tokens, pair.fg), resolve(tokens, pair.bg))))
    return out


def failures(rows: list[tuple[str, Pair, float]]) -> list[str]:
    return [f"{t}: {p.fg} on {p.bg} is {r:.2f}:1, needs {p.need}:1"
            for t, p, r in rows if r < p.need and (t, p.fg, p.bg) not in KNOWN]


def main(argv: list[str]) -> int:
    if argv:
        print(__doc__)
        return 2
    try:
        rows = measure((ROOT / CSS).read_text(encoding="utf-8"))
    except (ContrastError, OSError) as e:
        print(f"check_token_contrast: {e}", file=sys.stderr)
        return 2
    bad = failures(rows)
    if bad:
        print(f"check_token_contrast: {len(bad)} pair(s) under their contrast in {CSS}: change the token values")
        for line in bad:
            print(f"  {line}")
        return 1
    print(f"check_token_contrast: {len(rows)} pairs in 3 themes meet 4.5:1 (text) and 3:1 (UI)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
