from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from portal_nojs_shared import esc

DIFF_REL = Path("library/lcos-differences.html")
SHEETS_REL = Path("library/lcos-sheets.html")
GUIDE_REL = Path("library/opspro-showcase-guide.html")
GUIDE_MD = Path("library/opspro-showcase-guide.md")
DATA_REL = "data/lcos-sheets.json"

TYPE_TEXT = {
    "two-searchlight": "Two searchlight heads, high.",
    "one-searchlight": "One searchlight head, high.",
    "two-low": "Two searchlight heads, dwarf.",
    "one-low": "One searchlight head, dwarf.",
}
ROLE_NAME = {"T": "Top", "B": "Bottom", "S": "Single head"}


_DIFF_FROM = re.compile(r'<noscript><p class="lcd-empty">This page needs JavaScript\.</p></noscript>\s*', re.S)
_DIFF_BODY = re.compile(r'(<div class="lcd-figs" id="lcd-figs">.*?<div id="lcd-more"></div>)', re.S)
_DIFF_SRC = '<span id="lcd-src"></span>'


def render_differences(text: str, drawn: dict) -> str | None:
    """drawn is what the page's own script writes (portal_nojs_shared.draw)."""
    if not _DIFF_FROM.search(text) or not _DIFF_BODY.search(text) or _DIFF_SRC not in text:
        return None
    if drawn["errors"]:
        raise ValueError("; ".join(drawn["errors"]))
    html, words = drawn["html"], drawn["text"]
    static = (
        "<noscript><style>.lcd-js { display: none; }</style>"
        f'<div class="lcd-figs">{html["lcd-figs"]}</div>'
        f'<h2>LCOS beyond JMRI</h2><p class="note">{esc(words["lcd-lessnote"])}</p>{html["lcd-less"]}'
        '<h2>LCOS more cautious than JMRI</h2><p class="lede">A safe difference: the head shows a lower aspect than '
        "the dispatcher's panel. Mostly a diverging route where LCOS gives yellow and JMRI Diverging Clear, or a route "
        f"LCOS cannot keep for this head and holds at red.</p>{html['lcd-more']}</noscript>"
    )
    m = _DIFF_BODY.search(text)
    assert m is not None
    new = text[: m.start()] + static + '<div class="lcd-js">' + m.group(0) + "</div>" + text[m.end() :]
    new = _DIFF_FROM.sub("", new, count=1)
    return new.replace(_DIFF_SRC, f'<span id="lcd-src">{esc(words["lcd-src"])}</span>', 1)


def cmp_text(c: dict | None) -> str:
    if not c or not c.get("cases"):
        return "no case to compare"
    return (
        f"{c['match']} of {c['cases']} cases match JMRI; {c['less_restrictive']} less restrictive, "
        f"{c['more_cautious']} more cautious"
    )


def _head_settings(h: dict) -> str:
    p, s = h.get("ports"), h["signal"]
    plan = "" if (p and p.get("from") == "wired") else " (plan, not wired yet)"
    parts = []
    if p:
        parts.append(f"LCOS signal {p['signal']} · UID {p['uid']} · IH{p['packed']}")
    parts.append(f"type {s['type']}{', pinned red' if s.get('pinned_red') else ''}")
    ports = []
    used: dict[str, list[str]] = {}
    for a in ("Stop", "Approach", "Clear"):
        m = (s.get("map") or {}).get(a)
        if m:
            used.setdefault(m["port"], [m["lamp"]]).append(a)
    for k in ("A", "B", "C"):
        if k in used:
            lamp, *asp = used[k]
            pin = f" · {p[k]['port']} ({p[k]['pin']})" if p and p.get(k) else ""
            ports.append(f"{k} {lamp}: {', '.join(asp)}{pin}")
    lcos = h["lcos"]
    if s.get("free_pins"):
        ports.append(f"free pins (wired, not used): {', '.join(s['free_pins'])}")
    tu = [f"{t['name']} clear {t['clear']}, otherwise {t['otherwise']}" for t in lcos.get("turnouts") or []] + [
        f"{t['name']} (not checked)" for t in lcos.get("unchecked") or []
    ]
    bl = [f"{b['sensor']} {b['set']}" + (" (optional)" if b.get("optional") else "") for b in lcos.get("blocks") or []]
    rows = [
        ("Signal", "; ".join(parts) + plan),
        ("Lamps", "; ".join(ports) or "none"),
        ("Turnouts checked", "; ".join(tu) or "none"),
        ("Blocks checked", "; ".join(bl) or "none"),
    ]
    out = '<dl class="lcs-kv">' + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows) + "</dl>"
    out += f'<p class="lcs-foot">LCOS vs JMRI: {esc(cmp_text(h.get("compare")))}.</p>'
    if h.get("differences"):
        out += '<ul class="lcs-notes">' + "".join(f"<li>{esc(d['text'])}</li>" for d in h["differences"]) + "</ul>"
    return out


