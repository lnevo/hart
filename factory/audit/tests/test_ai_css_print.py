"""www/css/ai.css dark-theme burst ink is screen only (ops.css keeps print light)."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

CSS = re.sub(r"/\*.*?\*/", "", (hartlib.root.REPO_ROOT / "www/css/ai.css").read_text(encoding="utf-8"), flags=re.S)


def _depth_at(text: str, pos: int) -> list[str]:
    """The rule preludes open at pos, outermost first."""
    stack: list[str] = []
    start = 0
    for i, ch in enumerate(text[:pos]):
        if ch == "{":
            stack.append(text[start:i].strip())
            start = i + 1
        elif ch == "}":
            if stack:
                stack.pop()
            start = i + 1
        elif ch == ";":
            start = i + 1
    return stack


class DarkInkIsScreenOnly(unittest.TestCase):
    # why: print keeps the light brand-2 fill, so unguarded dark ink would print near-black on teal
    def test_dark_theme_ink_rules_sit_under_screen(self) -> None:
        hits = [m.start() for m in re.finditer(r':root\[data-theme="(?:dark|device)"\] \.cm-burst \+ \.cm-text', CSS)]
        self.assertTrue(hits, "no dark-theme burst rule found")
        for pos in hits:
            open_rules = _depth_at(CSS, pos)
            self.assertTrue(
                any(r.startswith("@media") and "screen" in r for r in open_rules),
                f"rule at offset {pos} is not under @media screen: {open_rules}",
            )


if __name__ == "__main__":
    unittest.main()
