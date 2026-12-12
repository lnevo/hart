from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from portal_nojs_crew import esc

DIFF_REL = Path("library/lcos-differences.html")
SHEETS_REL = Path("library/lcos-sheets.html")
GUIDE_REL = Path("library/opspro-showcase-guide.html")
GUIDE_MD = Path("library/opspro-showcase-guide.md")
DATA_REL = "data/lcos-sheets.json"

RANK = {"Clear": 0, "Approach": 1, "Stop": 2}
LEVEL = {1: "Staging", 2: "Main", 3: "Upper"}
TYPE_TEXT = {
    "two-searchlight": "Two searchlight heads, high.",
    "one-searchlight": "One searchlight head, high.",
    "two-low": "Two searchlight heads, dwarf.",
    "one-low": "One searchlight head, dwarf.",
}
ROLE_NAME = {"T": "Top", "B": "Bottom", "S": "Single head"}


def _enc(s: str) -> str:
    return quote(s, safe="!~*'()")


def differing(h: dict) -> list[dict]:
    rows = []
    for r in h.get("routes") or []:
        for c in ("next_clear", "next_stop"):
            j, x = (r.get("jmri") or {}).get(c), (r.get("lcos") or {}).get(c)
            if not j or not x or j.get("head") == x:
                continue
            rows.append(
                {
                    "dest": r["dest"],
                    "cond": c,
                    "jasp": j.get("aspect"),
                    "j": j.get("head"),
                    "l": x,
                    "dropped": r.get("dropped"),
                    "f": "p" if RANK[x] < RANK[j["head"]] else "c",
                }
            )
    return rows


def _lamp(a: object, sub: object) -> str:
    return (
        f'<td class="l"><span class="lamp {esc(a)}" role="img" aria-label="{esc(a)}"></span>'
        f"<small>{esc(sub)}</small></td>"
    )


def _situation(r: dict) -> str:
    bump = r["dest"].startswith("Bumper ")
    s = (
        "next signal clear"
        if r["cond"] == "next_clear"
        else ("at the bumper (counts as Stop)" if bump else "next signal at Stop")
    )
    if r["dropped"]:
        s += "; LCOS cannot keep this route for this head"
    dest = re.sub(r"^Mast ", "", r["dest"])
    return f'<td class="sit"><b>To {esc(dest)}</b><span>{esc(s)}</span></td>'


def _card(h: dict) -> str:
    c = h["compare"]
    href = "lcos-sheets.html#" + _enc("|".join([h.get("node") or "", h["mast"], h["id"]]))
    body = "".join(
        f'<tr class="{r["f"]}">{_situation(r)}{_lamp(r["j"], r["jasp"])}{_lamp(r["l"], r["l"])}'
        f'<td class="f">{"less restrictive" if r["f"] == "p" else "more cautious"}</td></tr>'
        for r in h["rows"]
    )
    notes = ""
    if h.get("differences"):
        notes = '<ul class="lcd-notes">' + "".join(f"<li>{esc(d['text'])}</li>" for d in h["differences"]) + "</ul>"
    lvl = LEVEL.get(h.get("level") or 0, "")
    where = f" · {esc(h['node'])}" if h.get("node") else ""
    return (
        f'<div class="lcd-card"><div class="lcd-hd"><h3><a href="{esc(href)}">{esc(h["id"])}</a></h3>'
        f"<span>{esc(lvl)}{where} · {c['match']} of {c['cases']} match</span></div>"
        '<div class="lcd-scroll"><table><thead><tr><th>Route and situation</th><th class="l">JMRI</th>'
        '<th class="l">LCOS</th><th><span class="sr-only">Restriction</span></th></tr></thead><tbody>'
        f"{body}</tbody></table></div>{notes}</div>"
    )


def _by_level(heads: list[dict]) -> str:
    if not heads:
        return '<p class="lcd-empty">None.</p>'
    out = ""
    for lv in (1, 2, 3):
        hs = [h for h in heads if h.get("level") == lv]
        if hs:
            out += f'<div class="lcd-lvl">{esc(LEVEL[lv])}</div><div class="lcd-grid">{"".join(_card(h) for h in hs)}</div>'
    return out


_DIFF_FROM = re.compile(r'<noscript><p class="lcd-empty">This page needs JavaScript\.</p></noscript>\s*', re.S)
_DIFF_BODY = re.compile(r'(<div class="lcd-figs" id="lcd-figs">.*?<div id="lcd-more"></div>)', re.S)
_DIFF_SRC = '<span id="lcd-src"></span>'