def _mast_routes(m: dict, heads: list[dict]) -> str:
    roles = [h["role"] for h in heads]
    multi = len(roles) > 1

    def lamps(row: dict, src: str, cond: str) -> str:
        out = []
        for ro in roles:
            v = ((row.get(src) or {}).get(ro) or {}).get(cond)
            out.append((f"{ro} " if multi else "") + (v or "none"))
        return " · ".join(out)

    body = ""
    for row in m.get("all") or []:
        tu = ", ".join(f"{t['name']} {t['need']}" for t in row.get("turnouts") or []) or "none"
        body += (
            f'<tr><th scope="row">{esc(row["dest"])}</th><td>{esc(tu)}</td>'
            f"<td>{esc(lamps(row, 'lamps', 'next_clear'))}</td><td>{esc(lamps(row, 'lcos', 'next_clear'))}</td>"
            f"<td>{esc(lamps(row, 'lamps', 'next_stop'))}</td><td>{esc(lamps(row, 'lcos', 'next_stop'))}</td></tr>"
        )
    if not body:
        return ""
    return (
        '<div class="lcs-scroll"><table><thead><tr><th scope="col">Route to</th><th scope="col">Turnouts</th>'
        '<th scope="col">JMRI, next clear</th><th scope="col">LCOS, next clear</th>'
        '<th scope="col">JMRI, next at Stop</th><th scope="col">LCOS, next at Stop</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def render_sheets(text: str, data: dict) -> str | None:
    empty = '<noscript><p class="lcs-empty">This page needs JavaScript.</p></noscript>'
    if empty not in text or '<span id="lcs-wired"></span>' not in text or '<span id="lcs-snap"></span>' not in text:
        return None
    masts = {m["mast"]: m for m in data["masts"]}
    heads = {h["id"]: h for h in data["heads"]}
    wired = [
        re.sub(r"^Head ", "", str(h.get("head") or h["id"]))
        for h in data["heads"]
        if h.get("ports") and h["ports"].get("from") == "wired"
    ]
    if wired:
        one = len(wired) == 1
        w = f"Only {'head ' if one else 'heads '}{', '.join(wired)} {'is' if one else 'are'} set up in a node's Signal Manager; every other head is a plan."
    else:
        w = "Every head is a plan; none is set up in a node's Signal Manager yet."
    out, lvl = "", None
    for n in data["nodes"]:
        if n["level_name"] != lvl:
            lvl = n["level_name"]
            out += f"<h2>{esc(lvl)}</h2>"
        out += f'<h3>Node {esc(n["id"])}</h3><p class="lcs-foot">Every head: {esc(cmp_text(n.get("compare")))}.</p>'
        for mid in n["masts"]:
            m = masts.get(mid)
            if not m:
                continue
            hs = [heads[i] for i in m.get("heads") or [] if i in heads]
            out += (
                f"<h4>{esc(mid)}</h4><p>{esc(TYPE_TEXT.get(m.get('type'), ''))} Faces {esc(m.get('facing'))} into "
                f"{esc(m.get('protects'))}.</p>{_mast_routes(m, hs)}"
            )
            for h in hs:
                name = f"Head {ROLE_NAME.get(h['role'], h['role'])}" if len(hs) > 1 else "The head"
                out += f"<p><b>{esc(name)}</b> ({esc(h['id'])})</p>{_head_settings(h)}"
    static = (
        "<noscript><style>.lcs-nodes, .lcs-tabs, .lcs-sub, .lcs-sheet, .lcs-legend, #lcs-total { display: none; }</style>"
        '<div class="lcs-static"><p class="lcs-foot">Without JavaScript the sheets are one list: each node, its masts, '
        "the routes each mast lights, and each head's LCOS settings. Turnout letters: N normal, R reversed.</p>"
        f"{out}</div></noscript>"
    )
    new = text.replace(empty, static, 1)
    new = new.replace('<span id="lcs-wired"></span>', f'<span id="lcs-wired">{esc(w)}</span>', 1)
    return new.replace(
        '<span id="lcs-snap"></span>', f'<span id="lcs-snap">of {esc(data["snapshot"]["date"])}</span>', 1
    )


_GUIDE_BODY = '<div class="walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div>'


def render_guide(text: str, body: str) -> str | None:
    """body is the guide as js/md-view.js draws it."""
    if _GUIDE_BODY not in text or "#walk-body { display: none; }" in text:
        return None
    static = (
        "<noscript><style>.walk-tools, #goals, #walk-body { display: none; }</style>"
        f'<div class="walk-body">{body}</div></noscript>'
    )
    return text.replace(_GUIDE_BODY, _GUIDE_BODY + static, 1)


def add_pages(dest: Path, drawn: dict[str, dict]) -> list[str]:
    done = []
    jobs: list[tuple[Path, Path, Callable[[str], str | None]]] = [
        (DIFF_REL, Path(DATA_REL), lambda text: render_differences(text, drawn[DIFF_REL.as_posix()])),
        (SHEETS_REL, Path(DATA_REL), lambda text: render_sheets(text, _data(dest))),
        (GUIDE_REL, GUIDE_MD, lambda text: render_guide(text, drawn[GUIDE_MD.as_posix()]["html"]["md"])),
    ]
    for rel, src, render in jobs:
        page = dest / rel
        if not page.is_file():
            continue
        if not (dest / src).is_file():
            print(f"WARNING: no static content for {rel.as_posix()}: {src.as_posix()} is missing")
            continue
        try:
            new = render(page.read_text(encoding="utf-8"))
        except (KeyError, TypeError, IndexError, ValueError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: its data has no {e!r}")
            continue
        if new is None:
            print(f"WARNING: no static content for {rel.as_posix()}: its empty content markup has moved")
            continue
        page.write_text(new, encoding="utf-8")
        done.append(rel.as_posix())
    return done


def _data(dest: Path) -> Any:
    return json.loads((dest / DATA_REL).read_text(encoding="utf-8"))
