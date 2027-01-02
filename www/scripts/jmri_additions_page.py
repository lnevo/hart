"""Fill the "How JMRI runs the layout" page's counts and host lists from the repository.

behind/jmri-additions.html marks each number and host list that describes the
railroad's data with a region:

    <!--ja:planned-masts-->79<!--/ja-->

fill() replaces each region's contents with the value read from the checkout:

- the masts the device master plans (the device master, all levels), split into those with
  lamps and the hidden lower level masts (virtual, IF$vsm);
- the masts signal_coordinator.py hands over (those whose heads are LCOS heads, IH plus node and signal number, by
  the rule its _collect_beans enrols them with: sml_lcos.py, imported through hartlib.layout.coordinator.lcos_rule) and
  their Signal Mast Logic destinations in tables.xml, against the rest;
- the plant switches panel_status.py flips (M2T/MTT turnouts with both feedback sensors, its
  _included_plant_turnouts);
- which hosts install each Jython script (tools/hosts/pi/jython_scripts.txt for the Pi and the Mac, the Windows
  apply script).

A region the code does not know, or a known one missing from the page, stops the build. The prose around the
regions is written by hand and checked by the repo audits (www/README.md, "Pages that describe the repo").

    python3 www/scripts/jmri_additions_page.py           # rewrite the page
    python3 www/scripts/jmri_additions_page.py --check   # exit 1 when the page is stale (factory/check.sh)

prepare_site.py fills the built copy on every site build.
"""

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
from portal_common import page_source  # noqa: E402
from jmri_additions_facts import PageError, facts  # noqa: E402

ROOT = hartlib.root.REPO_ROOT

PAGE_REL = "behind/jmri-additions.html"
REGION = re.compile(r"<!--ja:([a-z0-9-]+)-->(.*?)<!--/ja-->", re.S)
WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()

HOST_ORDER = ("Pi", "Windows", "Mac")
HOST_NAMES = {"Pi": "the Pi", "Windows": "Windows", "Mac": "the Mac"}
SCRIPTS = (
    "signal_coordinator.py",
    "panel_status.py",
    "hide_cats_desk_windows.py",
    "hide_band_panels.py",
    "jmri_cmd_watcher.py",
    "sts_car_sync.py",
    "mimic_relay.py",
    "cs105_status.py",
)


def word(n: int) -> str:
    return WORDS[n] if n < len(WORDS) else str(n)


def _and(items: list[str]) -> str:
    if not items:
        return ""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _parts_sentence(parts: tuple[str, ...]) -> str:
    files = _and(["<code>%s.py</code>" % m for m in parts])
    n = word(len(parts)).capitalize()
    if len(parts) == 1:
        return "One module beside it holds the rest of its code and is deployed with it: %s." % files
    return "%s modules beside it hold the rest of its code and are deployed with it: %s." % (n, files)


def _hosts_cell(script: str, hosts: dict) -> str:
    on = [h for h in HOST_ORDER if script in hosts[h]]
    if not on:
        raise PageError("%s is on the page but no host installs it" % script)
    if len(on) == len(HOST_ORDER):
        return "every host (" + _and([HOST_NAMES[h] for h in HOST_ORDER]) + ")"
    return _and([HOST_NAMES[h] for h in on]) + (" only" if len(on) == 1 else "")


def regions(f: dict) -> dict:
    unknown = set().union(*f["hosts"].values()) - set(SCRIPTS)
    if unknown:
        raise PageError("hosts install Jython scripts the page does not list: %s" % sorted(unknown))
    vals = {
        "planned-masts": str(f["planned"]),
        "planned-mu": str(f["planned-mu"]),
        "planned-staging": str(f["planned-staging"]),
        "planned-lit": str(f["lit"]),
        "planned-hidden": word(f["hidden"]),
        "wired-masts": word(f["wired"]),
        "wired-masts-noun": "mast" if f["wired"] == 1 else "masts",
        "wired-dests": word(f["wired-dests"]),
        "other-sources": str(f["other"]),
        "other-dests": str(f["other-dests"]),
        "plant-turnouts": str(f["plant"]),
        "script-count": word(len(SCRIPTS)),
        "script-count-cap": word(len(SCRIPTS)).capitalize(),
    }
    for s in SCRIPTS:
        vals["hosts-" + s[:-3].replace("_", "-")] = _hosts_cell(s, f["hosts"])
    for s, parts in f["parts"].items():
        vals["parts-" + s[:-3].replace("_", "-")] = _parts_sentence(parts)
    return vals


def fill(page: str, f: dict) -> str:
    vals = regions(f)
    seen = set()

    def sub(m):
        key = m.group(1)
        if key not in vals:
            raise PageError("unknown region ja:%s in %s" % (key, PAGE_REL))
        seen.add(key)
        return "<!--ja:%s-->%s<!--/ja-->" % (key, vals[key])

    out = REGION.sub(sub, page)
    missing = set(vals) - seen
    if missing:
        raise PageError("regions missing from %s: %s" % (PAGE_REL, ", ".join(sorted(missing))))
    return out


def write(www: Path, package: Path | None = None) -> bool:
    path = page_source(PAGE_REL, www)
    old = path.read_text(encoding="utf-8")
    new = fill(old, page_values.get("jmri-additions", PageError, package))
    if new != old:
        path.write_text(new, encoding="utf-8")
    return new != old


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    www = ROOT / "www"
    try:
        if "--check" in argv:
            old = page_source(PAGE_REL, www).read_text(encoding="utf-8")
            if fill(old, facts()) != old:
                print("www/%s is stale; run python3 www/scripts/jmri_additions_page.py" % PAGE_REL)
                return 1
            print("jmri-additions.html is current")
            return 0
        print(("wrote" if write(www) else "unchanged:") + " www/" + PAGE_REL)
        return 0
    except (PageError, OSError, ValueError) as e:
        print("jmri_additions_page: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
