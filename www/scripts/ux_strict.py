"""Rules UX rubrics ux-2 to ux-4 add to ux_measure.py (ux_rubric_2.toml to ux_rubric_4.toml): archive/history/wiki/projects/kpi-v2.md."""

from __future__ import annotations

import math
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import ux_contrast

AGENT = "hart-ux-measure"
MAX_HOPS = 10
WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
SENTENCE = re.compile(r"[.!?]+(?=\s|$)")
VOWELS = re.compile(r"[aeiouy]+")


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


OPENER = urllib.request.build_opener(_Stay)


def syllables(word: str) -> int:
    w = word.lower().split("'")[0]
    n = len(VOWELS.findall(w))
    # why: a final silent e ("make") is no syllable, but "-le" after a consonant ("table") is
    if w.endswith("e") and not w.endswith(("le", "ee", "ye")) and n > 1:
        n -= 1
    return max(1, n)


def flesch(text: str) -> float | None:
    words = WORD.findall(text)
    if len(words) < 10:
        return None
    sentences = max(1, len(SENTENCE.findall(text)))
    return round(206.835 - 1.015 * len(words) / sentences - 84.6 * sum(map(syllables, words)) / len(words), 1)


def step(url: str, method: str, timeout: float) -> tuple[int, str | None]:
    req = urllib.request.Request(url, method=method, headers={"User-Agent": AGENT})
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return int(r.status), None
    except urllib.error.HTTPError as err:
        return int(err.code), err.headers.get("Location") if err.headers else None
    except (OSError, urllib.error.URLError, ValueError):
        return 0, None


def trace_once(url: str, timeout: float) -> tuple[int, int]:
    hops = 0
    while True:
        status, location = step(url, "HEAD", timeout)
        if status in (405, 501):
            status, location = step(url, "GET", timeout)
        if 300 <= status < 400 and location and hops < MAX_HOPS:
            url = urllib.parse.urljoin(url, location)
            hops += 1
            continue
        return status, hops


def trace(url: str, timeout: float = 10, tries: int = 2) -> tuple[int, int]:
    got = (0, 0)
    for _ in range(tries):
        got = trace_once(url, timeout)
        # why: no answer or a 5xx can be a passing fault of the far server, so it is tried once more
        if 0 < got[0] < 500:
            break
    return got


def check_outbound(
    pages: Mapping[str, dict[str, Any]], internal: Iterable[str], spec: Mapping[str, Any], workers: int
) -> dict[str, Any]:
    # why: from ux-5 (outbound = false) no outside site is fetched; a page's citations are judged from the register
    external = sorted({u for d in pages.values() for u in d.get("outbound", [])}) if spec.get("outbound", True) else []
    todo = sorted(set(internal) | set(external))
    with ThreadPoolExecutor(workers) as pool:
        got = dict(zip(todo, pool.map(lambda u: trace(u, spec["timeout_s"], spec["tries"]), todo), strict=True))
    return {"external": {u: list(got[u]) for u in external}, "hops": {u: got[u][1] for u in todo}}


def _holders(taps: Sequence[Mapping[str, Any]], i: int) -> set[int]:
    out: set[int] = set()
    up = taps[i]["up"]
    while up is not None and up not in out:
        out.add(up)
        up = taps[up]["up"]
    return out


def crowded(taps: Sequence[Mapping[str, Any]], size: float) -> dict[int, str]:
    small = [t["w"] < size or t["h"] < size for t in taps]
    centre = [(t["x"] + t["w"] / 2, t["y"] + t["h"] / 2) for t in taps]
    holders = [_holders(taps, i) for i in range(len(taps))]
    out: dict[int, str] = {}
    for i, t in enumerate(taps):
        if not small[i]:
            continue
        cx, cy = centre[i]
        for j, o in enumerate(taps):
            if j == i or o["pin"] != t["pin"] or j in holders[i] or i in holders[j]:
                continue
            to_box = math.hypot(max(o["x"] - cx, 0, cx - o["x"] - o["w"]), max(o["y"] - cy, 0, cy - o["y"] - o["h"]))
            if to_box < size / 2 or (small[j] and math.dist(centre[i], centre[j]) < size):
                out[i] = o["target"]
                break
    return out


def tap_faults(taps: Sequence[Mapping[str, Any]], m: Mapping[str, Any]) -> list[str]:
    near = crowded(taps, m["target_px"]) if "target_px" in m else {}
    out = []
    for i, t in enumerate(taps):
        why = [k for k, bad in (("covered", t["covered"]), ("overlaps", t["overlaps"])) if bad]
        if i in near:
            why.append(f"under {m['target_px']} px and its circle meets {near[i]}")
        if "min_px" in m and (t["w"] < m["min_px"] or t["h"] < m["min_px"]):
            why.append("small")
        if "gap_px" in m and t["gap"] is not None and t["gap"] < m["gap_px"]:
            why.append(f"{t['gap']:g} px from the next")
        if why:
            out.append(f"{t['target']} {t['w']:g}x{t['h']:g} {', '.join(why)}")
    return out


