# why: the skill and agent lists on admin/system-map.html are filled into the published copy from .claude/, so a
# skill or agent added, renamed, retired or re-described shows on the next build; the committed page holds empty
# <!--sm:key--><!--/sm--> regions. The panel drawings are hand-drawn, so the agents they name must match .claude/agents
from __future__ import annotations

import argparse
import csv
import html
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

import portal_common  # noqa: E402

ROOT = REPO_ROOT
PAGE_REL = Path("admin/system-map.html")
# why: the agent files do not record the domain tags shown beside a builder, so they are kept here
DOMAINS = Path(__file__).with_name("system_map_domains.csv")
REGION = re.compile(r"<!--sm:([a-z]+)-->.*?<!--/sm-->", re.S)
DRAWING = re.compile(r'<svg class="ctc-svg .*?</svg>', re.S)
SIDING = re.compile(r'<a href="#w-([a-z0-9-]+)">')
SENTENCE_END = re.compile(r"\.(?=\s+[A-Z]|$)")


class PageError(Exception):
    pass


def frontmatter(path: Path) -> dict[str, str]:
    """The top-level `key: value` lines between the file's first two --- lines; name and description are required."""
    parts = path.read_text(encoding="utf-8").split("\n---\n", 1)
    if len(parts) != 2 or not parts[0].startswith("---\n"):
        raise PageError(f"{path}: no frontmatter")
    found = dict(re.findall(r"^(\w+):[ \t]*(.*?)[ \t]*$", parts[0], re.M))
    if missing := [key for key in ("name", "description") if not found.get(key)]:
        raise PageError(f"{path}: no {' or '.join(missing)} in its frontmatter")
    return found


def _first_sentence(text: str) -> str:
    return SENTENCE_END.split(text, maxsplit=1)[0]


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _line(text: str) -> str:
    # why: `backticks` in a description show as code on the page
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(text, quote=False))


def skill_row(meta: dict[str, str]) -> str:
    # why: "Use when X. More." shows as When + X; "Use before ..." and "Use for ..." keep their own first word
    m = re.match(r"Use (when|before|for) (.+)", _first_sentence(meta["description"]))
    if not m:
        raise PageError(f"skill {meta['name']}: its description must start with Use when, Use before or Use for")
    name = html.escape(meta["name"])
    return (
        f'      <li id="skill-{name}">\n'
        f'        <span class="trigger-when"><span class="when-prefix">{m[1].title()}</span>'
        f"{_line(_capital(m[2]))}</span>\n"
        f'        <span class="skill-pill">{name}</span>\n'
        "      </li>\n"
    )


def agent_row(meta: dict[str, str], domains: str | None) -> str:
    name = html.escape(meta["name"])
    desc = _capital(_first_sentence(meta["description"]))
    head = f'<span class="worker-name">{name}</span>'
    if domains is None:
        head = f'            <div class="row-head">{head}</div>\n'
    else:
        head = (
            '            <div class="row-head">\n'
            f"              {head}\n"
            f'              <span class="domain-tag">{html.escape(domains)}</span>\n'
            "            </div>\n"
        )
    return (
        f'          <li id="w-{name}">\n'
        f"{head}"
        f'            <span class="row-desc">{_line(desc)}.</span>\n'
        "          </li>\n"
    )


def drawn_order(page: str, agents: set[str]) -> list[str]:
    """The agents in the order the first panel drawing places them; PageError when any drawing names another set."""
    # why: an agent's last link is its siding or spur place (finding-verifier is also drawn earlier, as a signal)
    drawings = [list(dict.fromkeys(SIDING.findall(svg)[::-1]))[::-1] for svg in DRAWING.findall(page)]
    if not drawings:
        raise PageError(f"{PAGE_REL}: no panel drawing found")
    for drawn in drawings:
        if set(drawn) != agents:
            said = [
                f"{label}: {', '.join(sorted(names))}"
                for label, names in (("not drawn", agents - set(drawn)), ("drawn but gone", set(drawn) - agents))
                if names
            ]
            raise PageError(
                f"{PAGE_REL}: the panel drawing and .claude/agents differ ({'; '.join(said)}); "
                "redraw the sidings and the spur in www/astro/src/pages/admin/system-map.astro"
            )
    return drawings[0]


def fill(page: str, root: Path = ROOT) -> str:
    agents = {m["name"]: m for m in map(frontmatter, sorted((root / ".claude/agents").glob("*.md")))}
    skills = [frontmatter(p) for p in sorted((root / ".claude/skills").glob("*/SKILL.md"))]
    if not agents or not skills:
        raise PageError(f"{PAGE_REL}: no agents or no skills found under {root / '.claude'}")
    order = drawn_order(page, set(agents))
    readonly = {
        n for n, m in agents.items() if {"Edit", "Write"} <= set(re.findall(r"\w+", m.get("disallowedTools", "")))
    }
    with DOMAINS.open(encoding="utf-8", newline="") as f:
        domains = {row["agent"]: row["domains"] for row in csv.DictReader(f)}
    if differ := sorted(set(domains) ^ (set(agents) - readonly)):
        raise PageError(f"{DOMAINS.name} needs one row per builder and no other: check {', '.join(differ)}")
    rows = {
        "builders": "".join(agent_row(agents[n], domains[n]) for n in order if n not in readonly),
        "readonly": "".join(agent_row(agents[n], None) for n in order if n in readonly),
        "skills": "".join(map(skill_row, skills)),
    }
    if sorted(found := REGION.findall(page)) != sorted(rows):
        raise PageError(f"{PAGE_REL}: needs one region each of {', '.join(rows)}, found {', '.join(found) or 'none'}")
    return REGION.sub(lambda m: f"<!--sm:{m[1]}-->\n{rows[m[1]]}<!--/sm-->", page)


def filled(www: Path, root: Path = ROOT) -> str:
    """The page under `www` with its regions filled: the built copy, or the Astro page that builds it."""
    try:
        return fill(portal_common.page_source(PAGE_REL, www).read_text(encoding="utf-8"), root)
    except (OSError, UnicodeDecodeError, KeyError) as err:
        raise PageError(f"cannot fill {PAGE_REL}: {err!r}") from err


def write(www: Path, root: Path = ROOT) -> None:
    page = filled(www, root)
    try:
        (Path(www) / PAGE_REL).write_text(page, encoding="utf-8")
    except OSError as err:
        raise PageError(f"cannot fill {PAGE_REL}: {err!r}") from err


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Check that the site build can fill www/{PAGE_REL}.")
    parser.add_argument("--check", action="store_true", required=True, help="fill the page in memory; write nothing")
    parser.parse_args(argv)
    try:
        filled(ROOT / "www")
    except PageError as err:
        print(f"system_map_page: {err}", file=sys.stderr)
        return 1
    print(f"{PAGE_REL.name} can be filled")
    return 0


if __name__ == "__main__":
    sys.exit(main())
