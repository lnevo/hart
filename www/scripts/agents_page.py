# why: the counts on behind/agents.html are filled into the published copy from the checkout: the committed page holds {{name}} where a count goes and {{name?one|many}} where words follow the count, so
# why: no number is typed; a name fill() does not know stops the site build
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/site")
import page_values  # noqa: E402
from agents_facts import PageError  # noqa: E402

PAGE_REL = Path("behind/agents.html")
TOKEN = re.compile(r"\{\{(\w+)(?:\?([^|{}]*)\|([^{}]*))?\}\}")


def fill(page: str, found: dict[str, int]) -> str:
    def sub(m: re.Match[str]) -> str:
        name, one, many = m.groups()
        if name not in found:
            raise PageError(f"unknown count {{{{{name}}}}} in {PAGE_REL}")
        if one is None:
            return str(found[name])
        return one if found[name] == 1 else many

    return TOKEN.sub(sub, page)


def write(www: Path, package: Path | None = None) -> None:
    path = Path(www) / PAGE_REL
    found = page_values.get("agents", PageError, package)
    path.write_text(fill(path.read_text(encoding="utf-8"), found), encoding="utf-8")