def render_differences(text: str, data: dict) -> str | None:
    if not _DIFF_FROM.search(text) or not _DIFF_BODY.search(text) or _DIFF_SRC not in text:
        return None
    tot = {"cases": 0, "match": 0, "less": 0, "more": 0}
    heads = []
    for h in data["heads"]:
        c = h["compare"]
        tot["cases"] += c["cases"]
        tot["match"] += c["match"]
        tot["less"] += c["less_restrictive"]
        tot["more"] += c["more_cautious"]
        rows = differing(h)
        if rows:
            heads.append({**h, "rows": rows})
    less = [h for h in heads if any(r["f"] == "p" for r in h["rows"])]
    more = [h for h in heads if not any(r["f"] == "p" for r in h["rows"])]
    figs = (
        f'<div class="lcd-figs"><div><b>{tot["match"]}/{tot["cases"]}</b><span>cases match</span></div>'
        f'<div class="o"><b>{tot["less"]}</b><span>less restrictive</span></div>'
        f"<div><b>{tot['more']}</b><span>more cautious</span></div>"
        f"<div><b>{len(heads)}</b><span>heads with a case that differs</span></div></div>"
    )
    if less:
        names = ", ".join(re.sub(r"^Mast ", "", h["id"]) for h in less)
        note = f"{names}: a less restrictive lamp than JMRI shows, in the rows on orange." + (
            "" if any(h.get("level") == 1 for h in less) else " Staging has none."
        )
    else:
        note = "No head shows a less restrictive lamp than JMRI."
    static = (
        "<noscript><style>.lcd-js { display: none; }</style>"
        f'{figs}<h2>LCOS beyond JMRI</h2><p class="note">{esc(note)}</p>{_by_level(less)}'
        '<h2>LCOS more cautious than JMRI</h2><p class="lede">A safe difference: the head shows a lower aspect than '
        "the dispatcher's panel. Mostly a diverging route where LCOS gives yellow and JMRI Diverging Clear, or a route "
        f"LCOS cannot keep for this head and holds at red.</p>{_by_level(more)}</noscript>"
    )
    m = re.search(r'<div class="lcd-figs" id="lcd-figs">.*?<div id="lcd-more"></div>', text, re.S)
    assert m is not None
    new = text[: m.start()] + static + '<div class="lcd-js">' + m.group(0) + "</div>" + text[m.end() :]
    new = _DIFF_FROM.sub("", new, count=1)
    return new.replace(
        _DIFF_SRC,
        f'<span id="lcd-src">From the signal twin\'s stored run of {esc(data["snapshot"]["date"])}.</span>',
        1,
    )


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
        "<noscript><style>.lcs-nodes, .lcs-tabs, .lcs-sheet, .lcs-legend, #lcs-total { display: none; }</style>"
        '<div class="lcs-static"><p class="lcs-foot">Without JavaScript the sheets are one list: each node, its masts, '
        "the routes each mast lights, and each head's LCOS settings. Turnout letters: N normal, R reversed.</p>"
        f"{out}</div></noscript>"
    )
    new = text.replace(empty, static, 1)
    new = new.replace('<span id="lcs-wired"></span>', f'<span id="lcs-wired">{esc(w)}</span>', 1)
    return new.replace(
        '<span id="lcs-snap"></span>', f'<span id="lcs-snap">of {esc(data["snapshot"]["date"])}</span>', 1
    )


def _inline(s: str) -> str:
    codes: list[str] = []

    def keep(m: re.Match) -> str:
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(r"`([^`]+)`", keep, esc(s))
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in re.sub(r"\|\s*$", "", re.sub(r"^\s*\|", "", line)).split("|")]


def _is_row(line: str) -> bool:
    return bool(re.match(r"^\s*\|.*\|\s*$", line))


def _is_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|[\s:|-]+\|\s*$", line))


_ITEM = re.compile(r"^\s*(\d+\.|-)\s+")


_HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
_RULE = re.compile(r"^-{3,}\s*$")


