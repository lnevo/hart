"""Publish the lower level lighting plan into the ops portal (build/lighting-plan.html).

Renders docs/benchwork/lighting/HART_Lower_Level_LED_Lighting_Plan.md from its first numbered section on; the
page head replaces the file's title and its notes on the source PDF. Needs markdown:

    uv run --with markdown python3 www/scripts/build_lighting_page.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import markdown

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402
from build_helix_page import HEAD, article_page, document_sections  # noqa: E402

PLAN = REPO_ROOT / "docs" / "benchwork" / "lighting" / "HART_Lower_Level_LED_Lighting_Plan.md"
OUT = REPO_ROOT / "www" / "build" / "lighting-plan.html"
FIRST = "## 1. "
DESC = (
    "The lower level lighting plan: two WLED controllers, four fused runs of color-tunable LED tape, "
    "the parts list, wiring, scenes, MQTT topics and commissioning. Planned, not yet built."
)


class LightingPageError(Exception):
    """The plan file has no numbered first section to start the page from."""


def plan_body(text: str) -> str:
    """The plan as HTML, from its first numbered section on."""
    start = text.find(FIRST)
    if start < 0:
        raise LightingPageError(f"{PLAN.name}: no '{FIRST}' heading")
    return markdown.markdown(text[start:], extensions=["tables", "sane_lists", "toc"])


def revision(text: str) -> str:
    """The '(Rev. n, date)' part of the plan's title, or '' when it has none."""
    m = re.search(r"\((Rev\.[^)]*)\)", text.splitlines()[0] if text else "")
    return m.group(1) if m else ""


def page(head: str, text: str) -> str:
    rev = revision(text)
    note = f"{rev}. Planned, not yet built." if rev else "Planned, not yet built."
    body, jumps = document_sections(
        plan_body(text),
        {
            "power-budget": "Power budget",
            "operating-scenes": "Operating scenes",
            "example-commands": "Example commands",
            "as-built-commissioning-record": "Commissioning record",
        },
    )
    return article_page(
        head,
        "Lower level lighting plan",
        DESC,
        "build",
        f"""      <div class="headline">
        <nav aria-label="Breadcrumb"><a href="index.html">The Build</a></nav>
        <h1>Lower level lighting plan</h1>
        <p>Dimmable, color-tunable lighting for the lower level: 49 ft of LED tape on four fused runs. {note}</p>
        <p><a href="index.html#lower-level">Back to the lower level</a></p>
      </div>
      <figure class="cover"><div class="still"><img width="1800" height="800" src="../assets/banners/lighting.jpg" alt="Lights and a black valance over the benchwork." data-webp-widths="640,960,1280" data-sizes="(max-width: 640px) 100vw, 61vw" fetchpriority="high"></div></figure>""",
        jumps,
        body,
    )


def main() -> None:
    text = PLAN.read_text(encoding="utf-8")
    try:
        OUT.write_text(page(HEAD.read_text(encoding="utf-8"), text), encoding="utf-8")
    except LightingPageError as exc:
        raise SystemExit(str(exc)) from exc
    print("wrote", OUT.relative_to(REPO_ROOT))


if __name__ == "__main__":
    main()
