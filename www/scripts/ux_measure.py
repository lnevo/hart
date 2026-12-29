#!/usr/bin/env hart-python
"""Scripted website UX scores by fixed rules: wiki/projects/ux-eight.md (U-L0), rules in factory/agent/ux_rubric_6.toml."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "factory/agent")
from hartlib.core import fingerprint  # noqa: E402
import ux_cdp  # noqa: E402
import ux_facts  # noqa: E402
import ux_page_cache  # noqa: E402
import ux_pages  # noqa: E402
import ux_slices  # noqa: E402
import ux_strict  # noqa: E402
import ux_timing  # noqa: E402
from ux_page import AGENT, CACHE, PROBE, UxError, axe_source, measure_page  # noqa: E402

REPO = hartlib.root.REPO_ROOT
SCRIPTS = REPO / "www/scripts"
RUBRIC = REPO / "factory/agent/ux_rubric.toml"
VERSIONS = {"ux-1": RUBRIC, **{f"ux-{n}": REPO / f"factory/agent/ux_rubric_{n}.toml" for n in range(2, 7)}}
PREFIX = {"ux-1": "ux", "ux-2": "ux2", "ux-3": "ux3", "ux-4": "ux4", "ux-5": "ux5", "ux-6": "ux6"}
# why: the Website UX card's last rubric was ux-6; ux-1 to ux-5 (ux_rubric_5.toml) stay runnable
DEFAULT = "ux-6"
HTTP_WORKERS = 8  # why: link checks are HTTP only; --workers sizes the Chrome tabs
BASE = "https://www.hartrailroad.com"
AREAS = ("navigation", "layout", "mobile", "accessibility", "clarity", "consistency", "weight", "links")
MADE_UP = "ux-measure-made-up-fragment"
FRAGMENT_SAFE = "!$&'()*+,;=:@/?|-._~"
FRAGMENT_RULE = """A link's fragment resolves on its target page, as a phone browser shows it, when:
1. the target, loaded at 375 px with scripts and read settle_s after its load event, has an element with that id or
   an a with that name (a measured page: read after its scroll-through; any other: read from the made-up load in 2);
2. or, with no such element, the target loaded with the fragment reacts unlike the target loaded with a made-up
   fragment (MADE_UP), both read settle_s after load: window.scrollY differs, or whether location.hash still holds
   the fragment differs, or the list of chosen elements differs (:target, aria-selected, aria-pressed or
   aria-expanded "true", aria-current, details or dialog open): the page's script read the hash and did something
   it does not do for a fragment it does not know (a tab opened, a sheet picked, the hash consumed);
3. or the target loaded with the fragment has a chosen element with role "tab" and an attribute other than class,
   style, role or aria-* whose value is the fragment: a link to the tab a page opens anyway (/photos/#historical,
   data-cat). A state value such as aria-current "page" or aria-selected "true" does not count.