def _md_heading(m: re.Match, ids: dict[str, int]) -> str | None:
    """The heading's HTML with a unique id; None for a level 1 heading (the page has its own)."""
    level, t = len(m.group(1)), m.group(2).strip()
    if level == 1:
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", t.replace("`", "").lower()).strip("-")
    ids[slug] = ids.get(slug, 0) + 1
    ident = "md-" + slug + (f"-{ids[slug]}" if ids[slug] > 1 else "")
    return f'<h{level} id="{ident}">{_inline(t)}</h{level}>'


def _table_at(lines: list[str], i: int) -> bool:
    return _is_row(lines[i]) and i + 1 < len(lines) and _is_sep(lines[i + 1])


def _md_table(lines: list[str], i: int) -> tuple[str, int]:
    """The table starting at line i (header row, separator, body rows) as HTML, and the line after it."""
    head, rows = _cells(lines[i]), []
    i += 2
    while i < len(lines) and _is_row(lines[i]):
        rows.append(_cells(lines[i]))
        i += 1
    html = (
        '<div class="table-wrap"><table class="roster"><thead><tr>'
        + "".join(f"<th>{_inline(c)}</th>" for c in head)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
        + "</tbody></table></div>"
    )
    return html, i


def _md_list(lines: list[str], i: int) -> tuple[str, int]:
    """The list starting at line i as HTML (continuation lines join their item), and the line after it."""
    ordered = bool(re.match(r"^\s*\d+\.", lines[i]))
    items: list[str] = []
    while i < len(lines) and _ITEM.match(lines[i]):
        items.append(_ITEM.sub("", lines[i], count=1))
        i += 1
        while i < len(lines) and lines[i].strip() and re.match(r"^\s{2,}\S", lines[i]) and not _ITEM.match(lines[i]):
            items[-1] += " " + lines[i].strip()
            i += 1
    tag = "ol" if ordered else "ul"
    return f"<{tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{tag}>", i


def _md_paragraphs(lines: list[str], i: int) -> tuple[list[str], int]:
    """The paragraphs of the run of plain lines at i (a line starting in bold starts a new one), and the line after."""
    para: list[str] = []
    while (
        i < len(lines)
        and lines[i].strip()
        and not re.match(r"^#{1,3}\s", lines[i])
        and not _RULE.match(lines[i])
        and not _ITEM.match(lines[i])
        and not _table_at(lines, i)
    ):
        para.append(lines[i].strip())
        i += 1
    out: list[str] = []
    cur: list[str] = []
    for p in para:
        if re.match(r"^\*\*[^*]+\*\*", p) and cur:
            out.append(f"<p>{_inline(' '.join(cur))}</p>")
            cur = []
        cur.append(p)
    if cur:
        out.append(f"<p>{_inline(' '.join(cur))}</p>")
    return out, i


def md_to_html(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    ids: dict[str, int] = {}
    i = 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
        elif m := _HEADING.match(ln):
            i += 1
            if heading := _md_heading(m, ids):
                out.append(heading)
        elif _RULE.match(ln):
            out.append("<hr>")
            i += 1
        elif _table_at(lines, i):
            table, i = _md_table(lines, i)
            out.append(table)
        elif _ITEM.match(ln):
            listing, i = _md_list(lines, i)
            out.append(listing)
        else:
            paras, i = _md_paragraphs(lines, i)
            out += paras
    return "\n".join(out)


_GUIDE_TOOLS = re.compile(r'<div class="walk-tools">.*?</div>\s*(?=<nav class="feature-toc)', re.S)
_GUIDE_BODY = '<div class="feature-body walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div>'


def render_guide(text: str, md: str) -> str | None:
    if _GUIDE_BODY not in text or "#walk-body { display: none; }" in text:
        return None
    static = (
        "<noscript><style>.walk-tools, #goals, #walk-body { display: none; }</style>"
        f'<div class="feature-body walk-body">{md_to_html(md)}</div></noscript>'
    )
    return text.replace(_GUIDE_BODY, _GUIDE_BODY + static, 1)


def add_pages(dest: Path) -> list[str]:
    done = []
    jobs: list[tuple[Path, Callable[[str, Any], str | None], str | None]] = [
        (DIFF_REL, render_differences, DATA_REL),
        (SHEETS_REL, render_sheets, DATA_REL),
        (GUIDE_REL, render_guide, None),
    ]
    for rel, render, data_rel in jobs:
        page = dest / rel
        if not page.is_file():
            continue
        text = page.read_text(encoding="utf-8")
        try:
            if data_rel:
                src = dest / data_rel
                if not src.is_file():
                    print(f"WARNING: no static content for {rel.as_posix()}: {data_rel} is missing")
                    continue
                new = render(text, json.loads(src.read_text(encoding="utf-8")))
            else:
                src = dest / GUIDE_MD
                if not src.is_file():
                    print(f"WARNING: no static content for {rel.as_posix()}: {GUIDE_MD.as_posix()} is missing")
                    continue
                new = render(text, src.read_text(encoding="utf-8"))
        except (KeyError, TypeError, IndexError, ValueError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: its data has no {e!r}")
            continue
        if new is None:
            print(f"WARNING: no static content for {rel.as_posix()}: its empty content markup has moved")
            continue
        page.write_text(new, encoding="utf-8")
        done.append(rel.as_posix())
    return done
