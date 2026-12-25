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

PLAN = REPO_ROOT / "docs" / "benchwork" / "lighting" / "HART_Lower_Level_LED_Lighting_Plan.md"
OUT = REPO_ROOT / "www" / "build" / "lighting-plan.html"
HEAD = Path(__file__).resolve().parent / "helix_page_head.html"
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


def jump_list(body: str) -> str:
    """The 'On this page' list: one link per h2 of the rendered plan."""
    items = "".join(
        f'\n          <li><a href="#{hid}">{re.sub(r"^\d+\.\s*", "", title)}</a></li>'
        for hid, title in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body)
    )
    return f"""<nav class="jump" id="page-jump" aria-label="On this page">
        <p class="jump-label">On this page</p>
        <ul>{items}
        </ul>
      </nav>"""


def revision(text: str) -> str:
    """The '(Rev. n, date)' part of the plan's title, or '' when it has none."""
    m = re.search(r"\((Rev\.[^)]*)\)", text.splitlines()[0] if text else "")
    return m.group(1) if m else ""


def page(head: str, text: str) -> str:
    rev = revision(text)
    note = f"{rev}. Planned, not yet built." if rev else "Planned, not yet built."
    body = plan_body(text)
    return (
        head.replace("{{DESC}}", DESC)
        .replace("{{TITLE}}", "Lower level lighting plan")
        .replace("{{PAGE}}", "build")
        .replace(
            "{{BODY}}",
            f"""
    <div class="page-head">
      <h1>Lower level lighting plan</h1>
      <p class="section-note">
        Dimmable, color-tunable task lighting over the lower level: 49 ft of LED tape on four fused runs,
        driven by two WLED controllers that also take commands over MQTT. {note}
        The diagrams are in the source PDF and are not reproduced here.
      </p>
      <p><a href="index.html#lower-level">Back to the lower level</a></p>
      {jump_list(body)}
    </div>
    <div class="guide-body helix-wrap prose">
{body}
    </div>""",
        )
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
