/* The one reader of the build-times feed (/admin/data/build-times.json, built by www/scripts/build_times_feed.py).
   Every build time on the admin pages comes through here; a series with no points in the range is "not recorded". */
(() => {
  "use strict";
  const RANGES = [["24h", "24 h", 86400], ["7d", "7 days", 604800], ["30d", "30 days", 2592000], ["all", "all", null]];
  /* Board and card rows: [row id, label, series id]. A series the feed lacks reads as not recorded. */
  const ROWS = [
    ["build-ready", "MAKE READY", "ready-total"],
    ["build-golden", "GOLDEN GATE", "ready-golden"],
    ["build-ci", "PR CHECKS", "ci-pr"],
    ["build-unit", "UNIT SUITE", "ready-tests"],
    ["build-checks", "LOCAL CHECKS", "ready-checks"],
    ["build-panels", "MAKE PANELS · WARM", "panels-warm"],
    ["build-static", "MAKE STATIC · WARM", "static-warm"]
  ];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const state = { feed: null, listeners: [] };

  function load() {
    return fetch("/admin/data/build-times.json", { cache: "no-cache", credentials: "same-origin" })
      .then(r => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(feed => { state.feed = feed && Array.isArray(feed.series) ? feed : null; })
      .catch(() => { state.feed = null; })
      .then(() => { state.listeners.forEach(fn => fn()); return state.feed; });
  }

  function event(pr) {
    const list = state.feed && Array.isArray(state.feed.events) ? state.feed.events : [];
    return list.find(e => String(e.pr) === String(pr)) || null;
  }

  /* A range is "24h", "7d", "30d", "all", "before:<PR>" or "after:<PR>" (the time that PR merged). */
  function bounds(range, now) {
    const [kind, pr] = String(range).split(":");
    const built = state.feed ? Date.parse(state.feed.built) : NaN;
    const cap = Math.max(now, Number.isNaN(built) ? 0 : built);
    if (kind === "before" || kind === "after") {
      const e = event(pr);
      if (!e) return null;
      const t = Date.parse(e.ts);
      /* A point at the merge time belongs to "after" only. */
      return kind === "before" ? [-Infinity, t - 1] : [t, cap];
    }
    const found = RANGES.find(r => r[0] === kind);
    if (!found) return null;
    return found[2] == null ? [-Infinity, cap] : [now - found[2] * 1000, cap];
  }

  function series(id) {
    const list = state.feed ? state.feed.series : [];
    return list.find(s => s.id === id) || null;
  }

  /* {median, n, low, high, last} over the range, or null when the series has no point there. */
  function stat(id, range, now) {
    const s = series(id);
    const b = bounds(range, now == null ? Date.now() : now);
    if (!s || !b) return null;
    const pts = s.points.filter(p => { const t = Date.parse(p[0]); return t >= b[0] && t <= b[1]; });
    if (!pts.length) return null;
    const v = pts.map(p => p[1]).sort((x, y) => x - y);
    const mid = v.length >> 1;
    return {
      median: v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2,
      n: v.length, low: v[0], high: v[v.length - 1], last: pts[pts.length - 1][0]
    };
  }

  function dateLabel(iso) {
    const d = new Date(Date.parse(iso));
    return Number.isNaN(d.getTime()) ? "" : d.getDate() + " " + MONTHS[d.getMonth()];
  }

  function fmt(seconds) {
    if (seconds == null) return "not recorded";
    if (seconds >= 120) return (Math.round(seconds / 6) / 10) + " min";
    return (Math.round(seconds * 10) / 10) + " s";
  }

  /* One row per id: seconds (null when not recorded), n, source and the date of its latest point. */
  function rows(ids, range) {
    return ROWS.filter(r => !ids || ids.includes(r[0])).map(r => {
      const s = series(r[2]);
      const st = stat(r[2], range || "24h");
      return {
        id: r[0], label: r[1], series: r[2], seconds: st ? st.median : null, n: st ? st.n : 0,
        source: s ? s.source : "", date: st ? dateLabel(st.last) : ""
      };
    });
  }

  /* Median per series in range A and range B, the change in seconds and in percent. */
  function compare(ids, a, b) {
    return ids.map(id => {
      const s = series(id);
      const x = stat(id, a), y = stat(id, b);
      const delta = x && y ? y.median - x.median : null;
      return {
        id, label: s ? s.label : id, source: s ? s.source : "", a: x, b: y, delta,
        pct: delta != null && x.median ? (delta / x.median) * 100 : null
      };
    });
  }

  window.HartBuildTimes = {
    RANGES, ROWS, load, series, stat, rows, compare, event, fmt, dateLabel,
    feed: () => state.feed,
    onLoad: fn => { state.listeners.push(fn); },
    ready: load()
  };
})();
