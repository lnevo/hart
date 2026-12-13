"""What Chrome measures on one page for ux_measure.py; a change here measures every page again: wiki/projects/ux-eight.md."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ux_cdp
import ux_contrast
import ux_timing

HERE = Path(__file__).resolve().parent
PROBE = HERE / "ux_probe.js"
CACHE = Path(os.environ.get("HART_UX_CACHE") or Path.home() / ".cache" / "hart" / "ux-measure")
AGENT = "hart-ux-measure"


class UxError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    url: str
    probe: str
    axe: str
    rubric: Mapping[str, Any]
    out: dict[str, Any]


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
    # why: the pixels are read whichever rubric scores the run, so one cached run serves every rubric (ux-1 to ux-4)
    return ux_contrast.sample(tab, got.pop("nodes"))


def doc_status(tab: ux_cdp.Tab) -> int:
    return next((s for _, s, kind in ux_cdp.responses(tab.network()) if kind == "Document"), 0)


def held(out: dict[str, Any], load: str, tab: ux_cdp.Tab) -> None:
    # why: a page measured with no load event (ux_cdp.Tab.goto) says so; the key is absent when load fired
    if isinstance(tab.held, list) and tab.held:
        out.setdefault("no_load_event", {})[load] = tab.held


def requests_of(events: list[dict[str, Any]], url: str) -> dict[str, str]:
    # why: the per-page cache keys a measurement by the same-origin files the page loaded, by Chrome's resource type
    origin = urllib.parse.urlsplit(url)[:2]
    page = urllib.parse.urldefrag(url)[0]
    out: dict[str, str] = {}
    for u, _, kind in ux_cdp.responses(events):
        u = urllib.parse.urldefrag(u)[0]
        if urllib.parse.urlsplit(u)[:2] == origin and u != page:
            out[u] = kind
    return out


def _mobile(tab: ux_cdp.Tab, job: Job) -> None:
    url, probe, axe, rubric, out = job.url, job.probe, job.axe, job.rubric, job.out
    run, phase, width = rubric["run"], ux_timing.phase, str(rubric["run"]["mobile_width"])
    with phase("mobile load"):
        tab.goto(url)
    held(out, width, tab)
    out["status"] = doc_status(tab)
    with phase("mobile settle (sleep)"):
        time.sleep(run["settle_s"])
    arrival = ux_cdp.transferred(tab.network())
    with phase("mobile probe"):
        tab.eval(probe)
        out["vitals"] = tab.eval("__ux.vitals()", wait=True)
    with phase("mobile scroll-through"):
        tab.eval("__ux.scrollThrough()", wait=True)
    with phase("mobile after-scroll (sleep)"):
        time.sleep(run["after_scroll_settle_s"])
    out["weight"] = {"arrival": arrival, "after_scroll": ux_cdp.transferred(tab.network())}
    out["origin"] = list(urllib.parse.urlsplit(url)[:2])
    out["bad_requests"] = [[u, s] for u, s, _ in ux_cdp.responses(tab.network()) if s >= 400]
    with phase("mobile probe rules"):
        for rule in ("layout", "nav", "links", "consistency", "keyboard", "taps", "opening", "images", "outbound"):
            out[rule] = tab.eval(f"__ux.{rule}()")
    with phase("mobile axe"):
        out["axe"] = {width: run_axe(tab, axe, rubric["axe"]["tags"])}
    with phase("mobile contrast"):
        out["contrast"] = {width: contrast(tab, out["axe"][width])}
    out["requests"] = requests_of(tab.network(), url)


def _desktop(tab: ux_cdp.Tab, job: Job) -> None:
    url, probe, axe, rubric, out = job.url, job.probe, job.axe, job.rubric, job.out
    phase, width = ux_timing.phase, str(rubric["run"]["desktop_width"])
    with phase("desktop load"):
        tab.goto(url)
    held(out, width, tab)
    with phase("desktop settle (sleep)"):
        time.sleep(rubric["run"]["desktop_settle_s"])
    with phase("desktop probe"):
        tab.eval(probe)
        out["keyboard_desktop"] = tab.eval("__ux.keyboard()")
    with phase("desktop axe"):
        out["axe"][width] = run_axe(tab, axe, rubric["axe"]["tags"])
    with phase("desktop contrast"):
        out["contrast"][width] = contrast(tab, out["axe"][width])
    out["requests"].update(requests_of(tab.network(), url))


def _no_script(tab: ux_cdp.Tab, job: Job) -> None:
    url, probe, out = job.url, job.probe, job.out
    with ux_timing.phase("no-script load"):
        tab.goto(url)
    held(out, "no script", tab)
    with ux_timing.phase("no-script probe"):
        tab.eval(probe)
        out["clarity"] = tab.eval("__ux.clarity()")
    out["requests"].update(requests_of(tab.network(), url))


def measure_page(browser: ux_cdp.Browser, url: str, probe: str, axe: str, rubric: Mapping[str, Any]) -> dict[str, Any]:
    run = rubric["run"]
    out: dict[str, Any] = {}
    tabs = (
        ("mobile", _mobile, (run["mobile_width"], True, True)),
        ("desktop", _desktop, (run["desktop_width"], False, True)),
        ("no-script", _no_script, (run["mobile_width"], True, False)),
    )
    for name, step, (width, mobile, scripts) in tabs:
        with ux_timing.phase(f"{name} open"):
            tab = browser.tab(width, mobile, scripts)
        try:
            step(tab, Job(url, probe, axe, rubric, out))
        finally:
            tab.close()
    return out
