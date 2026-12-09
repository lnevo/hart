#!/usr/bin/env python3
"""Scripted website UX scores by fixed rules: wiki/projects/ux-eight.md (U-L0), rules in tools/agent/ux_rubric_2.toml."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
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

hartlib.root.use("tools/agent")
import report_card_measures  # noqa: E402
import ux_cdp  # noqa: E402
import ux_contrast  # noqa: E402
import ux_pages  # noqa: E402
import ux_strict  # noqa: E402

REPO = hartlib.root.REPO_ROOT
HERE = REPO / "tools/agent"
RUBRIC = HERE / "ux_rubric.toml"
VERSIONS = {"ux-1": RUBRIC, "ux-2": HERE / "ux_rubric_2.toml"}
PREFIX = {"ux-1": "ux", "ux-2": "ux2"}
# why: the Website UX card is scored with ux-2 (wiki/report-cards.md); ux-1 stays runnable for its history
DEFAULT = "ux-2"
HTTP_WORKERS = 8  # why: link checks are HTTP only; --workers sizes the Chrome tabs
PROBE = HERE / "ux_probe.js"
CACHE = Path(os.environ.get("HART_UX_CACHE") or Path.home() / ".cache" / "hart" / "ux-measure")
BASE = "https://www.hartrailroad.com"
AGENT = "hart-ux-measure"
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


class UxError(Exception):
    pass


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
    return {**base, "version": over["version"], "ladders": over["ladders"], "areas": over["areas"]}


def ladder(steps: list[list[float]], share: float) -> float:
    for limit, score in steps:
        if share <= limit + 1e-9:
            return float(score)
    return float(steps[-1][1])


def axe_source(rubric: Mapping[str, Any], cache: Path = CACHE) -> str:
    axe = rubric["axe"]
    path = cache / f"axe-core-{axe['version']}.min.js"
    if path.is_file():
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() == axe["js_sha256"]:
            return data.decode()
    url = f"https://registry.npmjs.org/axe-core/-/axe-core-{axe['version']}.tgz"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
            tgz = r.read()
    except (OSError, urllib.error.URLError) as err:
        raise UxError(f"axe-core {axe['version']}: {url}: {err}") from err
    got = "sha512-" + base64.b64encode(hashlib.sha512(tgz).digest()).decode()
    if got != axe["tarball_sha512"]:
        raise UxError(f"axe-core {axe['version']}: the tarball's sha512 is not the pinned one")
    with tarfile.open(fileobj=io.BytesIO(tgz)) as tar:
        member = tar.extractfile("package/axe.min.js")
        data = member.read() if member else b""
    if hashlib.sha256(data).hexdigest() != axe["js_sha256"]:
        raise UxError(f"axe-core {axe['version']}: axe.min.js is not the pinned file")
    cache.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data.decode()


def run_axe(tab: ux_cdp.Tab, axe: str, tags: list[str]) -> dict[str, Any]:
    if not tab.eval("typeof axe === 'object'"):
        tab.eval(axe)
    expr = (
        "axe.run(document, {runOnly: {type: 'tag', values: %s}, resultTypes: ['violations', 'incomplete']})"
        ".then((r) => ({violations: r.violations.map((v) => ({id: v.id, nodes: v.nodes.length,"
        " sample: v.nodes.slice(0, 3).map((n) => n.target.join(' '))})),"
        " contrast: ((r.incomplete.find((v) => v.id === 'color-contrast') || {nodes: []}).nodes)"
        ".map((n) => ({key: ((n.any[0] || {}).data || {}).messageKey || 'other', target: n.target}))}))"
    ) % json.dumps(tags)
    got = tab.eval(expr, wait=True, timeout=180)
    reasons: dict[str, int] = {}
    for node in got["contrast"]:
        reasons[node["key"]] = reasons.get(node["key"], 0) + 1
    return {
        "violations": got["violations"],
        "contrast_incomplete": reasons,
        "nodes": [n["target"] for n in got["contrast"]],
    }


def contrast(tab: ux_cdp.Tab, got: dict[str, Any]) -> dict[str, Any]:
    # why: the pixels are read whichever rubric scores the run, so one cached run serves ux-1 and ux-2
    return ux_contrast.sample(tab, got.pop("nodes"))


def doc_status(tab: ux_cdp.Tab) -> int:
    return next((s for _, s, kind in ux_cdp.responses(tab.network()) if kind == "Document"), 0)


def measure_page(browser: ux_cdp.Browser, url: str, probe: str, axe: str, rubric: Mapping[str, Any]) -> dict[str, Any]:
    run, tags = rubric["run"], rubric["axe"]["tags"]
    out: dict[str, Any] = {}
    tab = browser.tab(run["mobile_width"], True)
    try:
        tab.goto(url)
        out["status"] = doc_status(tab)
        time.sleep(run["settle_s"])
        arrival = ux_cdp.transferred(tab.network())
        tab.eval(probe)
        out["vitals"] = tab.eval("__ux.vitals()", wait=True)
        tab.eval("__ux.scrollThrough()", wait=True)
        time.sleep(run["after_scroll_settle_s"])
        out["weight"] = {"arrival": arrival, "after_scroll": ux_cdp.transferred(tab.network())}
        out["bad_requests"] = [[u, s] for u, s, _ in ux_cdp.responses(tab.network()) if s >= 400]
        for rule in ("layout", "nav", "links", "consistency", "keyboard", "taps", "opening", "images", "outbound"):
            out[rule] = tab.eval(f"__ux.{rule}()")
        out["axe"] = {str(run["mobile_width"]): run_axe(tab, axe, tags)}
        out["contrast"] = {str(run["mobile_width"]): contrast(tab, out["axe"][str(run["mobile_width"])])}
    finally:
        tab.close()
    tab = browser.tab(run["desktop_width"], False)
    try:
        tab.goto(url)
        time.sleep(run["desktop_settle_s"])
        tab.eval(probe)
        out["keyboard_desktop"] = tab.eval("__ux.keyboard()")
        out["axe"][str(run["desktop_width"])] = run_axe(tab, axe, tags)
        out["contrast"][str(run["desktop_width"])] = contrast(tab, out["axe"][str(run["desktop_width"])])
    finally:
        tab.close()
    tab = browser.tab(run["mobile_width"], True, scripts=False)
    try:
        tab.goto(url)
        tab.eval(probe)
        out["clarity"] = tab.eval("__ux.clarity()")
    finally:
        tab.close()
    return out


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


def site_digest(base: str, paths: Iterable[str], workers: int) -> str | None:
    def body(path: str) -> bytes | None:
        req = urllib.request.Request(base.rstrip("/") + path, headers={"User-Agent": AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except (OSError, urllib.error.URLError):
            return None

    todo = sorted(set(paths))
    with ThreadPoolExecutor(workers) as pool:
        got = list(pool.map(body, todo))
    read = [b for b in got if b is not None]
    if len(read) != len(todo):
        return None
    digest = hashlib.sha1()
    for path, b in zip(todo, read, strict=True):
        digest.update(path.encode() + b"\0" + hashlib.sha1(b).digest())
    return digest.hexdigest()[:12]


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
    status = fetch_all(head, sorted({ln["url"] for ln in links}), workers, lambda s: s == 0)
    # why: a measured page's ids are read from its rendered page after the scroll-through, never from its source
    ids: dict[str, set[str] | None] = {
        base.rstrip("/") + p: set(d.get("links", {}).get("ids", [])) for p, d in pages.items()
    }
    # why: a broken or unreached target is scored by its status, so its fragments are not loaded
    wanted = {(ln["url"], ln["fragment"]) for ln in links if not kept(ln["fragment"])}
    wanted = {(u, f) for u, f in wanted if 200 <= status.get(u, 0) < 400}
    loose = sorted({u for u, f in wanted if f not in (ids.get(u) or set())})
    made_up = render([(u, MADE_UP) for u in loose], run_cfg, workers)
    for u in loose:
        if u not in ids:
            got = made_up[(u, MADE_UP)]
            ids[u] = None if got is None else set(got["ids"])
    todo = sorted((u, f) for u, f in wanted if u in loose and (got := ids[u]) is not None and f not in got)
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
    out: dict[str, list[str]] = {k: [] for k in AREAS}
    if "error" in d:
        return {k: [f"not measured: {d['error']}"] for k in AREAS}
    links = d["links"]["links"]
    # why: a target not reached (status 0, ids None, a fragment load None) is in "unreached" and exits 2, never a broken link or no id
    status = {ln["url"]: linked["status"].get(ln["url"], 0) for ln in links}
    broken = sorted({u for u, s in status.items() if s and not 200 <= s < 400})
    # why: a broken target is one fault, "broken link"; its fragment is not also a missing id
    missing = sorted(
        {
            f"{ln['url']}#{ln['fragment']}"
            for ln in links
            if not kept(ln["fragment"])
            and ln["url"] not in broken
            and (got := linked["ids"].get(ln["url"], set())) is not None
            and ln["fragment"] not in got
            and linked.get("handled", {}).get(ln["url"], {}).get(ln["fragment"], False) is False
        }
    )
    if d["nav"]["h2"] >= a["navigation"]["jump_h2"] and not d["nav"]["jump"]:
        out["navigation"].append(f"{d['nav']['h2']} h2s and no jump list")
    out["navigation"] += [f"no id for {m}" for m in missing] + [f"broken link {b}" for b in broken]
    if d["layout"]["scroll_width"] > rubric["run"]["mobile_width"]:
        out["layout"].append(f"scrollWidth {d['layout']['scroll_width']} at {rubric['run']['mobile_width']} px")
    out["mobile"] = [f"{f['target']} {f['w']}x{f['h']}" for f in d["taps"]["fails"]]
    for width, got in d["axe"].items():
        out["accessibility"] += [f"axe {v['id']} ({v['nodes']} nodes) at {width} px" for v in got["violations"]]
    out["accessibility"] += [f"{f} at 375 px" for f in d["keyboard"]["fails"]]
    out["accessibility"] += [f"{f} at 1280 px" for f in d["keyboard_desktop"]["fails"]]
    js_off = d["clarity"]
    least = a["clarity"]["placeholder_min_chars" if js_off["placeholders"] else "min_chars"]
    if js_off["rest_chars"] < least:
        shown = f" beside {js_off['placeholders'][0]!r}" if js_off["placeholders"] else ""
        out["clarity"].append(f"{js_off['rest_chars']} characters with JS off{shown}")
    c = d["consistency"]
    out["consistency"] = [k for k in ("description", "viewport", "lang", "canonical") if not c[k]]
    if c["h1"] != 1 or d["clarity"]["h1"] != 1:
        out["consistency"].append(f"{c['h1']} h1 with JS, {d['clarity']['h1']} without")
    kb = d["weight"]["after_scroll"] / 1000
    if kb > a["weight"]["budget_kb"]:
        out["weight"].append(f"{kb:.0f} KB after scroll ({d['weight']['arrival'] / 1000:.0f} KB on arrival)")
        if kb > a["weight"]["heavy_kb"]:
            out["weight"].append(f"over {a['weight']['heavy_kb']} KB")
    if d["status"] != 200:
        out["links"].append(f"page status {d['status']}")
    out["links"] += [f"{s} {u}" for u, s in d["bad_requests"]] + [f"broken link {b}" for b in broken]
    if rubric["version"] == "ux-2":
        ux_strict.add_faults(d, linked, rubric, out)
    return out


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


def code_version() -> str:
    digest = hashlib.sha1()
    for path in (
        Path(__file__),
        *VERSIONS.values(),
        PROBE,
        *(HERE / f"ux_{m}.py" for m in ("cdp", "pages", "contrast", "strict")),
    ):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def slice_pages(commit: str, base: str, rubric: Mapping[str, Any]) -> dict[int, list[str]]:
    try:
        cards = json.loads(report_card_measures.read(commit, report_card_measures.SCORES))["categories"]
        parsed = report_card_measures.parse(report_card_measures.read(commit, report_card_measures.WIKI), cards)
    except (report_card_measures.CardError, ValueError, KeyError) as err:
        raise UxError(str(err)) from err
    if "ux" not in parsed:
        raise UxError(parsed.get("ux_error", "no UX slices"))
    req = urllib.request.Request(base.rstrip("/") + "/sitemap.xml", headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            paths = ux_pages.sitemap_paths(r.read().decode("utf-8", errors="replace"), base)
    except (OSError, urllib.error.URLError) as err:
        raise UxError(f"{base}/sitemap.xml: {err}") from err
    got = ux_pages.resolve(parsed["ux"]["slices"], paths, rubric.get("aliases", {}))
    if got.unresolved or got.ambiguous:
        raise UxError(f"slice pages not on {base}/sitemap.xml: {got.unresolved or ''} {got.ambiguous or ''}".strip())
    return got.pages


def measure(
    paths: Iterable[str], base: str, rubric: Mapping[str, Any], workers: int, log: Callable[[str], None]
) -> dict[str, dict[str, Any]]:
    probe = PROBE.read_text(encoding="utf-8")
    axe = axe_source(rubric)
    todo = sorted(set(paths))
    out: dict[str, dict[str, Any]] = {}
    with ux_cdp.Browser() as browser:

        def one(path: str) -> tuple[str, dict[str, Any]]:
            try:
                got = measure_page(browser, base.rstrip("/") + path, probe, axe, rubric)
            except (ux_cdp.CdpError, OSError) as err:
                # why: a Chrome that exits mid-run breaks the socket with an OSError; that page is not measured
                got = {"error": str(err) or type(err).__name__}
            log(f"{path}: {'error ' + got['error'] if 'error' in got else 'done'}")
            return path, got

        with ThreadPoolExecutor(workers) as pool:
            out.update(pool.map(one, todo))
    return out


def run(args: argparse.Namespace, log: Callable[[str], None]) -> tuple[Path | None, dict[str, Any]]:
    version = getattr(args, "rubric", DEFAULT)
    rubric = rubric_for(version)
    commit = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "--verify", f"{args.commit}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if not commit:
        raise UxError(f"unknown commit {args.commit}")
    slices = {0: sorted(args.pages)} if args.pages else slice_pages(commit, args.base, rubric)
    every = sorted({p for ps in slices.values() for p in ps})
    # why: a deploy changes the site, not the commit; the key holds the served pages so a cached run is of this site
    site = site_digest(args.base, every, args.workers)
    key = hashlib.sha1(json.dumps([code_version(), args.base, every, site]).encode()).hexdigest()[:10]
    # why: report_cards_v2_measures.ux reads the newest run of the card's rubric by its prefix, so each rubric has its own
    names = {v: CACHE / f"{PREFIX[v]}-{commit[:12]}-{key}.json" for v in VERSIONS}
    out_path = names[version]
    # why: every rubric scores the same page measurements, so a run under one rubric serves the others
    hit = next((n for n in (out_path, *names.values()) if n.is_file()), None)
    if site and hit and not args.fresh:
        cached = json.loads(hit.read_text(encoding="utf-8"))
        # why: link targets are not in the key, so they are checked again and the areas scored again
        pages = {p: {k: v for k, v in d.items() if k != "faults"} for p, d in cached["pages"].items()}
        log("pages from the cache; links checked again")
    else:
        pages = measure(every, args.base, rubric, args.workers, log)
    measured = {p: d for p, d in pages.items() if "error" not in d}
    linked = check_links(measured, args.base, args.workers, rubric["run"])
    if version != "ux-1":
        linked.update(ux_strict.check_outbound(measured, linked["status"], rubric["areas"]["links"], HTTP_WORKERS))
    scored = score(pages, linked, rubric)
    result = {
        "commit": commit,
        "base": args.base,
        "site": site,
        "code": code_version(),
        "axe": rubric["axe"]["version"],
        "rubric": version,
        "slices": {str(n): ps for n, ps in slices.items()},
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
    # why: a page not measured or read, or a link (or external link) not reached, may pass next run; a cache would repeat it
    silent = any(s == 0 for s, _ in linked.get("external", {}).values())
    if result["errors"] or result["unreached"] or site is None or silent:
        return None, result
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(out_path)
    return out_path, result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="website UX areas scored by fixed rules (tools/agent/ux_rubric_2.toml)")
    ap.add_argument("--commit", default="HEAD", help="read the slice lists from this commit (default HEAD)")
    ap.add_argument("--base", default=BASE, help=f"site to measure (default {BASE})")
    ap.add_argument("--pages", nargs="*", help="measure these paths instead of the slices")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--fresh", action="store_true", help="measure again even when this commit is cached")
    ap.add_argument("--keep", type=Path, help="also write the whole result here, cached or not")
    ap.add_argument("--json", action="store_true", help="print the areas as JSON")
    ap.add_argument(
        "--rubric", choices=sorted(VERSIONS), default=DEFAULT, help=f"score by this rubric (default {DEFAULT})"
    )
    a = ap.parse_args(argv)
    try:
        path, result = run(a, lambda m: print(m, file=sys.stderr, flush=True))
    except (UxError, ux_cdp.CdpError) as err:
        print(f"ux_measure: {err}", file=sys.stderr)
        return 1
    if a.json:
        keep = (
            "commit",
            "base",
            "axe",
            "rubric",
            "areas",
            "mean_of_eight",
            "contrast_incomplete",
            "errors",
            "unreached",
        )
        extra = ("ux-1", "contrast_sampled", "vitals", "external_links", "external_refused")
        out = {k: result[k] for k in (*keep, *extra) if k in result}
        if "reading_ease" in result:
            out["reading_ease_median"] = result["reading_ease"]["median"]
        print(json.dumps(out, indent=1))
    else:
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
        for p, e in result["errors"].items():
            print(f"not measured: {p}: {e}")
    for u in result.get("unreached", []):
        print(f"not reached: {u}")
    for u, (s, _) in sorted(result.get("external", {}).items()):
        if s == 0:
            print(f"external, no answer: {u}")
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