def dark_faults(d: Mapping[str, Any], acc: Mapping[str, Any]) -> list[str]:
    # why: rubric ux-4; a page with no dark pass fails, so a run that skipped it never scores as if it passed
    if "dark" not in d:
        return ["dark theme not measured"]
    return [
        f"dark theme contrast {f['ratio']}:1 under {f['need']}:1 at {width} px: {f['target']}"
        for width, got in d["dark"].get("contrast", {}).items()
        for f in ux_contrast.fails(got, acc["contrast"], acc["contrast_large"])
    ]


def add_faults(
    d: dict[str, Any], linked: Mapping[str, Any], rubric: Mapping[str, Any], out: dict[str, list[str]]
) -> None:
    a = rubric["areas"]
    out["mobile"] = tap_faults(d["taps"].get("all", []), a["mobile"])
    acc = a["accessibility"]
    for width, got in d.get("contrast", {}).items():
        out["accessibility"] += [
            f"contrast {f['ratio']}:1 under {f['need']}:1 at {width} px: {f['target']}"
            for f in ux_contrast.fails(got, acc["contrast"], acc["contrast_large"])
        ]
    if acc.get("dark"):
        out["accessibility"] += dark_faults(d, acc)
    c = a["clarity"]
    if d.get("opening", {}).get("chars", 0) < c["opening_chars"]:
        out["clarity"].append(f"{d.get('opening', {}).get('chars', 0)} characters of prose before the first h2")
    w = a["weight"]
    if "arrival_kb" in w and d["weight"]["arrival"] / 1000 > w["arrival_kb"]:
        out["weight"].append(f"{d['weight']['arrival'] / 1000:.0f} KB on arrival")
    v = d.get("vitals", {})
    if v.get("lcp_ms") is not None and v["lcp_ms"] > w["lcp_ms"]:
        out["weight"].append(f"LCP {v['lcp_ms']} ms")
    if v.get("cls") is not None and v["cls"] > w["cls"]:
        out["weight"].append(f"CLS {v['cls']}")
    li = a["links"]
    for u in d.get("outbound", []):
        status, hops = linked.get("external", {}).get(u, [None, 0])
        if status is not None and status not in li["refused"] and not 200 <= status < 400:
            out["links"].append(f"external {status or 'no answer'} {u}")
    links = {ln["url"] for ln in d["links"]["links"]} | set(d.get("outbound", []))
    out["links"] += [
        f"{n} redirects {u}" for u in sorted(links) if (n := linked.get("hops", {}).get(u, 0)) >= li["chain_hops"]
    ]
    out["links"] += [f"alt {b['why']} {b['alt']!r} on {b['src']}" for b in d.get("images", {}).get("bad", [])]


def summary(
    pages: Mapping[str, dict[str, Any]], linked: Mapping[str, Any], rubric: Mapping[str, Any]
) -> dict[str, Any]:
    ease = {p: flesch(d.get("opening", {}).get("text", "")) for p, d in pages.items() if "error" not in d}
    known = sorted(e for e in ease.values() if e is not None)
    acc = rubric["areas"]["accessibility"]
    tally: dict[str, Any] = {"decided": 0, "failed": 0, "undecided": {}}
    for d in pages.values():
        for got in d.get("contrast", {}).values():
            tally["decided"] += len(got["judged"])
            tally["failed"] += len(ux_contrast.fails(got, acc["contrast"], acc["contrast_large"]))
            for why, n in got["undecided"].items():
                tally["undecided"][why] = tally["undecided"].get(why, 0) + n
    vit = [d["vitals"] for d in pages.values() if d.get("vitals")]
    lcp = sorted(v["lcp_ms"] for v in vit if v.get("lcp_ms") is not None)
    cls = sorted(v["cls"] for v in vit if v.get("cls") is not None)
    refused = {u: s for u, (s, _) in linked.get("external", {}).items() if s in rubric["areas"]["links"]["refused"]}
    return {
        "reading_ease": {"median": statistics.median(known) if known else None, "pages": ease},
        "contrast_sampled": tally,
        "vitals": {
            "pages": len(vit),
            "lcp_ms_median": statistics.median(lcp) if lcp else None,
            "lcp_ms_max": lcp[-1] if lcp else None,
            "cls_max": cls[-1] if cls else None,
        },
        "external_links": len(linked.get("external", {})),
        "external_refused": refused,
    }
