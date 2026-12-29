#!/usr/bin/env hart-python
"""Headquarters contrast sweep, every palette in light and dark: wiki/projects/headquarters.md, lane T6."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import ux_cdp  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WWW = ROOT / "www"
HELP = """python3 www/scripts/admin_contrast.py                    # all pages, all palettes, both themes
    python3 www/scripts/admin_contrast.py --page eng --palette blueprint --theme dark -v
    python3 www/scripts/admin_contrast.py --defaults         # each page's own palette only (the fast check)
    python3 www/scripts/admin_contrast.py --shots DIR        # also a screenshot per page, palette and theme

Text needs 4.5:1 (3:1 for large text), a control's border or fill needs 3:1 against the page, and a focus ring needs 3:1.
The probe (admin_contrast_probe.js) reads the colours as painted, so a palette rule that picks a bad text colour shows
here and a stylesheet token check does not. Exit 1 when any pair fails. Needs headless Chrome (ux_cdp.py finds it)."""
PROBE = (WWW / "scripts" / "admin_contrast_probe.js").read_text(encoding="utf-8")
PAGES = {
    "home": "/admin/index.html",
    "eng": "/admin/eng/",
    "ops": "/admin/ops/",
    "super": "/admin/super/",
    "rules": "/admin/rules/",
    "signals": "/admin/signals/",
    "orgchart": "/admin/orgchart.html",
    "vpn": "/admin/vpn/",
}
THEMES = ("light", "dark")
KINDS = ("text", "ui", "focus")
WIDTH = 1280
SETTLE_S = 0.25
READY_S = 15.0
POLL_S = 0.1

# why: goto ends at load, before the pages have drawn what they fetch; this counts fetches, body reads,
# IndexedDB opens and transactions, and DOM changes
READY_INIT = """(() => {
  const seen = window.hartSweep = {pending: 0, db: 0, changes: 0};
  const count = (owner, name) => {
    const real = owner[name];
    owner[name] = function (...args) {
      seen.pending++;
      return real.apply(this, args).finally(() => { seen.pending--; });
    };
  };
  count(window, "fetch");
  for (const name of ["json", "text", "blob", "arrayBuffer"]) count(Response.prototype, name);
  // why: admin/vpn shows its key button only after IndexedDB answers
  const track = (target, ends) => {
    seen.db++;
    let open = true;
    const done = () => { if (open) { open = false; seen.db--; } };
    for (const end of ends) target.addEventListener(end, done);
    return target;
  };
  const open = IDBFactory.prototype.open;
  IDBFactory.prototype.open = function (...args) { return track(open.apply(this, args), ["success", "error"]); };
  const transaction = IDBDatabase.prototype.transaction;
  IDBDatabase.prototype.transaction = function (...args) { return track(transaction.apply(this, args), ["complete", "abort"]); };
  new MutationObserver(() => { seen.changes++; }).observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
})()"""
# why: an endless animation (a pulsing lamp) never finishes, so only those with an end are waited for
READY = """(held => {
  const waiting = [];
  if (!held && document.readyState !== "complete") waiting.push("the load event");
  if (window.hartSweep.pending) waiting.push(window.hartSweep.pending + " fetch(es)");
  if (window.hartSweep.db) waiting.push(window.hartSweep.db + " IndexedDB call(s)");
  if (document.fonts.status !== "loaded") waiting.push("fonts");
  const moving = document.getAnimations().filter(a => (a.pending || a.playState === "running") && a.effect && a.effect.getComputedTiming().endTime !== Infinity);
  if (moving.length) waiting.push(moving.length + " transition(s) or animation(s)");
  return {waiting, changes: window.hartSweep.changes};
})(%s)"""

SET_PALETTE = """(id => {
  const s = document.getElementById("palette");
  if (!s) return "";
  s.value = id;
  s.dispatchEvent(new Event("change"));
  return s.value;
})(%s)"""
LIST_PALETTES = """(() => {
  const s = document.getElementById("palette");
  return s ? {all: Array.from(s.options).map(o => o.value), chosen: s.value} : {all: [], chosen: ""};
})()"""


# why: the lamps are painted from a feed the sweep does not have; these calls paint one lamp in each state, as the pages do
LAMPS = '{mqtt: "on", bridge: "off", lcos: "unknown", cs: "on"}'
PAINT_LAMPS = {
    "/admin/index.html": f"hartPaintLamps({{ok: true, data: {{lamps: {LAMPS}}}}})",
    "/admin/signals/": f"hartPaintNetwork({{ok: true, data: {{now: {{jmri_up: true}}}}}}, {{ok: true, data: {{lamps: {LAMPS}}}}})",
}


def rating(row: dict[str, Any]) -> bool:
    return row["ratio"] >= row["need"]


def failures(result: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    # why: one probe result keeps the rows that fall short, by kind, worst first, each distinct pair once
    out: dict[str, list[dict[str, Any]]] = {}
    for kind in KINDS:
        seen: set[tuple[str, ...]] = set()
        bad = []
        for row in sorted(result.get(kind, []), key=lambda r: r["ratio"]):
            if rating(row):
                continue
            key = (row["el"], row.get("fg", row.get("ring", row.get("parts", ""))), row["bg"])
            if key in seen:
                continue
            seen.add(key)
            bad.append(row)
        out[kind] = bad
    return out


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(directory)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def wait_ready(tab: ux_cdp.Tab, path: str) -> None:
    # why: ready is nothing outstanding and no DOM change between two polls, which lets a zero-delay repaint land
    end = time.monotonic() + READY_S
    last = None
    while True:
        # why: goto holds a request that never ends and goes on without the load event, so none is coming
        state = tab.eval(READY % json.dumps(bool(tab.held)))
        waiting = state["waiting"]
        opened = [url for url in tab.open_requests() if url not in tab.held]
        if opened:
            waiting.append(f"request(s) {', '.join(opened[:3])}")
        if not waiting and state["changes"] == last:
            return
        if time.monotonic() > end:
            what = "; ".join(waiting) or "the page to stop changing"
            raise ux_cdp.CdpError(f"admin_contrast: {path} never became ready in {READY_S:g} s, waiting on {what}")
        last = None if waiting else state["changes"]
        time.sleep(POLL_S)


def sweep_page(
    tab: ux_cdp.Tab, page: tuple[str, str], theme: str, only: list[str], shot: tuple[Path, str] | None
) -> list[tuple[str, dict[str, Any]]]:
    base, path = page
    tab.goto(f"{base}{path}{'&' if '?' in path else '?'}theme={theme}")
    wait_ready(tab, path)
    paint = PAINT_LAMPS.get(path)
    if paint:
        tab.eval(f"(() => {{ try {{ {paint}; }} catch (e) {{}} }})()")
    listed = tab.eval(LIST_PALETTES)
    default = listed["chosen"]
    if only and only != ["default"] and not listed["all"]:
        print(
            f"admin_contrast: {path} has no palette picker; palette(s) {', '.join(only)} not applied, swept as is",
            file=sys.stderr,
        )
    if only == ["default"]:
        ids = [default]
    else:
        ids = [p for p in listed["all"] if not only or p in only] if listed["all"] else [""]
    results = []
    for pid in ids:
        if pid:
            tab.eval(SET_PALETTE % json.dumps(pid))
            time.sleep(SETTLE_S)
        result = tab.eval(PROBE)
        results.append((pid or default or "default", result))
        if shot:
            shots, name = shot
            shots.mkdir(parents=True, exist_ok=True)
            tab.eval("window.scrollTo(0, 0)")
            data = tab.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})["data"]
            import base64  # noqa: PLC0415

            (shots / f"{name}-{pid or 'page'}-{theme}.png").write_bytes(base64.b64decode(data))
    return results


def run(
    pages: list[str], themes: list[str], palettes: list[str], shots: Path | None, site: Path = WWW
) -> dict[str, Any]:
    # why: the report is {page: {theme: {palette: {kind: [bad rows]}}}}, built from the files under the site folder
    server, port = serve(site)
    base = f"http://127.0.0.1:{port}"
    report: dict[str, Any] = {}
    try:
        with ux_cdp.Browser() as browser:
            for name in pages:
                tab = browser.tab(WIDTH, False)
                try:
                    tab.send("Page.addScriptToEvaluateOnNewDocument", {"source": READY_INIT})
                    for theme in themes:
                        rows = sweep_page(tab, (base, PAGES[name]), theme, palettes, (shots, name) if shots else None)
                        for pid, result in rows:
                            bad = failures(result)
                            bad["measured"] = result.get("measured", 0)  # type: ignore[assignment]
                            bad["unknown"] = result.get("unknown", 0)  # type: ignore[assignment]
                            report.setdefault(name, {}).setdefault(theme, {})[pid] = bad
                finally:
                    tab.close()
    finally:
        server.shutdown()
        server.server_close()
    return report


def count(bad: dict[str, Any]) -> int:
    return sum(len(bad[k]) for k in KINDS)


def summary(report: dict[str, Any], verbose: bool) -> int:
    total = 0
    per_palette: dict[tuple[str, str], int] = {}
    for page, themes in report.items():
        for theme, palettes in themes.items():
            for pid, bad in palettes.items():
                n = count(bad)
                total += n
                per_palette[(pid, theme)] = per_palette.get((pid, theme), 0) + n
                if n and verbose:
                    print(f"{page} / {pid} / {theme}: {n} below AA")
                    for kind in KINDS:
                        for r in bad[kind]:
                            what = r.get("fg") or r.get("ring") or r.get("parts")
                            print(f"    {kind:5} {r['ratio']:.2f}:{r['need']} {what} on {r['bg']}  {r['el']}")
    for (pid, theme), n in sorted(per_palette.items()):
        if n:
            print(f"  {pid or '(none)'} {theme}: {n}")
    print(
        f"admin_contrast: {total} pair(s) below AA across {sum(len(p) for t in report.values() for p in t.values())} views"
    )
    return 1 if total else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--page", action="append", choices=sorted(PAGES), help="a page (repeatable); default all")
    ap.add_argument("--theme", action="append", choices=THEMES, help="light or dark (repeatable); default both")
    ap.add_argument(
        "--palette",
        action="append",
        help="a palette id (repeatable); a page without a picker is swept as is, with a warning",
    )
    ap.add_argument("--defaults", action="store_true", help="each page's own palette only")
    ap.add_argument("--site", type=Path, default=WWW, help="the www folder to serve (default: this checkout's)")
    ap.add_argument("--shots", type=Path, help="folder for a screenshot of each view")
    ap.add_argument("--json", type=Path, help="write the failures here")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    palettes = ["default"] if args.defaults else args.palette or []
    report = run(args.page or list(PAGES), args.theme or list(THEMES), palettes, args.shots, args.site)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return summary(report, args.verbose)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
