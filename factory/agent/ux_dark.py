"""Contrast only in the dark theme: uxdark-*.json (UA-4) and rubric ux-4's dark pass (UA-9), wiki/projects/ux-aa.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import ux_cdp
import ux_contrast
import ux_measure
import ux_page
import ux_timing

PREFIX = "uxdark"  # why: report_cards_v2 reads the card rubric's file (ux4-*.json) by prefix, so this file is never a card input
# why: theme.js's storage key and value; a page that sets data-theme-default still honours a stored choice
INIT = "try { localStorage.setItem('hart-theme', 'dark'); } catch (e) {}"
THEME = "document.documentElement.getAttribute('data-theme')"


def out_name(commit: str, key: str) -> str:
    return f"{PREFIX}-{commit[:12]}-{key}.json"


def one_width(browser: ux_cdp.Browser, url: str, width: int, mobile: bool, ctx: dict[str, Any]) -> dict[str, Any]:
    rubric = ctx["rubric"]
    tab = browser.tab(width, mobile, True)
    try:
        tab.send("Page.addScriptToEvaluateOnNewDocument", {"source": INIT})
        tab.goto(url)
        time.sleep(rubric["run"]["settle_s" if mobile else "desktop_settle_s"])
        tab.eval(ctx["probe"])
        theme = tab.eval(THEME)
        got = ux_page.run_axe(tab, ctx["axe"], rubric["axe"]["tags"])
        return {"theme": theme, "contrast": ux_page.contrast(tab, got)}
    finally:
        tab.close()


def measure_page(browser: ux_cdp.Browser, url: str, ctx: dict[str, Any]) -> dict[str, Any]:
    run = ctx["rubric"]["run"]
    out: dict[str, Any] = {"theme": {}, "contrast": {}}
    for width, mobile in ((run["mobile_width"], True), (run["desktop_width"], False)):
        got = one_width(browser, url, width, mobile, ctx)
        out["theme"][str(width)] = got["theme"]
        out["contrast"][str(width)] = got["contrast"]
    return out


def measure(
    paths: list[str], base: str, rubric: Mapping[str, Any], workers: int, log: Callable[[str], None]
) -> dict[str, dict[str, Any]]:
    ctx = {"rubric": rubric, "probe": ux_page.PROBE.read_text(encoding="utf-8"), "axe": ux_page.axe_source(rubric)}
    with ux_cdp.Browser() as browser:

        def one(path: str) -> tuple[str, dict[str, Any]]:
            ux_timing.page(path)
            try:
                got = measure_page(browser, base.rstrip("/") + path, ctx)
            except (ux_cdp.CdpError, OSError) as err:
                got = {"error": str(err) or type(err).__name__}
            log(f"{path}: {'error ' + got['error'] if 'error' in got else 'done'}")
            ux_timing.page("")
            return path, got

        with ThreadPoolExecutor(workers) as pool:
            return dict(pool.map(one, sorted(set(paths))))


def add_dark(
    pages: Mapping[str, dict[str, Any]], base: str, rubric: Mapping[str, Any], workers: int, log: Callable[[str], None]
) -> dict[str, dict[str, Any]]:
    # why: rubric ux-4's Accessibility reads the dark theme from the card's own run; the page cache keeps light only
    todo = [p for p, d in pages.items() if "error" not in d]
    with ux_timing.phase("dark theme (wall)"):
        got = measure(todo, base, rubric, workers, lambda m: log(f"dark {m}"))
    out = dict(pages)
    for path, dark in got.items():
        out[path] = (
            {**pages[path], "error": f"dark theme: {dark['error']}"}
            if "error" in dark
            else {**pages[path], "dark": dark}
        )
    return out


def tally(pages: Mapping[str, dict[str, Any]], rubric: Mapping[str, Any]) -> dict[str, Any]:
    darks = {p: d["dark"] for p, d in pages.items() if "dark" in d}
    bad = failing(darks, rubric)
    return {
        "decided": sum(len(g["judged"]) for d in darks.values() for g in d.get("contrast", {}).values()),
        "failed": sum(len(v) for w in bad.values() for v in w.values()),
        "not_dark": sorted(p for p, d in darks.items() if any(t != "dark" for t in d.get("theme", {}).values())),
    }


def failing(
    pages: Mapping[str, dict[str, Any]], rubric: Mapping[str, Any]
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    # why: the ux-3 thresholds, 4.5 and 3 for large text, as ux_strict applies them to the light run
    acc = rubric["areas"]["accessibility"]
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for path, d in pages.items():
        for width, got in d.get("contrast", {}).items():
            bad = ux_contrast.fails(got, acc["contrast"], acc["contrast_large"])
            if bad:
                out.setdefault(path, {})[width] = bad
    return out


def run(args: argparse.Namespace, log: Callable[[str], None]) -> tuple[Any, dict[str, Any]]:
    rubric = ux_measure.rubric_for(ux_measure.DEFAULT)
    commit = ux_measure.resolve_commit(args.commit)
    slices = {0: sorted(args.pages)} if args.pages else ux_measure.slice_pages(commit, args.base, rubric)
    every = sorted({p for ps in slices.values() for p in ps})
    pages = measure(every, args.base, rubric, args.workers, log)
    key = hashlib.sha1(
        json.dumps([ux_measure.code_version(), args.base, every, "dark"]).encode(), usedforsecurity=False
    ).hexdigest()[:10]
    bad = failing(pages, rubric)
    result = {
        "commit": commit,
        "base": args.base,
        "theme": "dark",
        "rubric": ux_measure.DEFAULT,
        "slices": {str(n): ps for n, ps in slices.items()},
        "errors": {p: d["error"] for p, d in pages.items() if "error" in d},
        "not_dark": sorted(p for p, d in pages.items() if any(t != "dark" for t in d.get("theme", {}).values())),
        "decided": sum(len(g["judged"]) for d in pages.values() for g in d.get("contrast", {}).values()),
        "failed": sum(len(v) for w in bad.values() for v in w.values()),
        "failing": bad,
        "pages": pages,
    }
    if result["errors"]:
        return None, result
    path = ux_page.CACHE / out_name(commit, key)
    ux_measure.save(path, result)
    return path, result


def print_report(result: Mapping[str, Any]) -> None:
    print(f"dark theme, contrast only: {result['decided']} judged, {result['failed']} under the bar")
    for path, widths in result["failing"].items():
        for width, bad in widths.items():
            for f in bad:
                print(f"{path} {width}px {f['ratio']} (need {f['need']}) {f['target']}")
    for p in result["not_dark"]:
        print(f"theme not dark: {p}")
    for p, e in result["errors"].items():
        print(f"not measured: {p}: {e}")