Otherwise it is "no id for"."""


def lan_only(url: str) -> bool:
    # why: a .local host answers only on the house network, so its silence is the same every run and need not stop the cache
    host = urllib.parse.urlsplit(url).hostname or ""
    return host.endswith(".local")


def kept(fragment: str) -> bool:
    # why: an empty fragment or "top" in any case scrolls to the top with no target (HTML spec, "the indicated part")
    return fragment.lower() in ("", "top")


def load_rubric(path: Path = RUBRIC) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise UxError(f"{path}: {err}") from err


def rubric_for(version: str) -> dict[str, Any]:
    base = load_rubric()
    if version not in VERSIONS:
        raise UxError(f"no rubric {version}; known: {', '.join(VERSIONS)}")
    if version == base["version"]:
        return base
    over = load_rubric(VERSIONS[version])
    if "extends" in over:
        if over["extends"] == version:
            raise UxError(f"rubric {version} extends itself")
        parent = rubric_for(over["extends"])
        return {
            **parent,
            "version": over["version"],
            "ladders": {**parent["ladders"], **over.get("ladders", {})},
            "areas": {**parent["areas"], **over.get("areas", {})},
            **{k: over[k] for k in ("exempt_requests", "facts") if k in over},
        }
    return {**base, "version": over["version"], "ladders": over["ladders"], "areas": over["areas"]}


def ladder(steps: list[list[float]], share: float) -> float:
    for limit, score in steps:
        if share <= limit + 1e-9:
            return float(score)
    return float(steps[-1][1])


def head(url: str, tries: int = 2) -> int:
    for _ in range(tries):
        got = head_once(url)
        if got:
            return got
    return 0


def head_once(url: str) -> int:
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return int(r.status)
        except urllib.error.HTTPError as err:
            if method == "HEAD" and err.code in (405, 501):
                continue
            return int(err.code)
        except (OSError, urllib.error.URLError):
            return 0
    return 0


def address(url: str, fragment: str) -> str:
    return f"{url}#{urllib.parse.quote(fragment, safe=FRAGMENT_SAFE)}"


def render(pairs: list[tuple[str, str]], run_cfg: Mapping[str, Any], workers: int) -> dict[tuple[str, str], Any]:
    # why: a load that fails twice is None, so the link is "not reached" rather than a missing id
    if not pairs:
        return {}
    probe = PROBE.read_text(encoding="utf-8")
    with ux_cdp.Browser() as browser:

        def one(pair: tuple[str, str]) -> dict[str, Any] | None:
            try:
                tab = browser.tab(run_cfg["mobile_width"], True)
            except (ux_cdp.CdpError, OSError):
                return None
            try:
                tab.goto(address(*pair))
                time.sleep(run_cfg["settle_s"])
                tab.eval(probe)
                return tab.eval(f"__ux.reaction({json.dumps(pair[1])})")
            except (ux_cdp.CdpError, OSError):
                return None
            finally:
                try:
                    tab.close()
                except (ux_cdp.CdpError, OSError):
                    pass

        return fetch_all(one, pairs, workers, lambda r: r is None)


def handled(got: Mapping[str, Any], made_up: Mapping[str, Any]) -> bool:
    # why: rules 2 and 3 of FRAGMENT_RULE
    return bool(got["named"]) or any(got[k] != made_up[k] for k in ("scroll", "kept", "chosen"))


def fetch_all(fn: Callable[[Any], Any], urls: list[Any], workers: int, missed: Callable[[Any], bool]) -> dict[Any, Any]:
    with ThreadPoolExecutor(workers) as pool:
        got = dict(zip(urls, pool.map(fn, urls), strict=True))
        again = [u for u in urls if missed(got[u])]
        got.update(zip(again, pool.map(fn, again), strict=True))
    return got


def check_links(
    pages: Mapping[str, dict[str, Any]], base: str, workers: int, run_cfg: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    run_cfg = run_cfg or load_rubric()["run"]
    links = [ln for d in pages.values() for ln in d.get("links", {}).get("links", [])]
    with ux_timing.phase("links: status of each target"):
        status = fetch_all(head, sorted({ln["url"] for ln in links}), workers, lambda s: s == 0)
    # why: a measured page's ids are read from its rendered page after the scroll-through, never from its source
    ids: dict[str, set[str] | None] = {
        base.rstrip("/") + p: set(d.get("links", {}).get("ids", [])) for p, d in pages.items()
    }
    # why: a broken or unreached target is scored by its status, so its fragments are not loaded
    wanted = {(ln["url"], ln["fragment"]) for ln in links if not kept(ln["fragment"])}
    wanted = {(u, f) for u, f in wanted if 200 <= status.get(u, 0) < 400}
    loose = sorted({u for u, f in wanted if f not in (ids.get(u) or set())})
    with ux_timing.phase("links: made-up fragment loads"):
        made_up = render([(u, MADE_UP) for u in loose], run_cfg, workers)
    for u in loose:
        if u not in ids:
            got = made_up[(u, MADE_UP)]
            ids[u] = None if got is None else set(got["ids"])
    todo = sorted((u, f) for u, f in wanted if u in loose and (got := ids[u]) is not None and f not in got)
    with ux_timing.phase("links: fragment loads"):
        reacted = render([p for p in todo if made_up[(p[0], MADE_UP)] is not None], run_cfg, workers)
    found: dict[str, dict[str, bool | None]] = {}
    for u, f in todo:
        before, got = made_up[(u, MADE_UP)], reacted.get((u, f))
        found.setdefault(u, {})[f] = None if before is None or got is None else handled(got, before)
    return {"status": status, "ids": ids, "handled": found}


def unreached(linked: Mapping[str, Any]) -> list[str]:
    gone = {u for u, s in linked["status"].items() if s == 0} | {u for u, i in linked["ids"].items() if i is None}
    gone |= {address(u, f) for u, fs in linked.get("handled", {}).items() for f, h in fs.items() if h is None}
    return sorted(gone)


def faults(path: str, d: dict[str, Any], linked: Mapping[str, Any], rubric: Mapping[str, Any]) -> dict[str, list[str]]:
    a = rubric["areas"]
    if "error" in d:
        return {k: [f"not measured: {d['error']}"] for k in AREAS}
    links = d["links"]["links"]
    # why: a target not reached (status 0, ids None, a fragment load None) is in "unreached" and exits 2, never a broken link or no id
    status = {ln["url"]: linked["status"].get(ln["url"], 0) for ln in links}
    broken = sorted({u for u, s in status.items() if s and not 200 <= s < 400})
    out: dict[str, list[str]] = {
        "navigation": navigation_faults(d, linked, a["navigation"], broken),
        "layout": [],
        "mobile": [f"{f['target']} {f['w']}x{f['h']}" for f in d["taps"]["fails"]],
        "accessibility": accessibility_faults(d),
        "clarity": clarity_faults(d["clarity"], a["clarity"]),
        "consistency": consistency_faults(d),
        "weight": weight_faults(d["weight"], a["weight"]),
        "links": ([f"page status {d['status']}"] if d["status"] != 200 else [])
        + [f"{s} {u}" for u, s in d["bad_requests"] if not exempt_request(d, u, s, rubric)]
        + [f"broken link {b}" for b in broken],
    }
    if d["layout"]["scroll_width"] > rubric["run"]["mobile_width"]:
        out["layout"].append(f"scrollWidth {d['layout']['scroll_width']} at {rubric['run']['mobile_width']} px")
    if rubric["version"] != "ux-1":
        ux_strict.add_faults(d, linked, rubric, out)
    return out


def exempt_request(d: Mapping[str, Any], url: str, status: int, rubric: Mapping[str, Any]) -> bool:
    # why: a rubric with no `exempt_requests` (ux-3 and earlier) exempts nothing; the page origin is stored by ux_page
    got, page = urllib.parse.urlsplit(url), d.get("origin")
    return any(
        status == rule["status"] and page is not None and list(got[:2]) == list(page) and got.path in rule["paths"]
        for rule in rubric.get("exempt_requests", [])
    )


def navigation_faults(
    d: Mapping[str, Any], linked: Mapping[str, Any], nav: Mapping[str, Any], broken: list[str]
) -> list[str]:
    # why: a broken target is one fault, "broken link"; its fragment is not also a missing id
    missing = sorted(
        {
            f"{ln['url']}#{ln['fragment']}"
            for ln in d["links"]["links"]
            if not kept(ln["fragment"])
            and ln["url"] not in broken
            and (got := linked["ids"].get(ln["url"], set())) is not None
            and ln["fragment"] not in got
            and linked.get("handled", {}).get(ln["url"], {}).get(ln["fragment"], False) is False
        }
    )
    out = (
        [f"{d['nav']['h2']} h2s and no jump list"] if d["nav"]["h2"] >= nav["jump_h2"] and not d["nav"]["jump"] else []
    )
    return out + [f"no id for {m}" for m in missing] + [f"broken link {b}" for b in broken]


def accessibility_faults(d: Mapping[str, Any]) -> list[str]:
    out = [
        f"axe {v['id']} ({v['nodes']} nodes) at {width} px"
        for width, got in d["axe"].items()
        for v in got["violations"]
    ]
    out += [f"{f} at 375 px" for f in d["keyboard"]["fails"]]
    return out + [f"{f} at 1280 px" for f in d["keyboard_desktop"]["fails"]]


def clarity_faults(js_off: Mapping[str, Any], spec: Mapping[str, Any]) -> list[str]:
    least = spec["placeholder_min_chars" if js_off["placeholders"] else "min_chars"]
    if js_off["rest_chars"] >= least:
        return []
    shown = f" beside {js_off['placeholders'][0]!r}" if js_off["placeholders"] else ""
    return [f"{js_off['rest_chars']} characters with JS off{shown}"]


def consistency_faults(d: Mapping[str, Any]) -> list[str]:
    c = d["consistency"]
    out = [k for k in ("description", "viewport", "lang", "canonical") if not c[k]]
    if c["h1"] != 1 or d["clarity"]["h1"] != 1:
        out.append(f"{c['h1']} h1 with JS, {d['clarity']['h1']} without")
    return out


def weight_faults(weight: Mapping[str, Any], spec: Mapping[str, Any]) -> list[str]:
    kb = weight["after_scroll"] / 1000
    if kb <= spec["budget_kb"]:
        return []
    out = [f"{kb:.0f} KB after scroll ({weight['arrival'] / 1000:.0f} KB on arrival)"]
    return out + ([f"over {spec['heavy_kb']} KB"] if kb > spec["heavy_kb"] else [])


def score(pages: Mapping[str, dict[str, Any]], linked: Mapping[str, Any], rubric: Mapping[str, Any]) -> dict[str, Any]:
    per = {p: faults(p, d, linked, rubric) for p, d in pages.items()}
    n = len(per) or 1
    areas = []
    for key in AREAS:
        spec = rubric["areas"][key]
        failing = {p: f[key] for p, f in per.items() if f[key]}
        if key == "mobile":
            total = sum(d.get("taps", {}).get("targets", 0) for d in pages.values())
            bad = sum(len(f) for f in failing.values())
            share = 100 * bad / (total or 1)
            measured = f"{bad} of {total} tap targets fail on {len(failing)} of {len(per)} pages"
        elif key == "weight":
            share = min(100.0, 100 * sum(len(f) for f in failing.values()) / n)
            measured = (
                f"{len(failing)} of {len(per)} pages over {spec['budget_kb']} KB after scroll"
                if rubric["version"] == "ux-1"
                else f"{sum(len(f) for f in failing.values())} faults on {len(failing)} of {len(per)} pages"
            )
        else:
            share = 100 * len(failing) / n
            measured = f"{len(failing)} of {len(per)} pages fail"
        worst = sorted(failing, key=lambda p: (-len(failing[p]), p))[:8]
        if worst:
            measured += ": " + "; ".join(f"{p} ({len(failing[p])}: {failing[p][0]})" for p in worst)
        got = ladder(rubric["ladders"][spec["ladder"]], share)
        areas.append({"key": key, "area": spec["name"], "score": got, "share": round(share, 2), "measured": measured})
    mean = round(sum(a["score"] for a in areas) / len(areas), 2)
    return {"areas": areas, "mean_of_eight": mean, "faults": per}


def contrast_note(pages: Mapping[str, dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for d in pages.values():
        for got in d.get("axe", {}).values():
            for reason, count in got["contrast_incomplete"].items():
                out[reason] = out.get(reason, 0) + count
    return dict(sorted(out.items()))


def score_version() -> str:
    # why: what turns kept measurements into areas; a change here scores the kept pages again without measuring them
    return fingerprint.key(
        Path(__file__),
        *VERSIONS.values(),
        *(SCRIPTS / f"ux_{m}.py" for m in ("pages", "strict", "page_cache", "dark")),
        REPO / "factory/agent/ux_facts.py",
    )[:12]


def code_version() -> str:
    # why: the run file's key; every rubric measures with ux_rubric.toml's run and axe settings
    return fingerprint.key(ux_page_cache.measure_version(load_rubric()), score_version())[:12]


def slice_pages(commit: str, base: str, rubric: Mapping[str, Any]) -> dict[int, list[str]]:
    return slice_plan(commit, base, rubric)[0]


def slice_plan(commit: str, base: str, rubric: Mapping[str, Any]) -> tuple[dict[int, list[str]], dict[int, list[str]]]:
    # why: the slices' pages on the sitemap, and per slice the names parked off it; a name never in www/ fails (LE-12b)
    try:
        card_slices = ux_slices.load(commit)
    except (ux_slices.SliceError, ValueError, KeyError) as err:
        raise UxError(str(err)) from err
    req = urllib.request.Request(base.rstrip("/") + "/sitemap.xml", headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            paths = ux_pages.sitemap_paths(r.read().decode("utf-8", errors="replace"), base)
    except (OSError, urllib.error.URLError) as err:
        raise UxError(f"{base}/sitemap.xml: {err}") from err
    try:
        history = ux_pages.site_history(REPO, commit)
        got = ux_pages.resolve(card_slices, paths, rubric.get("aliases", {}), history)
        live = got.live()
    except ValueError as err:
        raise UxError(f"{base}/sitemap.xml: {err}") from err
    for n, names in sorted(got.parked.items()):
        gone = "the whole slice drops out" if n not in live else "the rest is measured"
        print(f"ux-measure: slice {n}: parked, not on {base}/sitemap.xml: {', '.join(names)}; {gone}", file=sys.stderr)
    return live, got.parked


def measure(
    paths: Iterable[str], base: str, rubric: Mapping[str, Any], workers: int, log: Callable[[str], None]
) -> dict[str, dict[str, Any]]:
    probe = PROBE.read_text(encoding="utf-8")
    axe = axe_source(rubric)
    todo = sorted(set(paths))
    out: dict[str, dict[str, Any]] = {}
    with ux_cdp.Browser() as browser:

        def one(path: str) -> tuple[str, dict[str, Any]]:
            ux_timing.page(path)
            try:
                got = measure_page(browser, base.rstrip("/") + path, probe, axe, rubric)
            except (ux_cdp.CdpError, OSError) as err:
                # why: a Chrome that exits mid-run breaks the socket with an OSError; that page is not measured
                got = {"error": str(err) or type(err).__name__}
            log(f"{path}: {'error ' + got['error'] if 'error' in got else 'done'}")
            ux_timing.page("")
            return path, got

        with ThreadPoolExecutor(workers) as pool:
            out.update(pool.map(one, todo))
    return out


def measure_changed(
    every: list[str], args: argparse.Namespace, rubric: Mapping[str, Any], log: Callable[[str], None]
) -> tuple[dict[str, dict[str, Any]], str | None]:
    # why: a page is measured again only when its HTML, a file it loaded or the measuring code changed (any rubric)
    store = ux_page_cache.Store(CACHE / "pages" / ux_page_cache.measure_version(rubric), args.base)
    store.prune()
    with ux_timing.phase("page cache: html"):
        html = ux_page_cache.html_digests(args.base, every, HTTP_WORKERS)
    with ux_timing.phase("page cache: loaded files"):
        pages, deps = ({}, {}) if args.fresh else ux_page_cache.reusable(store, html, HTTP_WORKERS)
    todo = [p for p in every if p not in pages]
    log(f"{len(pages)} of {len(every)} pages from the cache; {len(todo)} to measure; links checked again")
    with ux_timing.phase("measure pages (wall)"):
        fresh = measure(todo, args.base, rubric, args.workers, log) if todo else {}
    wanted = {u: k for d in fresh.values() for u, k in d.get("requests", {}).items()}
    with ux_timing.phase("page cache: loaded files"):
        now = ux_page_cache.tokens(wanted, HTTP_WORKERS)
        # why: a page deployed while it was measured is not kept under either version of its HTML
        after = ux_page_cache.html_digests(args.base, fresh, HTTP_WORKERS) if fresh else {}
    for path, d in fresh.items():
        got = {u: now[u] for u in d.pop("requests", {})}
        if "error" in d or html.get(path) is None or after.get(path) != html[path]:
            continue
        clean = {u: t for u, t in got.items() if t is not None}
        if len(clean) == len(got):
            store.save({"path": path, "html": html[path] or "", "deps": clean, "page": d})
        deps[path] = clean
    pages.update(fresh)
    return dict(sorted(pages.items())), ux_page_cache.site_key(html, deps)


def resolve_commit(ref: str) -> str:
    commit = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "--verify", f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if not commit:
        raise UxError(f"unknown commit {ref}")
    return commit


def run(args: argparse.Namespace, log: Callable[[str], None]) -> tuple[Path | None, dict[str, Any]]:
    version = getattr(args, "rubric", DEFAULT)
    rubric = rubric_for(version)
    commit = resolve_commit(args.commit)
    slices, parked = ({0: sorted(args.pages)}, {}) if args.pages else slice_plan(commit, args.base, rubric)
    every = sorted({p for ps in slices.values() for p in ps})
    pages, site = measure_changed(every, args, rubric, log)
    pages, dark = dark_pass(pages, args, rubric, log)
    key = fingerprint.key(json.dumps([code_version(), args.base, every, site]))[:10]
    # why: each rubric has its own file prefix, so a run of one is not taken for a run of another
    out_path = CACHE / f"{PREFIX[version]}-{commit[:12]}-{key}.json"
    measured = {p: d for p, d in pages.items() if "error" not in d}
    linked = links_of(measured, args, rubric)
    scored = score(pages, linked, rubric)
    result = {
        "commit": commit,
        "base": args.base,
        "site": site,
        "code": code_version(),
        "axe": rubric["axe"]["version"],
        "rubric": version,
        "slices": {str(n): ps for n, ps in slices.items()},
        "parked": {str(n): names for n, names in sorted(parked.items())},
        "areas": scored["areas"],
        "mean_of_eight": scored["mean_of_eight"],
        "contrast_incomplete": contrast_note(pages),
        "link_targets": len(linked["status"]),
        "errors": {p: d["error"] for p, d in pages.items() if "error" in d},
        "unreached": unreached(linked),
        "pages": {p: {**d, "faults": scored["faults"][p]} for p, d in pages.items()},
    }
    if version != "ux-1":
        old = score(pages, linked, rubric_for("ux-1"))
        result["ux-1"] = {"areas": old["areas"], "mean_of_eight": old["mean_of_eight"]}
        result.update(ux_strict.summary(measured, linked, rubric))
        result["external"] = linked.get("external", {})
    if dark is not None:
        result["dark"] = dark
    add_facts(result, args, rubric, commit)
    # why: a page not measured or read, or a link (or external link) not reached, may pass next run; a cache would repeat it
    silent = any(s == 0 and not lan_only(u) for u, (s, _) in linked.get("external", {}).items())
    if result["errors"] or result["unreached"] or site is None or silent:
        return None, result
    save(out_path, result)
    return out_path, result


def add_facts(result: dict[str, Any], args: argparse.Namespace, rubric: Mapping[str, Any], commit: str) -> None:
    # why: ux-5 scores Facts sourced and Value to readers from the register in this run; a --pages run is no card score
    if "facts" not in rubric or args.pages:
        return
    with ux_timing.phase("facts register"):
        try:
            got = ux_facts.measure(args.base, commit, weights=ux_facts.tier_weights(rubric["facts"]))
        except ux_facts.FactsError as err:
            raise UxError(str(err)) from err
    result["facts"] = got
    result["areas"] = [*result["areas"], *ux_facts.card_areas(got)]
    result["errors"].update({p: e for p, e in got["errors"].items() if p not in result["errors"]})


def dark_pass(
    pages: dict[str, dict[str, Any]], args: argparse.Namespace, rubric: Mapping[str, Any], log: Callable[[str], None]
) -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
    # why: rubric ux-4 judges contrast in the dark theme too (ux_rubric_4.toml), in the same run as the light pages
    if not rubric["areas"]["accessibility"].get("dark"):
        return pages, None
    import ux_dark  # noqa: PLC0415  # why: ux_dark imports this module

    pages = ux_dark.add_dark(pages, args.base, rubric, args.workers, log)
    return pages, ux_dark.tally(pages, rubric)


def links_of(
    measured: Mapping[str, dict[str, Any]], args: argparse.Namespace, rubric: Mapping[str, Any]
) -> dict[str, Any]:
    with ux_timing.phase("links (wall)"):
        linked = check_links(measured, args.base, args.workers, rubric["run"])
    if rubric["version"] != "ux-1":
        with ux_timing.phase("outbound and redirects (wall)"):
            linked.update(ux_strict.check_outbound(measured, linked["status"], rubric["areas"]["links"], HTTP_WORKERS))
    return linked


def save(out_path: Path, result: Mapping[str, Any]) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(out_path)


def print_json(result: Mapping[str, Any]) -> None:
    keep = ("commit", "base", "axe", "rubric", "areas", "mean_of_eight", "contrast_incomplete", "errors", "unreached")
    extra = ("parked", "ux-1", "dark", "contrast_sampled", "vitals", "external_links", "external_refused", "facts")
    out = {k: result[k] for k in (*keep, *extra) if k in result}
    if "reading_ease" in result:
        out["reading_ease_median"] = result["reading_ease"]["median"]
    print(json.dumps(out, indent=1))


def print_areas(result: Mapping[str, Any]) -> None:
    for area in result["areas"]:
        print(f"{area['score']:>4}  {area['area']}: {area['measured']}")
    print(
        f"mean of the eight: {result['mean_of_eight']}; colour contrast axe left undecided: {result['contrast_incomplete']}"
    )
    if "ux-1" in result:
        old = {a["key"]: a["score"] for a in result["ux-1"]["areas"]}
        print(f"under ux-1: {old}, mean {result['ux-1']['mean_of_eight']}")
        print(f"contrast from pixels: {result['contrast_sampled']}; Chrome vitals: {result['vitals']}")
        print(f"reading ease of the opening prose, median: {result['reading_ease']['median']}")
        print(f"external links: {result['external_links']}; refused, not scored: {result['external_refused']}")
    if "dark" in result:
        dark = result["dark"]
        print(
            f"dark theme contrast: {dark['decided']} judged, {dark['failed']} under the bar; not dark: {dark['not_dark']}"
        )
    if "facts" in result:
        print("\n".join(ux_facts.report({**result["facts"], "errors": {}})))
    for p, e in result["errors"].items():
        print(f"not measured: {p}: {e}")


def main_dark(a: argparse.Namespace) -> int:
    import ux_dark  # noqa: PLC0415  # why: ux_dark imports this module

    try:
        path, result = ux_dark.run(a, lambda m: print(m, file=sys.stderr, flush=True))
    except (UxError, ux_cdp.CdpError) as err:
        print(f"ux_measure: {err}", file=sys.stderr)
        return 1
    ux_dark.print_report(result)
    print(f"wrote {path}" if path else "not cached: a page was not measured; the next run measures again")
    return 2 if result["errors"] else 0


def main_rubric(version: str) -> int:
    # why: factory/agent/ux_facts.py and factory/audit/ux_changed.py read the rubric through this
    try:
        print(json.dumps(rubric_for(version)))
    except UxError as err:
        print(f"ux_measure: {err}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="website UX areas scored by fixed rules (factory/agent/ux_rubric_6.toml)")
    ap.add_argument("--commit", default="HEAD", help="read the slice lists from this commit (default HEAD)")
    ap.add_argument("--base", default=BASE, help=f"site to measure (default {BASE})")
    ap.add_argument("--pages", nargs="*", help="measure these paths instead of the slices")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--fresh", action="store_true", help="measure again even when this commit is cached")
    ap.add_argument("--keep", type=Path, help="also write the whole result here, cached or not")
    ap.add_argument("--json", action="store_true", help="print the areas as JSON")
    ap.add_argument("--timing", action="store_true", help="print the seconds each phase took, per page, on stderr")
    ap.add_argument(
        "--rubric", choices=sorted(VERSIONS), default=DEFAULT, help=f"score by this rubric (default {DEFAULT})"
    )
    ap.add_argument(
        "--dark", action="store_true", help="contrast only with the dark theme set, written to uxdark-*.json"
    )
    ap.add_argument("--print-rubric", action="store_true", help="print the rubric as JSON and measure nothing")
    a = ap.parse_args(argv)
    if a.print_rubric:
        return main_rubric(a.rubric)
    if a.dark:
        return main_dark(a)
    try:
        path, result = run(a, lambda m: print(m, file=sys.stderr, flush=True))
    except (UxError, ux_cdp.CdpError) as err:
        print(f"ux_measure: {err}", file=sys.stderr)
        return 1
    if a.json:
        print_json(result)
    else:
        print_areas(result)
    for u in result.get("unreached", []):
        print(f"not reached: {u}")
    for u, (s, _) in sorted(result.get("external", {}).items()):
        if s == 0:
            print(f"external, no answer: {u}")
    if a.timing:
        print(ux_timing.table(), file=sys.stderr)
    if a.keep:
        a.keep.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
        print(f"kept {a.keep}")
    if path is None:
        print("not cached: a page was not measured or read, or a link not reached; the next run measures again")
    else:
        print(f"wrote {path}")
    # why: exit 2 so a caller cannot take a run with an unmeasured page or an unreached link as a full score
    return 2 if result["errors"] or result.get("unreached") else 0


if __name__ == "__main__":
    sys.exit(main())
